from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.dependencies import require_admin, require_owner
from app.config import get_settings
from app.models.catalog import Dish, Restaurant
from app.models.enums import ALLOWED_ORDER_TRANSITIONS, OrderStatus
from app.models.governance import AdminAuditLog, RestaurantAssignment
from app.models.order import Order, OrderItem
from app.models.user import User
from app.security import hash_password
from app.services.audit import record_audit_log
from app.schemas.admin import (
    AdminAccountCreate,
    AdminAccountRead,
    AdminAnalyticsResponse,
    AdminAuditLogRead,
    AdminCategoriesResponse,
    AdminCustomerDetail,
    AdminCustomerRead,
    AdminDishCreate,
    AdminDishRead,
    AdminDishUpdate,
    AdminKPIs,
    AdminOrderItemRead,
    AdminOrderRead,
    AdminOrderStatusUpdate,
    AdminOverviewResponse,
    AdminRestaurantCreate,
    AdminRestaurantRead,
    AdminRestaurantUpdate,
    AdminRoleUpdate,
    AdminStatusUpdate,
    AssignRestaurantOwnerRequest,
    AssignedRestaurantRef,
    CategorySummaryItem,
    ManagerStatusUpdate,
    PopularDishItem,
    ReplaceAssignmentsRequest,
    RestaurantOwnerSummary,
    StatusBreakdownItem,
    SystemHealthResponse,
    TopRestaurantItem,
    TrendPoint,
)
from app.services.orders import as_utc

router = APIRouter(prefix="/api/admin", tags=["admin"])

_ACTIVE_STATUSES = {
    OrderStatus.PLACED.value,
    OrderStatus.ACCEPTED.value,
    OrderStatus.PREPARING.value,
    OrderStatus.OUT_FOR_DELIVERY.value,
}


