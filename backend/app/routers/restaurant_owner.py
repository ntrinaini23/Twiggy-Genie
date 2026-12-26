from __future__ import annotations

import hashlib
import secrets
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.config import BACKEND_DIR, get_settings
from app.database import get_db
from app.dependencies import require_restaurant_owner, require_restaurant_owner_only
from app.models.catalog import Dish, Restaurant
from app.models.enums import OrderStatus, RESTAURANT_OWNER_TRANSITIONS
from app.models.governance import AccountInvitation, RestaurantAssignment
from app.models.order import Order, OrderNotification
from app.models.user import User
from app.schemas.admin import AdminDishRead
from app.schemas.restaurant_owner import (
    AssignedRestaurantSummary,
    RestaurantAnalyticsRead,
    RestaurantDishCreate,
    RestaurantDishUpdate,
    RestaurantOrderCounts,
    RestaurantOrderItemRead,
    RestaurantOrderRead,
    RestaurantOrderStatusUpdate,
    RestaurantProfileRead,
    RestaurantProfileUpdate,
    SalesBucket,
)
from app.services.audit import record_audit_log
from app.services.email import send_invitation_email
from app.services.orders import as_utc

router = APIRouter(prefix="/api/restaurant", tags=["restaurant-owner"])

_ALLOWED_IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
_MAX_IMAGE_BYTES = 2 * 1024 * 1024  # 2 MB
_UPLOAD_DIR = BACKEND_DIR / "uploads" / "dishes"

_STATUS_NOTIFICATION_MESSAGES: dict[OrderStatus, str] = {
    OrderStatus.ACCEPTED: "Your order #{short} from {rest} has been ACCEPTED by the restaurant.",
    OrderStatus.REJECTED: "Your order #{short} from {rest} was REJECTED by the restaurant.",
    OrderStatus.PREPARING: "Your order #{short} from {rest} is now being PREPARED.",
    OrderStatus.READY_FOR_PICKUP: "Your order #{short} from {rest} is READY FOR PICKUP.",
    OrderStatus.OUT_FOR_DELIVERY: "Your order #{short} from {rest} is OUT FOR DELIVERY.",
    OrderStatus.DELIVERED: "Your order #{short} from {rest} has been DELIVERED. Enjoy your meal!",
}


def _dish_to_read(d: Dish, rest: Restaurant) -> AdminDishRead:
    return AdminDishRead(
        id=d.id,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        name=d.name,
        veg_type=d.veg_type,
        jain_friendly=bool(d.jain_friendly),
        spice_level=d.spice_level,
        allergens=d.allergens if isinstance(d.allergens, list) else [],
        price=d.price,
        prep_minutes=d.prep_minutes,
        rating=d.rating,
        category=d.category or "",
        description=getattr(d, "description", None),
        is_available=bool(getattr(d, "is_available", True)),
        image_url=getattr(d, "image_url", None),
        restaurant_is_open=bool(rest.is_open),
        ingredients_verified=False,
    )


def notify_order_status_change(
    db: Session,
    *,
    order: Order,
    restaurant_name: str,
    new_status: OrderStatus,
) -> OrderNotification:
    """Persist a customer notification when a restaurant owner updates order status."""
    template = _STATUS_NOTIFICATION_MESSAGES.get(
        new_status,
        "Your order #{short} from {rest} status changed to {status}.",
    )
    msg = template.format(
        short=order.id[:8],
        rest=restaurant_name,
        status=new_status.value,
    )
    note = OrderNotification(
        user_id=order.user_id,
        order_id=order.id,
        status=new_status.value,
        message=msg,
        is_read=False,
    )
    db.add(note)
    return note


def _get_assigned_restaurants(db: Session, owner: User) -> list[tuple[Restaurant, str]]:
    """Return all restaurants explicitly assigned to the authenticated owner/manager."""
    rows = db.scalars(
        select(RestaurantAssignment)
        .options(selectinload(RestaurantAssignment.restaurant))
        .where(RestaurantAssignment.user_id == owner.id)
        .order_by(RestaurantAssignment.restaurant_id.asc())
    ).all()
    by_id: dict[str, tuple[Restaurant, str]] = {}
    for row in rows:
        if row.restaurant is not None:
            by_id[row.restaurant.id] = (row.restaurant, row.assignment_role)

    # Backward compatibility for legacy owner_user_id links not yet backfilled.
    for rest in db.scalars(
        select(Restaurant)
        .where(Restaurant.owner_user_id == owner.id)
        .order_by(Restaurant.id.asc())
    ).all():
        by_id.setdefault(rest.id, (rest, owner.role))

    return [by_id[k] for k in sorted(by_id.keys())]


