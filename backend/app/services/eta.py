from __future__ import annotations

import math
from dataclasses import dataclass

from app.config import get_settings

EARTH_RADIUS_KM = 6371.0


@dataclass(frozen=True)
class DeliveryEstimate:
    """Distance-based ETA and delivery fee calculation result."""

    eta_available: bool
    distance_km: float | None
    travel_minutes: int | None
    prep_minutes: int
    eta_minutes: int | None
    delivery_fee: int
    speed_kmh: float | None
    note: str


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in kilometers between two lat/lng points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_KM * c


def estimate_delivery(
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float | None,
    user_lng: float | None,
    prep_minutes: int,
    *,
    speed_kmh: float | None = None,
    base_fee: int | None = None,
    fee_per_km: int | None = None,
) -> DeliveryEstimate:
    """Estimate delivery ETA = prep_minutes + travel time using configured speed.

    If user location coordinates are missing, returns an explicit unavailable ETA
    rather than inventing coordinates or a synthetic travel duration.
    """
    settings = get_settings()
    effective_base_fee = settings.delivery_base_fee if base_fee is None else base_fee
    effective_fee_per_km = settings.delivery_fee_per_km if fee_per_km is None else fee_per_km
    effective_speed = settings.avg_delivery_speed_kmh if speed_kmh is None else speed_kmh

    if user_lat is None or user_lng is None:
        return DeliveryEstimate(
            eta_available=False,
            distance_km=None,
            travel_minutes=None,
            prep_minutes=prep_minutes,
            eta_minutes=None,
            delivery_fee=effective_base_fee,
            speed_kmh=None,
            note="Delivery location coordinates unavailable; ETA cannot be estimated.",
        )

    distance = haversine_km(restaurant_lat, restaurant_lng, user_lat, user_lng)
    travel = 0 if distance == 0 else max(1, math.ceil((distance / effective_speed) * 60.0))
    total_eta = prep_minutes + travel
    fee = effective_base_fee + math.ceil(distance * effective_fee_per_km)

    return DeliveryEstimate(
        eta_available=True,
        distance_km=round(distance, 2),
        travel_minutes=travel,
        prep_minutes=prep_minutes,
        eta_minutes=total_eta,
        delivery_fee=fee,
        speed_kmh=effective_speed,
        note=f"Estimated at {effective_speed:g} km/h Haversine travel + {prep_minutes} min prep.",
    )