def _serialize_admin_order(order: Order) -> AdminOrderRead:
    current = OrderStatus(order.status)
    allowed_next = sorted(s.value for s in ALLOWED_ORDER_TRANSITIONS.get(current, set()))
    return AdminOrderRead(
        id=order.id,
        user_id=order.user_id,
        customer_name=(order.user.full_name if order.user else "") or "Customer",
        customer_email=order.user.email if order.user else None,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name if order.restaurant else order.restaurant_id,
        restaurant_city=order.restaurant.city if order.restaurant else "",
        status=order.status,
        allowed_next_statuses=allowed_next,
        delivery_address=order.delivery_address,
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        items=[
            AdminOrderItemRead(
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


def _compute_trends(orders: list[Order]) -> list[TrendPoint]:
    buckets: dict[str, dict[str, int]] = defaultdict(lambda: {"orders": 0, "revenue": 0})
    for o in orders:
        day = as_utc(o.created_at).strftime("%Y-%m-%d")
        buckets[day]["orders"] += 1
        if o.status not in {OrderStatus.CANCELLED.value, OrderStatus.REJECTED.value}:
            buckets[day]["revenue"] += o.total_amount
    return [
        TrendPoint(date=day, orders=vals["orders"], revenue=vals["revenue"])
        for day, vals in sorted(buckets.items())
    ]


def _compute_status_distribution(orders: list[Order]) -> list[StatusBreakdownItem]:
    counts: dict[str, int] = defaultdict(int)
    for o in orders:
        counts[o.status] += 1
    ordered_keys = [s.value for s in OrderStatus]
    return [StatusBreakdownItem(status=k, count=counts.get(k, 0)) for k in ordered_keys]


def _compute_popular_dishes(orders: list[Order], limit: int = 8) -> list[PopularDishItem]:
    agg: dict[str, dict] = {}
    for o in orders:
        if o.status in {OrderStatus.CANCELLED.value, OrderStatus.REJECTED.value}:
            continue
        rname = o.restaurant.name if o.restaurant else o.restaurant_id
        for item in o.items:
            entry = agg.get(item.dish_id)
            if entry is None:
                entry = {
                    "dish_id": item.dish_id,
                    "dish_name": item.dish_name,
                    "restaurant_name": rname,
                    "quantity_sold": 0,
                    "revenue": 0,
                }
                agg[item.dish_id] = entry
            entry["quantity_sold"] += item.quantity
            entry["revenue"] += item.line_total
    ranked = sorted(agg.values(), key=lambda x: (-x["quantity_sold"], -x["revenue"]))
    return [PopularDishItem(**row) for row in ranked[:limit]]


def _compute_restaurant_performance(
    restaurants: list[Restaurant], orders: list[Order], limit: int = 8
) -> list[TopRestaurantItem]:
    stats: dict[str, dict[str, int]] = defaultdict(lambda: {"orders": 0, "revenue": 0})
    for o in orders:
        stats[o.restaurant_id]["orders"] += 1
        if o.status != OrderStatus.CANCELLED.value:
            stats[o.restaurant_id]["revenue"] += o.total_amount

    items = [
        TopRestaurantItem(
            restaurant_id=r.id,
            name=r.name,
            city=r.city,
            cuisine=r.cuisine,
            is_open=r.is_open,
            rating=r.rating,
            order_count=stats[r.id]["orders"],
            revenue=stats[r.id]["revenue"],
        )
        for r in restaurants
    ]
    items.sort(key=lambda x: (-x.revenue, -x.order_count, -x.rating))
    return items[:limit]


@router.get("/overview", response_model=AdminOverviewResponse)
def admin_overview(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminOverviewResponse:
    orders = (
        db.scalars(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.restaurant), selectinload(Order.user))
            .order_by(Order.created_at.desc())
        )
        .unique()
        .all()
    )
    restaurants = db.scalars(select(Restaurant)).all()
    total_customers = db.scalar(
        select(func.count()).select_from(User).where(User.is_eval_user.is_(False), User.role == "customer")
    ) or 0
    total_eval_users = db.scalar(
        select(func.count()).select_from(User).where(User.is_eval_user.is_(True))
    ) or 0
    total_dishes = db.scalar(select(func.count()).select_from(Dish)) or 0

    non_cancelled = [o for o in orders if o.status not in {OrderStatus.CANCELLED.value, OrderStatus.REJECTED.value}]
    kpis = AdminKPIs(
        total_orders=len(orders),
        total_revenue=sum(o.total_amount for o in non_cancelled),
        active_orders=sum(1 for o in orders if o.status in _ACTIVE_STATUSES),
        delivered_orders=sum(1 for o in orders if o.status == OrderStatus.DELIVERED.value),
        cancelled_orders=sum(1 for o in orders if o.status == OrderStatus.CANCELLED.value),
        total_customers=total_customers,
        total_eval_users=total_eval_users,
        total_restaurants=len(restaurants),
        open_restaurants=sum(1 for r in restaurants if r.is_open),
        pending_approvals=sum(
            1 for r in restaurants if (getattr(r, "approval_status", "approved") or "approved") == "pending"
        ),
        total_dishes=total_dishes,
    )

    return AdminOverviewResponse(
        kpis=kpis,
        revenue_trends=_compute_trends(orders),
        status_distribution=_compute_status_distribution(orders),
        popular_dishes=_compute_popular_dishes(orders, limit=6),
        top_restaurants=_compute_restaurant_performance(restaurants, orders, limit=6),
        recent_orders=[_serialize_admin_order(o) for o in orders[:8]],
        missing_features=[
            "Inventory stock quantities are not tracked in the dataset/database.",
            "Per-user phone numbers are not stored on the User model.",
            "Full dish ingredient lists and cross-contamination certifications are unavailable in the dataset.",
            "Hosted restaurant/dish photography URLs are not included in the dataset.",
        ],
    )


@router.get("/analytics", response_model=AdminAnalyticsResponse)
def admin_analytics(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    days: Optional[int] = Query(default=30, ge=1, le=3650),
    all_time: bool = Query(default=False),
) -> AdminAnalyticsResponse:
    query = select(Order).options(selectinload(Order.items), selectinload(Order.restaurant))
    user_query = select(User).where(User.is_eval_user.is_(False))
    if not all_time and days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        query = query.where(Order.created_at >= cutoff)
        user_query = user_query.where(User.created_at >= cutoff)

    orders = db.scalars(query.order_by(Order.created_at.asc())).unique().all()
    restaurants = db.scalars(select(Restaurant)).all()
    users = db.scalars(user_query).all()

    non_cancelled = [o for o in orders if o.status not in {OrderStatus.CANCELLED.value, OrderStatus.REJECTED.value}]
    total_revenue = sum(o.total_amount for o in non_cancelled)
    avg_val = round(total_revenue / len(non_cancelled), 2) if non_cancelled else None

    signup_buckets: dict[str, int] = defaultdict(int)
    for u in users:
        day = as_utc(u.created_at).strftime("%Y-%m-%d")
        signup_buckets[day] += 1

    return AdminAnalyticsResponse(
        days=None if all_time else days,
        trends=_compute_trends(orders),
        status_distribution=_compute_status_distribution(orders),
        popular_dishes=_compute_popular_dishes(orders, limit=10),
        restaurant_performance=_compute_restaurant_performance(restaurants, orders, limit=10),
        total_revenue=total_revenue,
        total_orders=len(orders),
        average_order_value=avg_val,
        customer_signups=[
            TrendPoint(date=d, orders=cnt, revenue=0) for d, cnt in sorted(signup_buckets.items())
        ],
    )


@router.get("/orders", response_model=list[AdminOrderRead])
def admin_list_orders(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AdminOrderRead]:
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.restaurant), selectinload(Order.user))
        .order_by(Order.created_at.desc())
        .limit(limit)
    )
    if status_filter and status_filter.strip():
        stmt = stmt.where(Order.status == status_filter.strip().upper())

    orders = db.scalars(stmt).unique().all()
    if search and search.strip():
        q = search.strip().lower()
        orders = [
            o
            for o in orders
            if q in o.id.lower()
            or q in (o.restaurant.name.lower() if o.restaurant else "")
            or q in ((o.user.full_name or "").lower() if o.user else "")
            or q in ((o.user.email or "").lower() if o.user else "")
        ]
    return [_serialize_admin_order(o) for o in orders]