def _get_authorized_restaurant_map(db: Session, owner: User) -> dict[str, Restaurant]:
    return {r.id: r for r, _ in _get_assigned_restaurants(db, owner)}


def _resolve_authorized_restaurant(
    db: Session,
    owner: User,
    requested_restaurant_id: str | None = None,
) -> Restaurant:
    """Resolve the active restaurant strictly from backend assignments.

    Never trusts a frontend-supplied restaurant_id without verifying assignment ownership.
    """
    assigned = _get_assigned_restaurants(db, owner)
    if not assigned:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No restaurant is currently assigned to your account. Ask a platform admin or owner to assign one.",
        )

    if requested_restaurant_id and requested_restaurant_id.strip():
        target_id = requested_restaurant_id.strip().upper()
        for rest, _ in assigned:
            if rest.id.upper() == target_id:
                return rest
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You are not authorized to access restaurant '{requested_restaurant_id.strip()}'.",
        )

    return assigned[0][0]


@router.get("/my-restaurants", response_model=list[AssignedRestaurantSummary])
def list_my_assigned_restaurants(
    owner: Annotated[User, Depends(require_restaurant_owner)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AssignedRestaurantSummary]:
    """Return ONLY the restaurants explicitly assigned to the authenticated owner/manager."""
    return [
        AssignedRestaurantSummary(
            id=rest.id,
            name=rest.name,
            city=rest.city,
            cuisine=rest.cuisine,
            is_open=bool(rest.is_open),
            approval_status=getattr(rest, "approval_status", "approved") or "approved",
            assignment_role=role,
        )
        for rest, role in _get_assigned_restaurants(db, owner)
    ]


def _serialize_restaurant_order(order: Order) -> RestaurantOrderRead:
    current = OrderStatus(order.status)
    allowed_next = sorted(
        (s for s in RESTAURANT_OWNER_TRANSITIONS.get(current, set())),
        key=lambda s: s.value,
    )
    return RestaurantOrderRead(
        id=order.id,
        customer_name=(order.user.full_name if order.user else "") or "Customer",
        delivery_address=order.delivery_address,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name if order.restaurant else order.restaurant_id,
        status=current,
        allowed_next_statuses=allowed_next,
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        items=[
            RestaurantOrderItemRead(
                dish_id=i.dish_id,
                dish_name=i.dish_name,
                unit_price=i.unit_price,
                quantity=i.quantity,
                line_total=i.line_total,
            )
            for i in sorted(order.items, key=lambda x: x.id)
        ],
        created_at=as_utc(order.created_at),
        updated_at=as_utc(order.updated_at),
    )


@router.get("/me", response_model=RestaurantProfileRead)
def get_my_restaurant(
    owner: Annotated[User, Depends(require_restaurant_owner)],
    db: Annotated[Session, Depends(get_db)],
    restaurant_id: Optional[str] = Query(default=None),
) -> RestaurantProfileRead:
    rest = _resolve_authorized_restaurant(db, owner, restaurant_id)
    dish_count = db.scalar(select(func.count(Dish.id)).where(Dish.restaurant_id == rest.id)) or 0
    rows = db.execute(
        select(Order.status, Order.total_amount, Order.created_at).where(Order.restaurant_id == rest.id)
    ).all()
    counts: dict[str, int] = defaultdict(int)
    today_date = datetime.now(timezone.utc).date()
    today_revenue = 0
    for st, total_amt, created in rows:
        counts[st] += 1
        if (
            owner.role == "restaurant_owner"
            and as_utc(created).date() == today_date
            and st not in {OrderStatus.CANCELLED.value, OrderStatus.REJECTED.value}
        ):
            today_revenue += total_amt

    settings = get_settings()
    return RestaurantProfileRead(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        description=rest.description,
        open_hours=rest.open_hours,
        is_open=bool(rest.is_open),
        rating=rest.rating,
        price_band=rest.price_band,
        owner_user_id=owner.id,
        owner_name=owner.full_name or "Restaurant Manager",
        owner_email=owner.email,
        owner_role=owner.role,
        dish_count=int(dish_count),
        today_revenue=today_revenue,
        delivery_base_fee=settings.delivery_base_fee,
        delivery_fee_per_km=settings.delivery_fee_per_km,
        avg_delivery_speed_kmh=settings.avg_delivery_speed_kmh,
        order_counts=RestaurantOrderCounts(
            pending=counts.get(OrderStatus.PLACED.value, 0),
            accepted=counts.get(OrderStatus.ACCEPTED.value, 0),
            preparing=counts.get(OrderStatus.PREPARING.value, 0),
            ready_for_pickup=counts.get(OrderStatus.READY_FOR_PICKUP.value, 0),
            out_for_delivery=counts.get(OrderStatus.OUT_FOR_DELIVERY.value, 0),
            delivered=counts.get(OrderStatus.DELIVERED.value, 0),
            rejected=counts.get(OrderStatus.REJECTED.value, 0),
            cancelled=counts.get(OrderStatus.CANCELLED.value, 0),
            total=len(rows),
        ),
    )


@router.get("/analytics", response_model=RestaurantAnalyticsRead)
def get_my_restaurant_analytics(
    owner: Annotated[User, Depends(require_restaurant_owner_only)],
    db: Annotated[Session, Depends(get_db)],
    restaurant_id: Optional[str] = Query(default=None),
) -> RestaurantAnalyticsRead:
    rest = _resolve_authorized_restaurant(db, owner, restaurant_id)
    orders = (
        db.scalars(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.restaurant_id == rest.id)
            .order_by(Order.created_at.asc())
        )
        .unique()
        .all()
    )
    now = datetime.now(timezone.utc)
    today = now.date()
    valid = [o for o in orders if o.status not in {OrderStatus.CANCELLED.value, OrderStatus.REJECTED.value}]

    today_orders = sum(1 for o in valid if as_utc(o.created_at).date() == today)
    today_revenue = sum(o.total_amount for o in valid if as_utc(o.created_at).date() == today)

    # Daily (last 7 days)
    daily_map: dict[str, dict[str, int]] = {
        (today - timedelta(days=i)).isoformat(): {"orders": 0, "revenue": 0}
        for i in range(6, -1, -1)
    }
    # Weekly (last 4 weeks)
    weekly_map: dict[str, dict[str, int]] = {
        f"W-{w}": {"orders": 0, "revenue": 0} for w in range(3, -1, -1)
    }
    # Monthly (last 6 months)
    monthly_keys: list[str] = []
    for m in range(5, -1, -1):
        year = now.year
        month = now.month - m
        while month <= 0:
            month += 12
            year -= 1
        monthly_keys.append(f"{year:04d}-{month:02d}")
    monthly_map: dict[str, dict[str, int]] = {k: {"orders": 0, "revenue": 0} for k in monthly_keys}

    dish_agg: dict[str, dict] = {}
    status_counts: dict[str, int] = defaultdict(int)
    for o in orders:
        status_counts[o.status] += 1

    for o in valid:
        dt = as_utc(o.created_at)
        dkey = dt.date().isoformat()
        if dkey in daily_map:
            daily_map[dkey]["orders"] += 1
            daily_map[dkey]["revenue"] += o.total_amount

        age_days = (today - dt.date()).days
        if 0 <= age_days < 28:
            wkey = f"W-{age_days // 7}"
            weekly_map[wkey]["orders"] += 1
            weekly_map[wkey]["revenue"] += o.total_amount

        mkey = dt.strftime("%Y-%m")
        if mkey in monthly_map:
            monthly_map[mkey]["orders"] += 1
            monthly_map[mkey]["revenue"] += o.total_amount

        for item in o.items:
            entry = dish_agg.setdefault(
                item.dish_id,
                {"dish_id": item.dish_id, "dish_name": item.dish_name, "quantity_sold": 0, "revenue": 0},
            )
            entry["quantity_sold"] += item.quantity
            entry["revenue"] += item.line_total

    popular = sorted(dish_agg.values(), key=lambda x: (-x["quantity_sold"], -x["revenue"]))[:8]
    return RestaurantAnalyticsRead(
        today_orders=today_orders,
        today_revenue=today_revenue,
        total_orders=len(orders),
        total_revenue=sum(o.total_amount for o in valid),
        daily_sales=[SalesBucket(label=k, orders=v["orders"], revenue=v["revenue"]) for k, v in daily_map.items()],
        weekly_sales=[SalesBucket(label=k, orders=v["orders"], revenue=v["revenue"]) for k, v in weekly_map.items()],
        monthly_sales=[SalesBucket(label=k, orders=v["orders"], revenue=v["revenue"]) for k, v in monthly_map.items()],
        popular_dishes=popular,
        status_distribution=[{"status": s.value, "count": status_counts.get(s.value, 0)} for s in OrderStatus],
    )


