from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_optional_user
from app.models.user import User
from app.schemas.commerce import RestaurantMenuResponse, RestaurantSearchResponse
from app.services.catalog import get_restaurant_menu, search_restaurants

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.get("", response_model=RestaurantSearchResponse, status_code=status.HTTP_200_OK)
def list_restaurants(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_user)],
    city: Optional[str] = Query(default=None),
    cuisine: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    vegetarian: bool = Query(default=False),
    jain_friendly: bool = Query(default=False),
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    max_price: Optional[int] = Query(default=None, gt=0),
    max_eta: Optional[int] = Query(default=None, gt=0),
    open_only: bool = Query(default=False),
    lat: Optional[float] = Query(default=None, ge=-90, le=90),
    lng: Optional[float] = Query(default=None, ge=-180, le=180),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> RestaurantSearchResponse:
    """Search restaurants from the seeded dataset with optional dietary, price, and ETA filters."""
    eff_lat = lat if (lat is not None and lng is not None) else (current_user.lat if current_user else None)
    eff_lng = lng if (lat is not None and lng is not None) else (current_user.lng if current_user else None)

    try:
        return search_restaurants(
            db,
            city=city,
            cuisine=cuisine,
            search=search,
            vegetarian=vegetarian,
            jain_friendly=jain_friendly,
            min_rating=min_rating,
            max_price=max_price,
            max_eta=max_eta,
            open_only=open_only,
            user_lat=eff_lat,
            user_lng=eff_lng,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get(
    "/{restaurant_id}/menu",
    response_model=RestaurantMenuResponse,
    status_code=status.HTTP_200_OK,
)
def get_menu(
    restaurant_id: str,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_optional_user)],
    lat: Optional[float] = Query(default=None, ge=-90, le=90),
    lng: Optional[float] = Query(default=None, ge=-180, le=180),
) -> RestaurantMenuResponse:
    """Return full menu for the specified restaurant using actual dataset records."""
    eff_lat = lat if (lat is not None and lng is not None) else (current_user.lat if current_user else None)
    eff_lng = lng if (lat is not None and lng is not None) else (current_user.lng if current_user else None)

    menu = get_restaurant_menu(db, restaurant_id, user_lat=eff_lat, user_lng=eff_lng)
    if menu is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )
    return menu