@router.patch("/orders/{order_id}/status", response_model=AdminOrderRead)
def admin_update_order_status(
    order_id: str,
    payload: AdminOrderStatusUpdate,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminOrderRead:
    """Platform ADMIN/OWNER must NOT impersonate restaurant ownership to accept/progress orders."""
    order = db.get(Order, order_id.strip())
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=(
            "Orders must be accepted, rejected, and progressed exclusively by the assigned "
            "RESTAURANT_OWNER via the Restaurant Dashboard (/api/restaurant/orders/{order_id}/status)."
        ),
    )


@router.get("/restaurants", response_model=list[AdminRestaurantRead])
def admin_list_restaurants(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    search: Optional[str] = Query(default=None),
    city: Optional[str] = Query(default=None),
    open_only: Optional[bool] = Query(default=None),
) -> list[AdminRestaurantRead]:
    stmt = (
        select(Restaurant)
        .options(selectinload(Restaurant.owner))
        .order_by(Restaurant.id.asc())
    )
    if city and city.strip():
        stmt = stmt.where(func.lower(Restaurant.city) == city.strip().lower())
    if open_only is not None:
        stmt = stmt.where(Restaurant.is_open.is_(open_only))
    restaurants = db.scalars(stmt).all()

    dish_counts = dict(
        db.execute(select(Dish.restaurant_id, func.count(Dish.id)).group_by(Dish.restaurant_id)).all()
    )
    order_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"count": 0, "rev": 0})
    for rid, status_val, total_val in db.execute(
        select(Order.restaurant_id, Order.status, Order.total_amount)
    ).all():
        order_stats[rid]["count"] += 1
        if status_val != OrderStatus.CANCELLED.value and status_val != OrderStatus.REJECTED.value:
            order_stats[rid]["rev"] += total_val

    if search and search.strip():
        q = search.strip().lower()
        restaurants = [
            r for r in restaurants if q in r.name.lower() or q in r.id.lower() or q in r.cuisine.lower() or q in r.city.lower()
        ]

    return [
        AdminRestaurantRead(
            id=r.id,
            name=r.name,
            city=r.city,
            cuisine=r.cuisine,
            description=r.description,
            lat=r.lat,
            lng=r.lng,
            rating=r.rating,
            open_hours=r.open_hours,
            is_open=r.is_open,
            price_band=r.price_band,
            dish_count=int(dish_counts.get(r.id, 0)),
            order_count=order_stats[r.id]["count"],
            revenue=order_stats[r.id]["rev"],
            approval_status=getattr(r, "approval_status", "approved") or "approved",
            owner_user_id=r.owner_user_id,
            owner_name=(r.owner.full_name if r.owner else None),
            owner_email=(r.owner.email if r.owner else None),
        )
        for r in restaurants
    ]