@router.patch("/me", response_model=RestaurantProfileRead)
def update_my_restaurant(
    payload: RestaurantProfileUpdate,
    owner: Annotated[User, Depends(require_restaurant_owner_only)],
    db: Annotated[Session, Depends(get_db)],
    restaurant_id: Optional[str] = Query(default=None),
) -> RestaurantProfileRead:
    rest = _resolve_authorized_restaurant(db, owner, restaurant_id)
    updates = payload.model_dump(exclude_unset=True)
    # Restaurant managers may only toggle menu item availability (is_available).
    if owner.role == "restaurant_manager":
        disallowed = set(updates.keys()) - {"is_available"}
        if disallowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Restaurant managers can only toggle dish availability (is_available). "
                    "Editing prices, names, descriptions, or dietary tags requires Restaurant Owner access."
                ),
            )
    for key, val in updates.items():
        if val is not None:
            setattr(rest, key, val.strip() if isinstance(val, str) else val)
    db.add(rest)
    db.commit()
    db.refresh(rest)
    return get_my_restaurant(owner=owner, db=db, restaurant_id=rest.id)


@router.get("/orders", response_model=list[RestaurantOrderRead])
def list_my_restaurant_orders(
    owner: Annotated[User, Depends(require_restaurant_owner)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Optional[str] = Query(default=None, alias="status"),
    restaurant_id: Optional[str] = Query(default=None),
) -> list[RestaurantOrderRead]:
    rest = _resolve_authorized_restaurant(db, owner, restaurant_id)
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant), selectinload(Order.user))
        .where(Order.restaurant_id == rest.id)
        .order_by(Order.created_at.desc())
    )
    if status_filter and status_filter.strip():
        stmt = stmt.where(Order.status == status_filter.strip().upper())
    orders = db.scalars(stmt).unique().all()
    return [_serialize_restaurant_order(o) for o in orders]


