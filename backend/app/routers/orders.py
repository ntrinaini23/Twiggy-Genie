from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models.order import OrderNotification
from app.models.user import User
from app.schemas.commerce import (
    OrderPlaceRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderRead,
)
from app.schemas.restaurant_owner import OrderNotificationRead
from app.services.orders import (
    OrderError,
    as_utc,
    cancel_user_order,
    get_user_order,
    list_user_orders,
    place_order,
    preview_order,
)

router = APIRouter(prefix="/api/orders", tags=["orders"])


def _raise_order_http_error(exc: OrderError) -> HTTPException:
    detail: dict | str
    if exc.violations:
        detail = {"message": exc.message, "violations": exc.violations}
    else:
        detail = exc.message
    return HTTPException(status_code=exc.status_code, detail=detail)


@router.post("/preview", response_model=OrderPreviewResponse, status_code=status.HTTP_200_OK)
def create_order_preview(
    payload: OrderPreviewRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> OrderPreviewResponse:
    """Validate cart, calculate totals/ETA, and return an expiring confirmation_id."""
    try:
        return preview_order(
            db,
            current_user,
            delivery_address=payload.delivery_address,
            lat=payload.lat,
            lng=payload.lng,
        )
    except OrderError as exc:
        raise _raise_order_http_error(exc)


@router.post("", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderPlaceRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> OrderRead:
    """Place an order with explicit confirmation and a valid expiring confirmation_id."""
    try:
        return place_order(
            db,
            current_user,
            confirmation_id=payload.confirmation_id,
            confirmed=payload.confirmed,
        )
    except OrderError as exc:
        raise _raise_order_http_error(exc)


@router.get("", response_model=list[OrderRead], status_code=status.HTTP_200_OK)
def get_orders(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[OrderRead]:
    """List all orders belonging strictly to the authenticated user."""
    return list_user_orders(db, current_user)


@router.get("/notifications", response_model=list[OrderNotificationRead], status_code=status.HTTP_200_OK)
def get_order_notifications(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[OrderNotificationRead]:
    """Return status-change notifications belonging strictly to the authenticated customer."""
    rows = db.scalars(
        select(OrderNotification)
        .where(OrderNotification.user_id == current_user.id)
        .order_by(OrderNotification.created_at.desc())
        .limit(50)
    ).all()
    return [
        OrderNotificationRead(
            id=n.id,
            order_id=n.order_id,
            status=n.status,
            message=n.message,
            is_read=n.is_read,
            created_at=as_utc(n.created_at),
        )
        for n in rows
    ]


@router.post("/notifications/{notification_id}/read", response_model=OrderNotificationRead, status_code=status.HTTP_200_OK)
def mark_notification_read(
    notification_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> OrderNotificationRead:
    """Mark one of the authenticated user's notifications as read."""
    note = db.scalar(
        select(OrderNotification).where(
            OrderNotification.id == notification_id,
            OrderNotification.user_id == current_user.id,
        )
    )
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    note.is_read = True
    db.add(note)
    db.commit()
    db.refresh(note)
    return OrderNotificationRead(
        id=note.id,
        order_id=note.order_id,
        status=note.status,
        message=note.message,
        is_read=note.is_read,
        created_at=as_utc(note.created_at),
    )


@router.get("/{order_id}", response_model=OrderRead, status_code=status.HTTP_200_OK)
def get_order(
    order_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> OrderRead:
    """Retrieve a single order owned by the authenticated user."""
    try:
        return get_user_order(db, current_user, order_id)
    except OrderError as exc:
        raise _raise_order_http_error(exc)


@router.post("/{order_id}/cancel", response_model=OrderRead, status_code=status.HTTP_200_OK)
def cancel_order(
    order_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> OrderRead:
    """Cancel an order if it belongs to the user and is in PLACED or ACCEPTED status."""
    try:
        return cancel_user_order(db, current_user, order_id)
    except OrderError as exc:
        raise _raise_order_http_error(exc)
