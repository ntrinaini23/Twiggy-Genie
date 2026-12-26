from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.models.cart import Cart, CartItem
from app.models.catalog import Dish
from app.models.enums import (
    ALLOWED_ORDER_TRANSITIONS,
    CANCELLABLE_STATUSES,
    OrderStatus,
)
from app.models.order import Order, OrderConfirmation, OrderItem
from app.models.user import User
from app.schemas.commerce import (
    OrderItemPreview,
    OrderItemRead,
    OrderPreviewResponse,
    OrderRead,
)
from app.services.eta import estimate_delivery
from app.services.safety import validate_cart_items_safety


class OrderError(Exception):
    def __init__(self, status_code: int, message: str, violations: list[dict] | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.violations = violations or []


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime) -> datetime:
    """SQLite drops tzinfo; normalize naive datetimes back to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_cart_hash(
    *,
    user_id: str,
    restaurant_id: str,
    delivery_address: str | None,
    items: list[tuple[str, int, int]],
) -> str:
    payload = {
        "user_id": user_id,
        "restaurant_id": restaurant_id,
        "delivery_address": (delivery_address or "").strip(),
        "items": sorted(items, key=lambda t: t[0]),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _load_user_cart_with_dishes(db: Session, user: User) -> Cart | None:
    return db.scalar(
        select(Cart)
        .options(
            selectinload(Cart.items).selectinload(CartItem.dish).selectinload(Dish.restaurant),
            selectinload(Cart.restaurant),
        )
        .where(Cart.user_id == user.id)
        .execution_options(populate_existing=True)
    )


def _serialize_order(order: Order) -> OrderRead:
    return OrderRead(
        id=order.id,
        user_id=order.user_id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name if order.restaurant else order.restaurant_id,
        status=order.status,
        delivery_address=order.delivery_address,
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        items=[
            OrderItemRead(
                dish_id=item.dish_id,
                dish_name=item.dish_name,
                unit_price=item.unit_price,
                quantity=item.quantity,
                line_total=item.line_total,
            )
            for item in sorted(order.items, key=lambda i: i.id)
        ],
        created_at=as_utc(order.created_at),
        updated_at=as_utc(order.updated_at),
    )


def preview_order(
    db: Session,
    user: User,
    *,
    delivery_address: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> OrderPreviewResponse:
    """Validate cart, calculate final price & ETA, and issue an expiring confirmation_id."""
    settings = get_settings()
    cart = _load_user_cart_with_dishes(db, user)
    if cart is None or not cart.items:
        raise OrderError(400, "Your cart is empty.")

    pairs = [(ci.dish, ci.dish.restaurant) for ci in cart.items]
    restaurant_ids = {rest.id for _, rest in pairs}
    if len(restaurant_ids) != 1:
        raise OrderError(409, "Cart cannot mix items from multiple restaurants.")

    restaurant = pairs[0][1]

    if (getattr(restaurant, "approval_status", "approved") or "approved") != "approved":
        raise OrderError(
            409,
            f"Restaurant '{restaurant.name}' is not currently approved for customer orders.",
        )
    for d, _ in pairs:
        if not getattr(d, "is_available", True):
            raise OrderError(
                409,
                f"Dish '{d.name}' is no longer available. Remove it from your cart before ordering.",
            )

    # Deterministic safety revalidation (restaurant open, diet, allergens)
    safety = validate_cart_items_safety(pairs, user)
    if not safety.is_safe:
        status_code = 409 if any(v.code == "RESTAURANT_CLOSED" for v in safety.violations) else 400
        raise OrderError(
            status_code,
            safety.violations[0].message,
            violations=safety.to_dicts(),
        )

    explicit_addr = (
        delivery_address.strip()
        if delivery_address is not None and delivery_address.strip()
        else None
    )
    saved_addr = user.address.strip() if user.address and user.address.strip() else None
    if explicit_addr:
        effective_address = explicit_addr
        address_source = "explicit"
    elif saved_addr:
        effective_address = saved_addr
        address_source = "saved_profile"
    else:
        effective_address = None
        address_source = "none"

    address_needs_confirmation = False
    address_mismatch_warning: str | None = None
    if effective_address is None:
        address_needs_confirmation = True
        address_mismatch_warning = (
            f"No delivery address is set for this order from '{restaurant.name}' ({restaurant.city}). "
            "Please confirm your delivery address before placing this order."
        )
    elif restaurant.city and restaurant.city.strip().lower() not in effective_address.lower():
        address_needs_confirmation = True
        source_label = "saved delivery address" if address_source == "saved_profile" else "delivery address"
        address_mismatch_warning = (
            f"Restaurant '{restaurant.name}' is in {restaurant.city}, which does not match your "
            f"{source_label} '{effective_address}'. Please verify the delivery address before placing this order."
        )
    # Use explicit request coords only when both provided; otherwise user profile coords.
    if lat is not None and lng is not None:
        eff_lat, eff_lng = lat, lng
    else:
        eff_lat, eff_lng = user.lat, user.lng

    items_preview: list[OrderItemPreview] = []
    hash_items: list[tuple[str, int, int]] = []
    subtotal = 0
    max_prep = 0

    for ci in sorted(cart.items, key=lambda x: x.id):
        dish = ci.dish
        line_total = dish.price * ci.quantity
        subtotal += line_total
        max_prep = max(max_prep, dish.prep_minutes)
        items_preview.append(
            OrderItemPreview(
                dish_id=dish.id,
                dish_name=dish.name,
                unit_price=dish.price,
                quantity=ci.quantity,
                line_total=line_total,
            )
        )
        hash_items.append((dish.id, ci.quantity, dish.price))

    est = estimate_delivery(restaurant.lat, restaurant.lng, eff_lat, eff_lng, max_prep)
    total_amount = subtotal + est.delivery_fee

    budget_exceeded = bool(user.default_budget is not None and total_amount > user.default_budget)
    high_value = total_amount > settings.high_value_order_threshold

    warnings = list(dict.fromkeys(safety.warnings))
    if budget_exceeded:
        warnings.append(
            f"Order total (₹{total_amount}) exceeds your default budget (₹{user.default_budget})."
        )
    if high_value:
        warnings.append(
            f"High-value order (₹{total_amount} > ₹{settings.high_value_order_threshold}). "
            "Please confirm explicitly before placing."
        )
    if not est.eta_available:
        warnings.append(est.note)
    if address_mismatch_warning:
        warnings.append(address_mismatch_warning)

    cart_hash = _compute_cart_hash(
        user_id=user.id,
        restaurant_id=restaurant.id,
        delivery_address=effective_address,
        items=hash_items,
    )
    now = utc_now()
    expires_at = now + timedelta(seconds=settings.order_confirmation_ttl_seconds)
    confirmation_id = secrets.token_urlsafe(32)

    snapshot = {
        "restaurant_id": restaurant.id,
        "restaurant_name": restaurant.name,
        "restaurant_city": restaurant.city,
        "delivery_address": effective_address,
        "address_source": address_source,
        "address_needs_confirmation": address_needs_confirmation,
        "lat": eff_lat,
        "lng": eff_lng,
        "items": [item.model_dump() for item in items_preview],
    }

    confirmation = OrderConfirmation(
        confirmation_id=confirmation_id,
        user_id=user.id,
        restaurant_id=restaurant.id,
        cart_hash=cart_hash,
        snapshot=snapshot,
        subtotal=subtotal,
        delivery_fee=est.delivery_fee,
        total_amount=total_amount,
        eta_minutes=est.eta_minutes,
        budget_exceeded=budget_exceeded,
        requires_high_value_confirm=high_value,
        expires_at=expires_at,
        created_at=now,
    )
    db.add(confirmation)
    db.commit()

    return OrderPreviewResponse(
        confirmation_id=confirmation_id,
        expires_at=expires_at,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        restaurant_city=restaurant.city,
        delivery_address=effective_address,
        address_source=address_source,
        address_needs_confirmation=address_needs_confirmation,
        items=items_preview,
        subtotal=subtotal,
        delivery_fee=est.delivery_fee,
        total_amount=total_amount,
        distance_km=est.distance_km,
        travel_minutes=est.travel_minutes,
        prep_minutes=max_prep,
        eta_minutes=est.eta_minutes,
        eta_available=est.eta_available,
        eta_note=est.note,
        budget_limit=user.default_budget,
        budget_exceeded=budget_exceeded,
        high_value_order=high_value,
        warnings=warnings,
        requires_explicit_confirmation=True,
        allergen_status=safety.allergen_status,
        ingredients_verified=False,
    )


def place_order(
    db: Session,
    user: User,
    *,
    confirmation_id: str,
    confirmed: bool,
) -> OrderRead:
    """Place an order only with a valid, unexpired, unused, matching confirmation_id."""
    if not confirmed:
        raise OrderError(
            400,
            "Explicit confirmation (confirmed=true) is required before placing an order.",
        )

    token = confirmation_id.strip()
    if not token:
        raise OrderError(400, "A valid confirmation_id is required.")

    confirmation = db.scalar(
        select(OrderConfirmation).where(
            OrderConfirmation.confirmation_id == token,
            OrderConfirmation.user_id == user.id,
        )
    )
    if confirmation is None:
        raise OrderError(400, "Invalid confirmation_id.")

    if confirmation.used_at is not None:
        raise OrderError(409, "This confirmation_id has already been used.")

    now = utc_now()
    if as_utc(confirmation.expires_at) <= now:
        raise OrderError(400, "This confirmation_id has expired. Please preview the order again.")

    cart = _load_user_cart_with_dishes(db, user)
    if cart is None or not cart.items:
        raise OrderError(400, "Your cart is empty.")

    pairs = [(ci.dish, ci.dish.restaurant) for ci in cart.items]
    restaurant_ids = {rest.id for _, rest in pairs}
    if len(restaurant_ids) != 1:
        raise OrderError(409, "Cart cannot mix items from multiple restaurants.")

    restaurant = pairs[0][1]
    if restaurant.id != confirmation.restaurant_id:
        raise OrderError(409, "Cart changed after preview. Please preview the order again.")

    # Full backend safety revalidation before placement
    safety = validate_cart_items_safety(pairs, user)
    if not safety.is_safe:
        status_code = 409 if any(v.code == "RESTAURANT_CLOSED" for v in safety.violations) else 400
        raise OrderError(
            status_code,
            safety.violations[0].message,
            violations=safety.to_dicts(),
        )

    snapshot_address = confirmation.snapshot.get("delivery_address")
    hash_items = [(ci.dish.id, ci.quantity, ci.dish.price) for ci in cart.items]
    current_hash = _compute_cart_hash(
        user_id=user.id,
        restaurant_id=restaurant.id,
        delivery_address=snapshot_address,
        items=hash_items,
    )
    if current_hash != confirmation.cart_hash:
        raise OrderError(
            409,
            "Cart contents or dish prices changed since preview. Please preview again.",
        )

    # Recompute authoritative totals from live DB prices
    subtotal = sum(ci.dish.price * ci.quantity for ci in cart.items)
    max_prep = max(ci.dish.prep_minutes for ci in cart.items)
    est = estimate_delivery(
        restaurant.lat,
        restaurant.lng,
        confirmation.snapshot.get("lat"),
        confirmation.snapshot.get("lng"),
        max_prep,
    )
    total_amount = subtotal + est.delivery_fee

    # Mark confirmation single-use and create order atomically
    confirmation.used_at = now
    order = Order(
        user_id=user.id,
        restaurant_id=restaurant.id,
        confirmation_id=confirmation.confirmation_id,
        status=OrderStatus.PLACED.value,
        delivery_address=snapshot_address,
        subtotal=subtotal,
        delivery_fee=est.delivery_fee,
        total_amount=total_amount,
        eta_minutes=est.eta_minutes,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()

    for ci in sorted(cart.items, key=lambda x: x.id):
        dish = ci.dish
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name=dish.name,
                unit_price=dish.price,
                quantity=ci.quantity,
                line_total=dish.price * ci.quantity,
            )
        )

    # Clear user's cart
    for ci in list(cart.items):
        db.delete(ci)
    cart.restaurant_id = None

    db.commit()

    created = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant))
        .where(Order.id == order.id, Order.user_id == user.id)
    )
    assert created is not None
    return _serialize_order(created)


def list_user_orders(db: Session, user: User) -> list[OrderRead]:
    orders = db.scalars(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant))
        .where(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
    ).unique().all()
    seen: set[str] = set()
    unique_orders: list[OrderRead] = []
    for order in orders:
        if order.id in seen:
            continue
        seen.add(order.id)
        unique_orders.append(_serialize_order(order))
    return unique_orders


def get_user_order(db: Session, user: User, order_id: str) -> OrderRead:
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant))
        .where(Order.id == order_id.strip(), Order.user_id == user.id)
    )
    if order is None:
        raise OrderError(404, "Order not found.")
    return _serialize_order(order)


def transition_order_status(db: Session, order: Order, target_status: OrderStatus) -> Order:
    """Validate and apply an order status transition."""
    current = OrderStatus(order.status)
    allowed = ALLOWED_ORDER_TRANSITIONS[current]
    if target_status not in allowed:
        raise OrderError(
            409,
            f"Invalid order status transition from '{current.value}' to '{target_status.value}'.",
        )
    order.status = target_status.value
    order.updated_at = utc_now()
    db.add(order)
    db.flush()
    return order


def cancel_user_order(db: Session, user: User, order_id: str) -> OrderRead:
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant))
        .where(Order.id == order_id.strip(), Order.user_id == user.id)
    )
    if order is None:
        raise OrderError(404, "Order not found.")

    current = OrderStatus(order.status)
    if current not in CANCELLABLE_STATUSES:
        raise OrderError(
            409,
            f"Order cannot be cancelled while in status '{current.value}'. "
            "Cancellation is only allowed in PLACED or ACCEPTED states.",
        )

    transition_order_status(db, order, OrderStatus.CANCELLED)
    db.commit()
    db.refresh(order)
    return _serialize_order(order)