@router.get("/orders/{order_id}", response_model=RestaurantOrderRead)
def get_my_restaurant_order(
    order_id: str,
    owner: Annotated[User, Depends(require_restaurant_owner)],
    db: Annotated[Session, Depends(get_db)],
) -> RestaurantOrderRead:
    authorized = _get_authorized_restaurant_map(db, owner)
    if not authorized:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No restaurant is currently assigned to your account.",
        )
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant), selectinload(Order.user))
        .where(Order.id == order_id.strip())
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if order.restaurant_id not in authorized:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot access orders belonging to another restaurant.",
        )
    return _serialize_restaurant_order(order)


@router.patch("/orders/{order_id}/status", response_model=RestaurantOrderRead)
def update_my_restaurant_order_status(
    order_id: str,
    payload: RestaurantOrderStatusUpdate,
    owner: Annotated[User, Depends(require_restaurant_owner)],
    db: Annotated[Session, Depends(get_db)],
) -> RestaurantOrderRead:
    authorized = _get_authorized_restaurant_map(db, owner)
    if not authorized:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No restaurant is currently assigned to your account.",
        )
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant), selectinload(Order.user))
        .where(Order.id == order_id.strip())
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    rest = authorized.get(order.restaurant_id)
    if rest is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot modify orders belonging to another restaurant.",
        )

    current = OrderStatus(order.status)
    target = payload.status
    if current == target:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order is already in status '{current.value}'.",
        )
    allowed = RESTAURANT_OWNER_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid restaurant transition from '{current.value}' to '{target.value}'.",
        )

    now = datetime.now(timezone.utc)
    result = db.execute(
        update(Order)
        .where(Order.id == order.id, Order.status == current.value, Order.restaurant_id == rest.id)
        .values(status=target.value, updated_at=now)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Order status changed concurrently. Refresh and try again.",
        )

    notify_order_status_change(db, order=order, restaurant_name=rest.name, new_status=target)
    db.commit()
    db.expire_all()

    refreshed = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant), selectinload(Order.user))
        .where(Order.id == order.id)
    )
    assert refreshed is not None
    return _serialize_restaurant_order(refreshed)


