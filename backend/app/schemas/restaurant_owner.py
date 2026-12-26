from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import OrderStatus, VegType
from app.schemas.auth import _normalize_allergen_list


class AssignedRestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    is_open: bool
    approval_status: str = "approved"
    assignment_role: str = "restaurant_manager"


class RestaurantOrderCounts(BaseModel):
    pending: int = 0
    accepted: int = 0
    preparing: int = 0
    ready_for_pickup: int = 0
    out_for_delivery: int = 0
    delivered: int = 0
    rejected: int = 0
    cancelled: int = 0
    total: int = 0


class RestaurantProfileRead(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    open_hours: str
    is_open: bool
    rating: float
    price_band: int
    owner_user_id: str
    owner_name: str
    owner_email: Optional[str] = None
    owner_role: str = "restaurant_manager"
    dish_count: int
    today_revenue: int = 0
    delivery_base_fee: int = 25
    delivery_fee_per_km: int = 5
    avg_delivery_speed_kmh: float = 25.0
    order_counts: RestaurantOrderCounts


class SalesBucket(BaseModel):
    label: str
    orders: int
    revenue: int


class RestaurantAnalyticsRead(BaseModel):
    today_orders: int
    today_revenue: int
    total_orders: int
    total_revenue: int
    daily_sales: list[SalesBucket]
    weekly_sales: list[SalesBucket]
    monthly_sales: list[SalesBucket]
    popular_dishes: list[dict]
    status_distribution: list[dict]


class RestaurantProfileUpdate(BaseModel):
    """Strictly forbids changing id or owner_user_id."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    open_hours: Optional[str] = Field(default=None, min_length=3, max_length=32)
    is_open: Optional[bool] = Field(default=None)


class RestaurantOrderItemRead(BaseModel):
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int


class RestaurantOrderRead(BaseModel):
    id: str
    customer_name: str
    delivery_address: Optional[str] = None
    restaurant_id: str
    restaurant_name: str
    status: OrderStatus
    allowed_next_statuses: list[OrderStatus]
    subtotal: int
    delivery_fee: int
    total_amount: int
    eta_minutes: Optional[int] = None
    items: list[RestaurantOrderItemRead]
    created_at: datetime
    updated_at: datetime


class RestaurantOrderStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: OrderStatus


class RestaurantDishCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=2, max_length=16, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(..., min_length=2, max_length=200)
    veg_type: VegType = Field(default=VegType.VEG)
    jain_friendly: bool = Field(default=False)
    spice_level: int = Field(default=1, ge=0, le=5)
    allergens: list[str] = Field(default_factory=list)
    price: int = Field(..., gt=0)
    prep_minutes: int = Field(default=20, gt=0)
    rating: float = Field(default=4.0, ge=0, le=5)
    category: str = Field(default="", max_length=80)
    description: Optional[str] = Field(default=None, max_length=1000)
    is_available: bool = Field(default=True)

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, values: list[str]) -> list[str]:
        return sorted(_normalize_allergen_list(values))


class RestaurantDishUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    veg_type: Optional[VegType] = Field(default=None)
    jain_friendly: Optional[bool] = Field(default=None)
    spice_level: Optional[int] = Field(default=None, ge=0, le=5)
    allergens: Optional[list[str]] = Field(default=None)
    price: Optional[int] = Field(default=None, gt=0)
    prep_minutes: Optional[int] = Field(default=None, gt=0)
    rating: Optional[float] = Field(default=None, ge=0, le=5)
    category: Optional[str] = Field(default=None, max_length=80)
    description: Optional[str] = Field(default=None, max_length=1000)
    is_available: Optional[bool] = Field(default=None)

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, values: Optional[list[str]]) -> Optional[list[str]]:
        if values is None:
            return None
        return sorted(_normalize_allergen_list(values))


class OrderNotificationRead(BaseModel):
    id: int
    order_id: str
    status: str
    message: str
    is_read: bool
    created_at: datetime
