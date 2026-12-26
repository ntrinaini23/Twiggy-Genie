from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.commerce import CartItemAddRequest, CartItemUpdateRequest, CartRead
from app.services.cart import (
    CartError,
    add_item_to_cart,
    remove_cart_item,
    serialize_cart,
    update_cart_item,
)

router = APIRouter(prefix="/api/cart", tags=["cart"])


def _raise_cart_http_error(exc: CartError) -> HTTPException:
    detail: dict | str
    if exc.violations:
        detail = {"message": exc.message, "violations": exc.violations}
    else:
        detail = exc.message
    return HTTPException(status_code=exc.status_code, detail=detail)


@router.get("", response_model=CartRead, status_code=status.HTTP_200_OK)
def get_cart(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartRead:
    """Retrieve the authenticated user's isolated shopping cart."""
    return serialize_cart(db, current_user)


@router.post("/items", response_model=CartRead, status_code=status.HTTP_201_CREATED)
def add_cart_item(
    payload: CartItemAddRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartRead:
    """Add a dish to the authenticated user's cart after safety & availability checks."""
    try:
        return add_item_to_cart(db, current_user, payload.dish_id, payload.quantity)
    except CartError as exc:
        raise _raise_cart_http_error(exc)


@router.put("/items/{item_id}", response_model=CartRead, status_code=status.HTTP_200_OK)
def update_item(
    item_id: int,
    payload: CartItemUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartRead:
    """Update quantity for an item in the authenticated user's cart."""
    try:
        return update_cart_item(db, current_user, item_id, payload.quantity)
    except CartError as exc:
        raise _raise_cart_http_error(exc)


@router.delete("/items/{item_id}", response_model=CartRead, status_code=status.HTTP_200_OK)
def delete_item(
    item_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CartRead:
    """Remove an item from the authenticated user's cart."""
    try:
        return remove_cart_item(db, current_user, item_id)
    except CartError as exc:
        raise _raise_cart_http_error(exc)