@router.get("/menu", response_model=list[AdminDishRead])
def list_my_restaurant_menu(
    owner: Annotated[User, Depends(require_restaurant_owner)],
    db: Annotated[Session, Depends(get_db)],
    restaurant_id: Optional[str] = Query(default=None),
) -> list[AdminDishRead]:
    rest = _resolve_authorized_restaurant(db, owner, restaurant_id)
    dishes = db.scalars(
        select(Dish).where(Dish.restaurant_id == rest.id).order_by(Dish.id.asc())
    ).all()
    return [_dish_to_read(d, rest) for d in dishes]


@router.post("/menu", response_model=AdminDishRead, status_code=status.HTTP_201_CREATED)
def create_my_restaurant_dish(
    payload: RestaurantDishCreate,
    owner: Annotated[User, Depends(require_restaurant_owner_only)],
    db: Annotated[Session, Depends(get_db)],
    restaurant_id: Optional[str] = Query(default=None),
) -> AdminDishRead:
    rest = _resolve_authorized_restaurant(db, owner, restaurant_id)
    did = payload.id.strip().upper()
    if db.get(Dish, did) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Dish ID '{did}' already exists.",
        )
    dish = Dish(
        id=did,
        restaurant_id=rest.id,
        name=payload.name.strip(),
        veg_type=payload.veg_type.value,
        jain_friendly=bool(payload.jain_friendly and payload.veg_type.value == "veg"),
        spice_level=payload.spice_level,
        allergens=payload.allergens,
        price=payload.price,
        prep_minutes=payload.prep_minutes,
        rating=payload.rating,
        category=payload.category.strip(),
        description=(payload.description.strip() if payload.description else None),
        is_available=payload.is_available,
    )
    db.add(dish)
    db.commit()
    db.refresh(dish)
    return _dish_to_read(dish, rest)


@router.patch("/menu/{dish_id}", response_model=AdminDishRead)
def update_my_restaurant_dish(
    dish_id: str,
    payload: RestaurantDishUpdate,
    owner: Annotated[User, Depends(require_restaurant_owner)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminDishRead:
    authorized = _get_authorized_restaurant_map(db, owner)
    if not authorized:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No restaurant is currently assigned to your account.",
        )
    dish = db.get(Dish, dish_id.strip())
    if dish is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish not found.")
    rest = authorized.get(dish.restaurant_id)
    if rest is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot modify dishes belonging to another restaurant.",
        )

    updates = payload.model_dump(exclude_unset=True)
    # Restaurant managers may only toggle menu item availability (is_available).
    if owner.role == "restaurant_manager":
        disallowed = set(updates.keys()) - {"is_available"}
        if disallowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Restaurant managers can only toggle dish availability (is_available). "
                    "Editing prices, names, descriptions, or dietary tags requires Restaurant Owner access."
                ),
            )
    for key, val in updates.items():
        if key == "description":
            dish.description = val.strip() if isinstance(val, str) and val.strip() else None
            continue
        if val is None:
            continue
        if key == "veg_type":
            setattr(dish, key, val.value if hasattr(val, "value") else str(val))
        else:
            setattr(dish, key, val.strip() if isinstance(val, str) else val)

    if dish.veg_type != "veg":
        dish.jain_friendly = False

    db.add(dish)
    db.commit()
    db.refresh(dish)
    return _dish_to_read(dish, rest)


@router.post("/menu/{dish_id}/image", response_model=AdminDishRead)
async def upload_my_restaurant_dish_image(
    dish_id: str,
    owner: Annotated[User, Depends(require_restaurant_owner_only)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
) -> AdminDishRead:
    """Upload a dish photo (JPG/PNG/WEBP, max 2 MB) strictly for the manager's assigned restaurant."""
    authorized = _get_authorized_restaurant_map(db, owner)
    if not authorized:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No restaurant is currently assigned to your account.",
        )
    dish = db.get(Dish, dish_id.strip())
    if dish is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish not found.")
    rest = authorized.get(dish.restaurant_id)
    if rest is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot upload images for dishes belonging to another restaurant.",
        )

    ext = Path(file.filename or "").suffix.lower()
    if ext not in _ALLOWED_IMAGE_EXTS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unsupported image format. Allowed: .jpg, .jpeg, .png, .webp.",
        )

    data = await file.read(_MAX_IMAGE_BYTES + 1)
    if len(data) == 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Image file is empty.")
    if len(data) > _MAX_IMAGE_BYTES:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Image must be 2 MB or smaller.")

    _UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = f"{dish.id}-{uuid4().hex}{ext}"
    (_UPLOAD_DIR / safe_name).write_bytes(data)

    dish.image_url = f"/uploads/dishes/{safe_name}"
    db.add(dish)
    db.commit()
    db.refresh(dish)
    return _dish_to_read(dish, rest)