@router.get("/categories", response_model=AdminCategoriesResponse)
def admin_list_categories(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminCategoriesResponse:
    """Return real DB cuisine counts and dish category counts."""
    cuisine_rows = db.execute(
        select(Restaurant.cuisine, func.count(Restaurant.id))
        .group_by(Restaurant.cuisine)
        .order_by(func.count(Restaurant.id).desc(), Restaurant.cuisine.asc())
    ).all()
    dish_cat_rows = db.execute(
        select(Dish.category, func.count(Dish.id))
        .group_by(Dish.category)
        .order_by(func.count(Dish.id).desc(), Dish.category.asc())
    ).all()
    return AdminCategoriesResponse(
        cuisines=[
            CategorySummaryItem(name=name or "Uncategorized", count=int(cnt), kind="cuisine")
            for name, cnt in cuisine_rows
        ],
        dish_categories=[
            CategorySummaryItem(name=name or "Uncategorized", count=int(cnt), kind="dish_category")
            for name, cnt in dish_cat_rows
        ],
    )


def _build_owner_summaries(db: Session, users: list[User]) -> list[RestaurantOwnerSummary]:
    if not users:
        return []
    uids = [u.id for u in users]
    assignments = db.scalars(
        select(RestaurantAssignment)
        .options(selectinload(RestaurantAssignment.restaurant))
        .where(RestaurantAssignment.user_id.in_(uids))
        .order_by(RestaurantAssignment.restaurant_id.asc())
    ).all()
    refs_by_user: dict[str, list[AssignedRestaurantRef]] = defaultdict(list)
    seen_pairs: set[tuple[str, str]] = set()
    for a in assignments:
        if a.restaurant is None:
            continue
        refs_by_user[a.user_id].append(
            AssignedRestaurantRef(
                id=a.restaurant.id,
                name=a.restaurant.name,
                city=a.restaurant.city,
                assignment_role=a.assignment_role,
            )
        )
        seen_pairs.add((a.user_id, a.restaurant.id))

    # Include any legacy restaurants.owner_user_id links not yet backfilled.
    for r in db.scalars(select(Restaurant).where(Restaurant.owner_user_id.in_(uids))).all():
        if r.owner_user_id and (r.owner_user_id, r.id) not in seen_pairs:
            refs_by_user[r.owner_user_id].append(
                AssignedRestaurantRef(
                    id=r.id,
                    name=r.name,
                    city=r.city,
                    assignment_role="restaurant_manager",
                )
            )

    results: list[RestaurantOwnerSummary] = []
    for u in users:
        refs = refs_by_user.get(u.id, [])
        primary = refs[0] if refs else None
        results.append(
            RestaurantOwnerSummary(
                id=u.id,
                full_name=u.full_name or "Restaurant Manager",
                email=u.email,
                city=u.city,
                role=u.role,
                is_active=bool(getattr(u, "is_active", True)),
                restaurant_id=primary.id if primary else None,
                restaurant_name=primary.name if primary else None,
                assigned_restaurants=refs,
                created_at=as_utc(u.created_at),
            )
        )
    return results


@router.get("/restaurant-owners", response_model=list[RestaurantOwnerSummary])
def admin_list_restaurant_owners(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    role: Optional[str] = Query(default=None),
) -> list[RestaurantOwnerSummary]:
    stmt = select(User).where(User.role.in_(["restaurant_owner", "restaurant_manager"]))
    if role and role.strip():
        cleaned = role.strip().lower()
        if cleaned not in {"restaurant_owner", "restaurant_manager"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="role filter must be 'restaurant_owner' or 'restaurant_manager'.",
            )
        stmt = stmt.where(User.role == cleaned)
    owners = db.scalars(stmt.order_by(User.created_at.desc())).all()
    return _build_owner_summaries(db, list(owners))


@router.put("/restaurant-owners/{user_id}/assignments", response_model=RestaurantOwnerSummary)
def admin_replace_restaurant_assignments(
    user_id: str,
    payload: ReplaceAssignmentsRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> RestaurantOwnerSummary:
    """Replace the full list of restaurants assigned to a restaurant_owner or restaurant_manager."""
    target = db.get(User, user_id.strip())
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    if target.role not in {"restaurant_owner", "restaurant_manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only restaurant owner/manager accounts can hold restaurant assignments.",
        )

    cleaned_ids = list(dict.fromkeys(rid.strip().upper() for rid in payload.restaurant_ids if rid.strip()))
    found_rests: dict[str, Restaurant] = {}
    if cleaned_ids:
        for r in db.scalars(select(Restaurant).where(Restaurant.id.in_(cleaned_ids))).all():
            found_rests[r.id] = r
        missing = [rid for rid in cleaned_ids if rid not in found_rests]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Restaurant(s) not found: {', '.join(missing)}",
            )

    existing = db.scalars(
        select(RestaurantAssignment).where(RestaurantAssignment.user_id == target.id)
    ).all()
    existing_ids = {a.restaurant_id for a in existing}
    target_set = set(cleaned_ids)

    # Remove deselected assignments and keep legacy restaurants.owner_user_id coherent.
    for a in existing:
        if a.restaurant_id not in target_set:
            removed_rid = a.restaurant_id
            db.delete(a)
            db.flush()
            rest = db.get(Restaurant, removed_rid)
            if rest is not None and rest.owner_user_id == target.id:
                replacement = db.scalar(
                    select(RestaurantAssignment)
                    .where(RestaurantAssignment.restaurant_id == removed_rid)
                    .order_by(RestaurantAssignment.created_at.asc())
                )
                rest.owner_user_id = replacement.user_id if replacement else None
                db.add(rest)

    # Add newly selected assignments.
    for rid in cleaned_ids:
        if rid not in existing_ids:
            db.add(
                RestaurantAssignment(
                    user_id=target.id,
                    restaurant_id=rid,
                    assignment_role=target.role,
                    assigned_by_user_id=admin.id,
                )
            )
        rest = found_rests[rid]
        if rest.owner_user_id is None:
            rest.owner_user_id = target.id
            db.add(rest)

    record_audit_log(
        db,
        actor=admin,
        action="restaurant_assignments.replaced",
        target_type="user",
        target_id=target.id,
        details={"restaurant_ids": cleaned_ids, "target_email": target.email, "target_role": target.role},
    )
    db.commit()
    return _build_owner_summaries(db, [target])[0]


@router.patch("/restaurant-owners/{user_id}/status", response_model=RestaurantOwnerSummary)
def admin_toggle_restaurant_manager_status(
    user_id: str,
    payload: ManagerStatusUpdate,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> RestaurantOwnerSummary:
    """Activate or deactivate a RESTAURANT_MANAGER / RESTAURANT_OWNER account."""
    target = db.get(User, user_id.strip())
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    if target.role not in {"restaurant_owner", "restaurant_manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only restaurant manager/owner accounts can be toggled via this endpoint.",
        )
    target.is_active = payload.is_active
    db.add(target)
    record_audit_log(
        db,
        actor=admin,
        action="restaurant_staff.status_changed",
        target_type="user",
        target_id=target.id,
        details={"is_active": payload.is_active, "email": target.email, "role": target.role},
    )
    db.commit()
    db.refresh(target)
    return _build_owner_summaries(db, [target])[0]


@router.post("/restaurants/{restaurant_id}/assign-owner", response_model=AdminRestaurantRead)
def admin_assign_restaurant_owner(
    restaurant_id: str,
    payload: AssignRestaurantOwnerRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminRestaurantRead:
    """Assign an existing restaurant_manager/owner account (supports multi-restaurant!) or create a new one."""
    rest = db.get(Restaurant, restaurant_id.strip())
    if rest is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    existing = db.scalar(select(User).where(User.email == payload.email))
    created_new = False
    if existing is not None:
        if existing.role in {"owner", "admin"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot reassign a platform OWNER or ADMIN account as a restaurant manager.",
            )
        if existing.role not in {"restaurant_owner", "restaurant_manager"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An existing customer account uses this email. Use a dedicated restaurant staff email.",
            )
        owner_user = existing
    else:
        if not payload.password or len(payload.password) < 8:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="A password (min 8 characters) is required to create a new restaurant manager account.",
            )
        owner_user = User(
            email=payload.email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name.strip(),
            city=rest.city,
            diet="veg",
            allergens=[],
            role=payload.role,
            is_eval_user=False,
        )
        db.add(owner_user)
        db.flush()
        created_new = True

    existing_link = db.scalar(
        select(RestaurantAssignment).where(
            RestaurantAssignment.user_id == owner_user.id,
            RestaurantAssignment.restaurant_id == rest.id,
        )
    )
    if existing_link is None:
        db.add(
            RestaurantAssignment(
                user_id=owner_user.id,
                restaurant_id=rest.id,
                assignment_role=owner_user.role,
                assigned_by_user_id=admin.id,
            )
        )

    rest.owner_user_id = owner_user.id
    db.add(rest)
    record_audit_log(
        db,
        actor=admin,
        action="restaurant.owner_assigned",
        target_type="restaurant",
        target_id=rest.id,
        details={
            "user_id": owner_user.id,
            "email": owner_user.email,
            "role": owner_user.role,
            "created_new_account": created_new,
        },
    )
    db.commit()
    db.refresh(rest)

    dish_count = db.scalar(select(func.count(Dish.id)).where(Dish.restaurant_id == rest.id)) or 0
    order_rows = db.execute(
        select(Order.status, Order.total_amount).where(Order.restaurant_id == rest.id)
    ).all()
    return AdminRestaurantRead(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        description=rest.description,
        lat=rest.lat,
        lng=rest.lng,
        rating=rest.rating,
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        dish_count=dish_count,
        order_count=len(order_rows),
        revenue=sum(t for st, t in order_rows if st not in {OrderStatus.CANCELLED.value, OrderStatus.REJECTED.value}),
        approval_status=getattr(rest, "approval_status", "approved") or "approved",
        owner_user_id=owner_user.id,
        owner_name=owner_user.full_name,
        owner_email=owner_user.email,
    )


@router.post("/restaurants/{restaurant_id}/unassign-owner", response_model=AdminRestaurantRead)
def admin_unassign_restaurant_owner(
    restaurant_id: str,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminRestaurantRead:
    """Unassign the current primary restaurant manager/owner from a restaurant without deleting orders."""
    rest = db.get(Restaurant, restaurant_id.strip())
    if rest is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    prev_owner_id = rest.owner_user_id
    if prev_owner_id is not None:
        for link in db.scalars(
            select(RestaurantAssignment).where(
                RestaurantAssignment.restaurant_id == rest.id,
                RestaurantAssignment.user_id == prev_owner_id,
            )
        ).all():
            db.delete(link)
        db.flush()

    next_link = db.scalar(
        select(RestaurantAssignment)
        .where(RestaurantAssignment.restaurant_id == rest.id)
        .order_by(RestaurantAssignment.created_at.asc())
    )
    rest.owner_user_id = next_link.user_id if next_link else None
    db.add(rest)
    record_audit_log(
        db,
        actor=admin,
        action="restaurant.owner_unassigned",
        target_type="restaurant",
        target_id=rest.id,
        details={"previous_owner_user_id": prev_owner_id},
    )
    db.commit()
    db.refresh(rest)

    dish_count = db.scalar(select(func.count(Dish.id)).where(Dish.restaurant_id == rest.id)) or 0
    order_rows = db.execute(
        select(Order.status, Order.total_amount).where(Order.restaurant_id == rest.id)
    ).all()
    next_owner = db.get(User, rest.owner_user_id) if rest.owner_user_id else None
    return AdminRestaurantRead(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        description=rest.description,
        lat=rest.lat,
        lng=rest.lng,
        rating=rest.rating,
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        dish_count=dish_count,
        order_count=len(order_rows),
        revenue=sum(t for st, t in order_rows if st not in {OrderStatus.CANCELLED.value, OrderStatus.REJECTED.value}),
        approval_status=getattr(rest, "approval_status", "approved") or "approved",
        owner_user_id=rest.owner_user_id,
        owner_name=next_owner.full_name if next_owner else None,
        owner_email=next_owner.email if next_owner else None,
    )


@router.post("/restaurants", response_model=AdminRestaurantRead, status_code=status.HTTP_201_CREATED)
def admin_create_restaurant(
    payload: AdminRestaurantCreate,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminRestaurantRead:
    rid = payload.id.strip().upper()
    if db.get(Restaurant, rid) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Restaurant ID '{rid}' already exists.",
        )
    rest = Restaurant(
        id=rid,
        name=payload.name.strip(),
        city=payload.city.strip(),
        cuisine=payload.cuisine.strip(),
        description=payload.description.strip(),
        lat=payload.lat,
        lng=payload.lng,
        rating=payload.rating,
        open_hours=payload.open_hours.strip(),
        is_open=payload.is_open,
        price_band=payload.price_band,
    )
    db.add(rest)
    record_audit_log(
        db,
        actor=admin,
        action="restaurant.created",
        target_type="restaurant",
        target_id=rest.id,
        details={"name": rest.name, "city": rest.city, "cuisine": rest.cuisine},
    )
    db.commit()
    db.refresh(rest)
    return AdminRestaurantRead(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        description=rest.description,
        lat=rest.lat,
        lng=rest.lng,
        rating=rest.rating,
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        dish_count=0,
        order_count=0,
        revenue=0,
    )


@router.patch("/restaurants/{restaurant_id}", response_model=AdminRestaurantRead)
def admin_update_restaurant(
    restaurant_id: str,
    payload: AdminRestaurantUpdate,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminRestaurantRead:
    rest = db.get(Restaurant, restaurant_id.strip())
    if rest is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

    updates = payload.model_dump(exclude_unset=True)
    for key, val in updates.items():
        if val is not None:
            setattr(rest, key, val.strip() if isinstance(val, str) else val)
    db.add(rest)
    record_audit_log(
        db,
        actor=admin,
        action="restaurant.approval_updated" if "approval_status" in updates else "restaurant.updated",
        target_type="restaurant",
        target_id=rest.id,
        details={k: v for k, v in updates.items() if v is not None},
    )
    db.commit()
    db.refresh(rest)

    dish_count = db.scalar(select(func.count(Dish.id)).where(Dish.restaurant_id == rest.id)) or 0
    order_rows = db.execute(
        select(Order.status, Order.total_amount).where(Order.restaurant_id == rest.id)
    ).all()
    return AdminRestaurantRead(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        description=rest.description,
        lat=rest.lat,
        lng=rest.lng,
        rating=rest.rating,
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        dish_count=dish_count,
        order_count=len(order_rows),
        revenue=sum(t for st, t in order_rows if st != OrderStatus.CANCELLED.value and st != OrderStatus.REJECTED.value),
        approval_status=getattr(rest, "approval_status", "approved") or "approved",
        owner_user_id=rest.owner_user_id,
    )


@router.get("/dishes", response_model=list[AdminDishRead])
def admin_list_dishes(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    restaurant_id: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=120, ge=1, le=500),
) -> list[AdminDishRead]:
    stmt = (
        select(Dish)
        .options(selectinload(Dish.restaurant))
        .order_by(Dish.restaurant_id.asc(), Dish.id.asc())
        .limit(limit)
    )
    if restaurant_id and restaurant_id.strip():
        stmt = stmt.where(Dish.restaurant_id == restaurant_id.strip())
    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(func.lower(Dish.name).like(pattern) | func.lower(Dish.id).like(pattern))
    dishes = db.scalars(stmt).all()
    return [
        AdminDishRead(
            id=d.id,
            restaurant_id=d.restaurant_id,
            restaurant_name=d.restaurant.name if d.restaurant else d.restaurant_id,
            name=d.name,
            veg_type=d.veg_type,
            jain_friendly=bool(d.jain_friendly),
            spice_level=d.spice_level,
            allergens=d.allergens if isinstance(d.allergens, list) else [],
            price=d.price,
            prep_minutes=d.prep_minutes,
            rating=d.rating,
            restaurant_is_open=bool(d.restaurant.is_open) if d.restaurant else False,
            ingredients_verified=False,
        )
        for d in dishes
    ]


@router.post("/dishes", response_model=AdminDishRead, status_code=status.HTTP_201_CREATED)
def admin_create_dish(
    payload: AdminDishCreate,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminDishRead:
    did = payload.id.strip().upper()
    if db.get(Dish, did) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Dish ID '{did}' already exists.")
    rest = db.get(Restaurant, payload.restaurant_id.strip())
    if rest is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Restaurant not found.")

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
    )
    db.add(dish)
    db.commit()
    db.refresh(dish)
    return AdminDishRead(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        restaurant_name=rest.name,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=bool(dish.jain_friendly),
        spice_level=dish.spice_level,
        allergens=dish.allergens if isinstance(dish.allergens, list) else [],
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        restaurant_is_open=bool(rest.is_open),
        ingredients_verified=False,
    )


@router.patch("/dishes/{dish_id}", response_model=AdminDishRead)
def admin_update_dish(
    dish_id: str,
    payload: AdminDishUpdate,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminDishRead:
    dish = db.scalar(
        select(Dish).options(selectinload(Dish.restaurant)).where(Dish.id == dish_id.strip())
    )
    if dish is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish not found.")

    updates = payload.model_dump(exclude_unset=True)
    for key, val in updates.items():
        if val is None:
            continue
        if key == "veg_type":
            setattr(dish, key, val.value if hasattr(val, "value") else str(val))
        else:
            setattr(dish, key, val.strip() if isinstance(val, str) else val)

    # Non-veg / egg dishes can never be marked Jain-friendly.
    if dish.veg_type != "veg":
        dish.jain_friendly = False

    db.add(dish)
    db.commit()
    db.refresh(dish)
    return AdminDishRead(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        restaurant_name=dish.restaurant.name if dish.restaurant else dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=bool(dish.jain_friendly),
        spice_level=dish.spice_level,
        allergens=dish.allergens if isinstance(dish.allergens, list) else [],
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        restaurant_is_open=bool(dish.restaurant.is_open) if dish.restaurant else False,
        ingredients_verified=False,
    )


@router.get("/customers", response_model=list[AdminCustomerRead])
def admin_list_customers(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    include_eval: bool = Query(default=False),
    search: Optional[str] = Query(default=None),
) -> list[AdminCustomerRead]:
    stmt = select(User).order_by(User.created_at.desc())
    if not include_eval:
        stmt = stmt.where(User.is_eval_user.is_(False))
    users = db.scalars(stmt).all()

    order_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"count": 0, "spent": 0})
    for uid, status_val, total_val in db.execute(
        select(Order.user_id, Order.status, Order.total_amount)
    ).all():
        order_stats[uid]["count"] += 1
        if status_val != OrderStatus.CANCELLED.value:
            order_stats[uid]["spent"] += total_val

    if search and search.strip():
        q = search.strip().lower()
        users = [
            u
            for u in users
            if q in (u.full_name or "").lower()
            or q in (u.email or "").lower()
            or q in (u.city or "").lower()
        ]

    return [
        AdminCustomerRead(
            id=u.id,
            full_name=u.full_name or "Customer",
            email=u.email,
            city=u.city,
            diet=u.diet,
            allergens=u.allergens if isinstance(u.allergens, list) else [],
            default_budget=u.default_budget,
            address=u.address,
            role=u.role,
            is_eval_user=u.is_eval_user,
            order_count=order_stats[u.id]["count"],
            total_spent=order_stats[u.id]["spent"],
            created_at=as_utc(u.created_at),
        )
        for u in users
    ]


@router.get("/customers/{customer_id}", response_model=AdminCustomerDetail)
def admin_get_customer(
    customer_id: str,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminCustomerDetail:
    u = db.get(User, customer_id.strip())
    if u is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")
    orders = (
        db.scalars(
            select(Order)
            .options(selectinload(Order.items), selectinload(Order.restaurant), selectinload(Order.user))
            .where(Order.user_id == u.id)
            .order_by(Order.created_at.desc())
        )
        .unique()
        .all()
    )
    spent = sum(o.total_amount for o in orders if o.status != OrderStatus.CANCELLED.value)
    return AdminCustomerDetail(
        id=u.id,
        full_name=u.full_name or "Customer",
        email=u.email,
        city=u.city,
        diet=u.diet,
        allergens=u.allergens if isinstance(u.allergens, list) else [],
        default_budget=u.default_budget,
        address=u.address,
        role=u.role,
        is_eval_user=u.is_eval_user,
        order_count=len(orders),
        total_spent=spent,
        created_at=as_utc(u.created_at),
        orders=[_serialize_admin_order(o) for o in orders],
    )


@router.get("/admins", response_model=list[AdminAccountRead])
def owner_list_admins(
    _owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AdminAccountRead]:
    """OWNER-only: list all owner and admin accounts (never exposes password hashes)."""
    accounts = db.scalars(
        select(User)
        .where(User.role.in_(["owner", "admin"]))
        .order_by(User.role.desc(), User.created_at.asc())
    ).all()
    return [
        AdminAccountRead(
            id=u.id,
            full_name=u.full_name or u.role.title(),
            email=u.email,
            city=u.city,
            role=u.role,
            is_active=bool(getattr(u, "is_active", True)),
            created_at=as_utc(u.created_at),
        )
        for u in accounts
    ]


@router.post("/admins", response_model=AdminAccountRead, status_code=status.HTTP_201_CREATED)
def owner_create_admin(
    payload: AdminAccountCreate,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminAccountRead:
    """OWNER-only: create a new operational ADMIN account. Never creates OWNER accounts."""
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )
    admin = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        city=payload.city.strip(),
        diet="veg",
        allergens=[],
        role="admin",
        is_eval_user=False,
    )
    db.add(admin)
    db.flush()
    record_audit_log(
        db,
        actor=owner,
        action="admin.created",
        target_type="user",
        target_id=admin.id,
        details={"email": admin.email, "city": admin.city},
    )
    db.commit()
    db.refresh(admin)
    return AdminAccountRead(
        id=admin.id,
        full_name=admin.full_name,
        email=admin.email,
        city=admin.city,
        role=admin.role,
        is_active=bool(getattr(admin, "is_active", True)),
        created_at=as_utc(admin.created_at),
    )


@router.patch("/admins/{user_id}/status", response_model=AdminAccountRead)
def owner_toggle_admin_status(
    user_id: str,
    payload: AdminStatusUpdate,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminAccountRead:
    """OWNER-only: activate or deactivate an operational ADMIN account."""
    target = db.get(User, user_id.strip())
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    if target.id == owner.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You cannot deactivate your own OWNER account.",
        )
    if target.role == "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="OWNER accounts cannot be deactivated via this endpoint.",
        )
    if target.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target account is not an operational ADMIN.",
        )
    target.is_active = payload.is_active
    db.add(target)
    record_audit_log(
        db,
        actor=owner,
        action="admin.status_changed",
        target_type="user",
        target_id=target.id,
        details={"email": target.email, "is_active": payload.is_active},
    )
    db.commit()
    db.refresh(target)
    return AdminAccountRead(
        id=target.id,
        full_name=target.full_name or target.role.title(),
        email=target.email,
        city=target.city,
        role=target.role,
        is_active=bool(target.is_active),
        created_at=as_utc(target.created_at),
    )


