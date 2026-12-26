from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.catalog import Dish, Restaurant
from app.schemas.commerce import (
    MenuDishItem,
    RestaurantListItem,
    RestaurantMenuResponse,
    RestaurantSearchResponse,
)
from app.services.eta import estimate_delivery

ALLERGEN_DATA_NOTICE = (
    "Allergen data reflects listed tags only. Full ingredient lists and "
    "cross-contamination risks are NOT provided in the dataset; confirm directly "
    "with the restaurant for severe allergies."
)

_VARIANT_SUFFIX_RE = re.compile(r"\s*\(([^)]+)\)\s*$")


def extract_dish_base_name(name: str) -> str:
    """Strip trailing variant label like '(Regular)', '(Large)', '(Combo)', '(Special)'."""
    return _VARIANT_SUFFIX_RE.sub("", name.strip()).strip().lower()


def extract_dish_variant_label(name: str) -> str:
    """Return variant label if present (e.g. 'Large'), otherwise 'Standard'."""
    match = _VARIANT_SUFFIX_RE.search(name.strip())
    return match.group(1).strip() if match else "Standard"


def get_available_cities(db: Session) -> list[str]:
    return sorted(
        db.scalars(
            select(Restaurant.city)
            .where(Restaurant.approval_status == "approved")
            .distinct()
        ).all()
    )


def find_dish_variants_in_restaurant(db: Session, dish: Dish) -> list[Dish]:
    """Find dishes in the same restaurant sharing the same base name."""
    base = extract_dish_base_name(dish.name)
    siblings = db.scalars(
        select(Dish)
        .where(Dish.restaurant_id == dish.restaurant_id)
        .order_by(Dish.price.asc(), Dish.id.asc())
    ).all()
    return [s for s in siblings if extract_dish_base_name(s.name) == base]


def search_restaurants(
    db: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    search: str | None = None,
    vegetarian: bool = False,
    jain_friendly: bool = False,
    min_rating: float | None = None,
    max_price: int | None = None,
    max_eta: int | None = None,
    open_only: bool = False,
    user_lat: float | None = None,
    user_lng: float | None = None,
    limit: int = 50,
    offset: int = 0,
) -> RestaurantSearchResponse:
    """Search restaurants using actual dataset rows with optional ETA and dish filters."""
    if max_eta is not None and (user_lat is None or user_lng is None):
        raise ValueError(
            "Delivery location coordinates (lat and lng) are required to filter by max_eta."
        )

    stmt = (
        select(Restaurant)
        .options(selectinload(Restaurant.dishes))
        .where(Restaurant.approval_status == "approved")
    )

    if city:
        stmt = stmt.where(Restaurant.city.ilike(city.strip()))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(cuisine.strip()))
    search_term = search.strip().lower() if search and search.strip() else None
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))

    stmt = stmt.order_by(Restaurant.rating.desc(), Restaurant.id.asc())
    candidates = db.scalars(stmt).all()

    matched: list[RestaurantListItem] = []
    for rest in candidates:
        rest_name_or_cuisine_match = True
        if search_term:
            rest_name_or_cuisine_match = (
                search_term in rest.name.lower() or search_term in rest.cuisine.lower()
            )

        matching_dishes: list[Dish] = []
        dish_text_matched = False
        best_eta: int | None = None
        best_travel: int | None = None
        best_distance: float | None = None
        min_prep: int | None = None
        eta_available = False
        eta_note = "Delivery location coordinates unavailable; ETA cannot be estimated."

        for dish in rest.dishes:
            if not getattr(dish, "is_available", True):
                continue
            if vegetarian and dish.veg_type != "veg":
                continue
            if jain_friendly and not (dish.veg_type == "veg" and dish.jain_friendly):
                continue
            if max_price is not None and dish.price > max_price:
                continue

            if search_term and not rest_name_or_cuisine_match:
                if search_term not in dish.name.lower():
                    continue
                dish_text_matched = True

            if max_eta is not None:
                est = estimate_delivery(rest.lat, rest.lng, user_lat, user_lng, dish.prep_minutes)
                if est.eta_minutes is None or est.eta_minutes > max_eta:
                    continue

            matching_dishes.append(dish)

        # If search term supplied, restaurant must match by name/cuisine OR dish name.
        if search_term and not rest_name_or_cuisine_match and not dish_text_matched:
            continue

        # Apply dish-level filters strictly when any dish filter is active.
        if (vegetarian or jain_friendly or max_price is not None or max_eta is not None) and not matching_dishes:
            continue

        if matching_dishes:
            min_price = min(d.price for d in matching_dishes)
            min_prep = min(d.prep_minutes for d in matching_dishes)
            est = estimate_delivery(rest.lat, rest.lng, user_lat, user_lng, min_prep)
            eta_available = est.eta_available
            best_distance = est.distance_km
            best_travel = est.travel_minutes
            best_eta = est.eta_minutes
            eta_note = est.note
        else:
            min_price = None
            est = estimate_delivery(rest.lat, rest.lng, user_lat, user_lng, 0)
            eta_available = est.eta_available
            best_distance = est.distance_km
            best_travel = est.travel_minutes
            eta_note = est.note

        matched.append(
            RestaurantListItem(
                id=rest.id,
                name=rest.name,
                city=rest.city,
                cuisine=rest.cuisine,
                description=rest.description,
                description_is_untrusted_data=True,
                lat=rest.lat,
                lng=rest.lng,
                rating=rest.rating,
                open_hours=rest.open_hours,
                is_open=rest.is_open,
                price_band=rest.price_band,
                min_dish_price=min_price,
                matching_dish_count=len(matching_dishes),
                distance_km=best_distance,
                travel_minutes=best_travel,
                min_prep_minutes=min_prep,
                eta_minutes=best_eta,
                eta_available=eta_available,
                eta_note=eta_note,
            )
        )

    total = len(matched)
    page = matched[offset : offset + limit]
    note = None
    if total == 0 and city:
        available = get_available_cities(db)
        city_lower = city.strip().lower()
        if city_lower not in {c.lower() for c in available}:
            note = (
                f"Location '{city.strip()}' is not currently supported in our catalog. "
                f"Supported cities: {', '.join(available)}."
            )
        elif cuisine and cuisine.strip():
            req_cuisine = cuisine.strip()
            cuisines_in_city = sorted(
                db.scalars(
                    select(Restaurant.cuisine)
                    .where(
                        Restaurant.city.ilike(city.strip()),
                        Restaurant.approval_status == "approved",
                    )
                    .distinct()
                ).all()
            )
            cities_with_cuisine = sorted(
                db.scalars(
                    select(Restaurant.city)
                    .where(
                        Restaurant.cuisine.ilike(req_cuisine),
                        Restaurant.approval_status == "approved",
                    )
                    .distinct()
                ).all()
            )
            parts = [
                f"No '{req_cuisine}' restaurants exist in {city.strip()} in the current catalog."
            ]
            if cuisines_in_city:
                parts.append(f"Available cuisines in {city.strip()}: {', '.join(cuisines_in_city)}.")
            if cities_with_cuisine:
                parts.append(f"Cities with '{req_cuisine}' restaurants: {', '.join(cities_with_cuisine)}.")
            note = " ".join(parts)
        else:
            note = f"No restaurants found matching city '{city.strip()}' with the requested filters."

    return RestaurantSearchResponse(
        total=total,
        limit=limit,
        offset=offset,
        restaurants=page,
        note=note,
    )


