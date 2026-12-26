from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.cart import Cart, CartItem
from app.models.catalog import Dish, Restaurant
from app.models.user import User
from app.schemas.commerce import CartItemRead, CartRead
from app.services.eta import estimate_delivery
from app.services.safety import validate_dish_safety


class CartError(Exception):
    """Domain error with explicit HTTP status code and optional structured details."""

    def __init__(self, status_code: int, message: str, violations: list[dict] | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.violations = violations or []


def get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.scalar(
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.dish), selectinload(Cart.restaurant))
        .where(Cart.user_id == user.id)
        .execution_options(populate_existing=True)
    )
    if cart is None:
        cart = Cart(user_id=user.id, restaurant_id=None)
        db.add(cart)
        db.flush()
    return cart


def serialize_cart(db: Session, user: User) -> CartRead:
    cart = db.scalar(
        select(Cart)
        .options(
            selectinload(Cart.items).selectinload(CartItem.dish).selectinload(Dish.restaurant),
            selectinload(Cart.restaurant),
        )
        .where(Cart.user_id == user.id)
        .execution_options(populate_existing=True)
    )
    if cart is None or not cart.items:
        return CartRead(id=cart.id if cart else None)

    rest = cart.restaurant or cart.items[0].dish.restaurant
    items_out: list[CartItemRead] = []
    subtotal = 0
    item_count = 0
    max_prep = 0

    for ci in sorted(cart.items, key=lambda x: x.id):
        dish = ci.dish
        line_total = dish.price * ci.quantity
        subtotal += line_total
        item_count += ci.quantity
        max_prep = max(max_prep, dish.prep_minutes)
        dish_allergens = dish.allergens if isinstance(dish.allergens, list) else []
        items_out.append(
            CartItemRead(
                id=ci.id,
                dish_id=dish.id,
                dish_name=dish.name,
                unit_price=dish.price,
                quantity=ci.quantity,
                line_total=line_total,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=dish_allergens,
                allergen_status="LISTED_ALLERGENS" if dish_allergens else "UNKNOWN",
                ingredients_verified=False,
                prep_minutes=dish.prep_minutes,
                is_available=bool(rest.is_open and dish.is_available) if rest else False,
            )
        )

    est = estimate_delivery(
        rest.lat,
        rest.lng,
        user.lat,
        user.lng,
        max_prep,
    )
    total = subtotal + est.delivery_fee

    return CartRead(
        id=cart.id,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        restaurant_is_open=rest.is_open,
        items=items_out,
        item_count=item_count,
        subtotal=subtotal,
        delivery_fee=est.delivery_fee,
        total_amount=total,
        distance_km=est.distance_km,
        travel_minutes=est.travel_minutes,
        prep_minutes=max_prep,
        eta_minutes=est.eta_minutes,
        eta_available=est.eta_available,
        eta_note=est.note,
    )


def add_item_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int,
) -> CartRead:
    dish = db.scalar(
        select(Dish)
        .options(selectinload(Dish.restaurant))
        .where(Dish.id == dish_id.strip())
    )
    if dish is None:
        raise CartError(404, f"Dish '{dish_id}' not found.")

    if not getattr(dish, "is_available", True):
        raise CartError(409, f"Dish '{dish.name}' is currently unavailable.")

    restaurant: Restaurant = dish.restaurant

    if (getattr(restaurant, "approval_status", "approved") or "approved") != "approved":
        raise CartError(
            409,
            f"Restaurant '{restaurant.name}' is not currently approved for customer orders.",
        )

    # Deterministic backend safety validation (closed restaurant, diet, allergens)
    safety = validate_dish_safety(dish, restaurant, user)
    if not safety.is_safe:
        status_code = 409 if any(v.code == "RESTAURANT_CLOSED" for v in safety.violations) else 400
        raise CartError(
            status_code,
            safety.violations[0].message,
            violations=safety.to_dicts(),
        )

    cart = get_or_create_cart(db, user)

    # Enforce single-restaurant cart rule
    if cart.items and cart.restaurant_id and cart.restaurant_id != restaurant.id:
        raise CartError(
            409,
            (
                f"Your cart already contains items from restaurant '{cart.restaurant_id}'. "
                "Remove existing items before adding dishes from another restaurant."
            ),
        )

    cart.restaurant_id = restaurant.id

    existing_item = db.scalar(
        select(CartItem).where(
            CartItem.cart_id == cart.id,
            CartItem.user_id == user.id,
            CartItem.dish_id == dish.id,
        )
    )
    if existing_item is not None:
        new_qty = existing_item.quantity + quantity
        if new_qty > 50:
            raise CartError(400, "Maximum quantity per dish in cart is 50.")
        existing_item.quantity = new_qty
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                user_id=user.id,
                dish_id=dish.id,
                quantity=quantity,
            )
        )

    db.commit()
    db.expire_all()
    return serialize_cart(db, user)


def update_cart_item(
    db: Session,
    user: User,
    item_id: int,
    quantity: int,
) -> CartRead:
    item = db.scalar(
        select(CartItem)
        .options(selectinload(CartItem.dish).selectinload(Dish.restaurant))
        .where(CartItem.id == item_id, CartItem.user_id == user.id)
    )
    if item is None:
        raise CartError(404, "Cart item not found.")

    safety = validate_dish_safety(item.dish, item.dish.restaurant, user)
    if not safety.is_safe:
        status_code = 409 if any(v.code == "RESTAURANT_CLOSED" for v in safety.violations) else 400
        raise CartError(status_code, safety.violations[0].message, violations=safety.to_dicts())

    item.quantity = quantity
    db.commit()
    db.expire_all()
    return serialize_cart(db, user)


def remove_cart_item(
    db: Session,
    user: User,
    item_id: int,
) -> CartRead:
    item = db.scalar(
        select(CartItem).where(CartItem.id == item_id, CartItem.user_id == user.id)
    )
    if item is None:
        raise CartError(404, "Cart item not found.")

    cart = db.get(Cart, item.cart_id)
    db.delete(item)
    db.flush()

    if cart is not None:
        remaining = db.scalar(select(CartItem.id).where(CartItem.cart_id == cart.id).limit(1))
        if remaining is None:
            cart.restaurant_id = None

    db.commit()
    db.expire_all()
    return serialize_cart(db, user)