@router.patch("/admins/{user_id}/role", response_model=AdminAccountRead)
def owner_update_admin_role(
    user_id: str,
    payload: AdminRoleUpdate,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminAccountRead:
    """OWNER-only: promote a customer to admin or demote an admin to customer.

    Cannot modify or demote any OWNER account or the caller's own account.
    """
    target = db.get(User, user_id.strip())
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    if target.id == owner.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You cannot modify your own OWNER role.",
        )
    if target.role == "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="OWNER accounts cannot be modified via this endpoint.",
        )
    prev_role = target.role
    target.role = payload.role
    db.add(target)
    record_audit_log(
        db,
        actor=owner,
        action="admin.role_changed",
        target_type="user",
        target_id=target.id,
        details={"email": target.email, "previous_role": prev_role, "new_role": payload.role},
    )
    db.commit()
    db.refresh(target)
    return AdminAccountRead(
        id=target.id,
        full_name=target.full_name or target.role.title(),
        email=target.email,
        city=target.city,
        role=target.role,
        is_active=bool(getattr(target, "is_active", True)),
        created_at=as_utc(target.created_at),
    )


@router.get("/audit-logs", response_model=list[AdminAuditLogRead])
def admin_list_audit_logs(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    action: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AdminAuditLogRead]:
    """Read-only view of administrative audit logs (newest first)."""
    stmt = select(AdminAuditLog).order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc()).limit(limit)
    if action and action.strip():
        stmt = stmt.where(AdminAuditLog.action == action.strip())
    rows = db.scalars(stmt).all()
    return [
        AdminAuditLogRead(
            id=r.id,
            actor_user_id=r.actor_user_id,
            actor_email=r.actor_email,
            actor_role=r.actor_role,
            action=r.action,
            target_type=r.target_type,
            target_id=r.target_id,
            details=r.details if isinstance(r.details, dict) else {},
            created_at=as_utc(r.created_at),
        )
        for r in rows
    ]