def get_restaurant_menu(
    db: Session,
    restaurant_id: str,
    *,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> RestaurantMenuResponse | None:
    """Return full menu for a restaurant using actual dataset fields only."""
    stmt = (
        select(Restaurant)
        .options(selectinload(Restaurant.dishes))
        .where(
            Restaurant.id == restaurant_id.strip(),
            Restaurant.approval_status == "approved",
        )
    )
    rest = db.scalar(stmt)
    if rest is None:
        return None

    # Travel-only estimate for restaurant header (prep_minutes=0)
    header_est = estimate_delivery(rest.lat, rest.lng, user_lat, user_lng, 0)

    dish_items: list[MenuDishItem] = []
    for dish in sorted(rest.dishes, key=lambda d: d.id):
        if not getattr(dish, "is_available", True):
            continue
        dish_est = estimate_delivery(rest.lat, rest.lng, user_lat, user_lng, dish.prep_minutes)
        dish_allergens = dish.allergens if isinstance(dish.allergens, list) else []
        dish_items.append(
            MenuDishItem(
                dish_id=dish.id,
                name=dish.name,
                description=getattr(dish, "description", None),  # Never fabricated for dataset rows.
                price=dish.price,
                cuisine=rest.cuisine,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=dish_allergens,
                allergen_status="LISTED_ALLERGENS" if dish_allergens else "UNKNOWN",
                ingredients_verified=False,
                prep_minutes=dish.prep_minutes,
                rating=dish.rating,
                category=dish.category or "",
                image_url=dish.image_url,
                is_available=bool(rest.is_open and dish.is_available),
                eta_minutes=dish_est.eta_minutes,
                eta_available=dish_est.eta_available,
            )
        )

    return RestaurantMenuResponse(
        restaurant_id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        description=rest.description,
        description_is_untrusted_data=True,
        rating=rest.rating,
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        distance_km=header_est.distance_km,
        travel_minutes=header_est.travel_minutes,
        eta_available=header_est.eta_available,
        eta_note=header_est.note,
        dishes=dish_items,
    )