@router.delete("/menu/{dish_id}", status_code=status.HTTP_200_OK)
def delete_my_restaurant_dish(
    dish_id: str,
    owner: Annotated[User, Depends(require_restaurant_owner_only)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Delete a dish strictly owned by the manager's restaurant.

    Refuses deletion (409) when referenced by historical order items to preserve order integrity.
    """
    from app.models.cart import CartItem
    from app.models.order import OrderItem

    authorized = _get_authorized_restaurant_map(db, owner)
    if not authorized:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No restaurant is currently assigned to your account.",
        )
    dish = db.get(Dish, dish_id.strip())
    if dish is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish not found.")
    if dish.restaurant_id not in authorized:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot delete dishes belonging to another restaurant.",
        )

    referenced = db.scalar(
        select(func.count(OrderItem.id)).where(OrderItem.dish_id == dish.id)
    ) or 0
    if referenced > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot delete '{dish.name}' because it appears in {referenced} past order(s). "
                "Mark it unavailable instead."
            ),
        )

    for ci in db.scalars(select(CartItem).where(CartItem.dish_id == dish.id)).all():
        db.delete(ci)
    db.delete(dish)
    db.commit()
    return {"status": "deleted", "dish_id": dish.id}


# ==================== Owner-Only Restaurant Staff Management ====================


class OwnerStaffMemberRead(BaseModel):
    id: str
    full_name: str
    email: Optional[str] = None
    role: str
    is_active: bool = True
    created_at: datetime


class OwnerStaffInviteItem(BaseModel):
    id: str
    email: str
    full_name: str
    status: str
    expires_at: datetime
    created_at: datetime


class OwnerStaffResponse(BaseModel):
    restaurant_id: str
    restaurant_name: str
    managers: list[OwnerStaffMemberRead]
    invitations: list[OwnerStaffInviteItem]


class OwnerStaffInviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    full_name: str = Field(..., min_length=1, max_length=120)


class OwnerStaffStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


@router.get("/staff", response_model=OwnerStaffResponse)
def list_my_restaurant_staff(
    owner: Annotated[User, Depends(require_restaurant_owner_only)],
    db: Annotated[Session, Depends(get_db)],
    restaurant_id: Optional[str] = Query(default=None),
) -> OwnerStaffResponse:
    """RESTAURANT_OWNER only: list managers and invitations for an assigned restaurant."""
    rest = _resolve_authorized_restaurant(db, owner, restaurant_id)
    assignments = db.scalars(
        select(RestaurantAssignment)
        .options(selectinload(RestaurantAssignment.user))
        .where(
            RestaurantAssignment.restaurant_id == rest.id,
            RestaurantAssignment.assignment_role == "restaurant_manager",
        )
    ).all()
    managers = [
        OwnerStaffMemberRead(
            id=a.user.id,
            full_name=a.user.full_name or "Restaurant Manager",
            email=a.user.email,
            role=a.user.role,
            is_active=bool(getattr(a.user, "is_active", True)),
            created_at=as_utc(a.user.created_at),
        )
        for a in assignments
        if a.user is not None and a.user.role == "restaurant_manager"
    ]

    now = datetime.now(timezone.utc)
    inv_rows = db.scalars(
        select(AccountInvitation)
        .where(AccountInvitation.role == "restaurant_manager")
        .order_by(AccountInvitation.created_at.desc())
    ).all()
    invitations: list[OwnerStaffInviteItem] = []
    changed = False
    for inv in inv_rows:
        rids = inv.restaurant_ids if isinstance(inv.restaurant_ids, list) else []
        if rest.id not in rids:
            continue
        if inv.status == "pending" and as_utc(inv.expires_at) < now:
            inv.status = "expired"
            db.add(inv)
            changed = True
        invitations.append(
            OwnerStaffInviteItem(
                id=inv.id,
                email=inv.email,
                full_name=inv.full_name,
                status=inv.status,
                expires_at=as_utc(inv.expires_at),
                created_at=as_utc(inv.created_at),
            )
        )
    if changed:
        db.commit()

    return OwnerStaffResponse(
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        managers=managers,
        invitations=invitations,
    )


@router.post("/staff/invite", status_code=status.HTTP_201_CREATED)
def owner_invite_restaurant_manager(
    payload: OwnerStaffInviteRequest,
    owner: Annotated[User, Depends(require_restaurant_owner_only)],
    db: Annotated[Session, Depends(get_db)],
    restaurant_id: Optional[str] = Query(default=None),
) -> dict:
    """RESTAURANT_OWNER only: invite a RESTAURANT_MANAGER strictly to one of their assigned restaurants."""
    rest = _resolve_authorized_restaurant(db, owner, restaurant_id)
    email = str(payload.email).strip().lower()
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    now = datetime.now(timezone.utc)
    for p in db.scalars(
        select(AccountInvitation).where(
            AccountInvitation.email == email,
            AccountInvitation.status == "pending",
        )
    ).all():
        if as_utc(p.expires_at) < now:
            p.status = "expired"
            db.add(p)
        else:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active pending invitation already exists for this email.",
            )

    settings = get_settings()
    raw_token = secrets.token_urlsafe(32)
    inv = AccountInvitation(
        email=email,
        full_name=payload.full_name.strip(),
        role="restaurant_manager",
        restaurant_ids=[rest.id],
        token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
        status="pending",
        expires_at=now + timedelta(hours=settings.invitation_ttl_hours),
        invited_by_user_id=owner.id,
    )
    db.add(inv)
    db.flush()
    record_audit_log(
        db,
        actor=owner,
        action="owner.manager_invited",
        target_type="invitation",
        target_id=inv.id,
        details={"email": email, "restaurant_id": rest.id},
    )
    db.commit()
    db.refresh(inv)

    invite_url = f"{settings.app_frontend_url.rstrip('/')}/restaurant/login?invite_token={raw_token}"
    email_sent = send_invitation_email(
        to_email=email,
        full_name=inv.full_name,
        role_label="Restaurant Manager",
        restaurant_names=[rest.name],
        invite_url=invite_url,
        expires_hours=settings.invitation_ttl_hours,
    )
    is_dev = settings.app_env.strip().lower() in {"development", "dev"}
    return {
        "id": inv.id,
        "email": inv.email,
        "full_name": inv.full_name,
        "status": inv.status,
        "restaurant_id": rest.id,
        "expires_at": as_utc(inv.expires_at).isoformat(),
        "email_sent": email_sent,
        "dev_invite_token": raw_token if is_dev else None,
    }


@router.patch("/staff/{user_id}/status", response_model=OwnerStaffMemberRead)
def owner_toggle_manager_status(
    user_id: str,
    payload: OwnerStaffStatusUpdate,
    owner: Annotated[User, Depends(require_restaurant_owner_only)],
    db: Annotated[Session, Depends(get_db)],
    restaurant_id: Optional[str] = Query(default=None),
) -> OwnerStaffMemberRead:
    """RESTAURANT_OWNER only: activate/deactivate a RESTAURANT_MANAGER assigned to their restaurant."""
    rest = _resolve_authorized_restaurant(db, owner, restaurant_id)
    target = db.get(User, user_id.strip())
    if target is None or target.role != "restaurant_manager":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only restaurant manager accounts assigned to your restaurant can be modified.",
        )
    link = db.scalar(
        select(RestaurantAssignment).where(
            RestaurantAssignment.user_id == target.id,
            RestaurantAssignment.restaurant_id == rest.id,
        )
    )
    if link is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This manager is not assigned to your restaurant.",
        )
    target.is_active = payload.is_active
    db.add(target)
    record_audit_log(
        db,
        actor=owner,
        action="owner.manager_status_changed",
        target_type="user",
        target_id=target.id,
        details={"restaurant_id": rest.id, "is_active": payload.is_active, "email": target.email},
    )
    db.commit()
    db.refresh(target)
    return OwnerStaffMemberRead(
        id=target.id,
        full_name=target.full_name or "Restaurant Manager",
        email=target.email,
        role=target.role,
        is_active=bool(target.is_active),
        created_at=as_utc(target.created_at),
    )