@router.get("/system-health", response_model=SystemHealthResponse)
def owner_system_health(
    _owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
) -> SystemHealthResponse:
    """OWNER-only: live system health and configuration status (never exposes secret values)."""
    import sqlite3
    import sys

    settings = get_settings()
    key = (settings.gemini_api_key or "").strip()
    gemini_configured = bool(key and key != "your_gemini_api_key_here")

    restaurants_count = db.scalar(select(func.count()).select_from(Restaurant)) or 0
    dishes_count = db.scalar(select(func.count()).select_from(Dish)) or 0
    customers_count = (
        db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.is_eval_user.is_(False), User.role == "customer")
        )
        or 0
    )
    admins_count = db.scalar(select(func.count()).select_from(User).where(User.role == "admin")) or 0
    owners_count = db.scalar(select(func.count()).select_from(User).where(User.role == "owner")) or 0
    orders_count = db.scalar(select(func.count()).select_from(Order)) or 0

    return SystemHealthResponse(
        status="ok",
        app_name=settings.app_name,
        environment=settings.app_env,
        server_time_utc=datetime.now(timezone.utc),
        python_version=sys.version.split()[0],
        sqlite_version=sqlite3.sqlite_version,
        database_connected=True,
        restaurants_count=restaurants_count,
        dishes_count=dishes_count,
        customers_count=customers_count,
        admins_count=admins_count,
        owners_count=owners_count,
        orders_count=orders_count,
        order_simulator_enabled=settings.order_simulator_enabled,
        order_simulator_interval_seconds=settings.order_simulator_interval_seconds,
        gemini_api_key_configured=gemini_configured,
        gemini_model=settings.gemini_model,
        mcp_endpoint="/mcp",
    )
