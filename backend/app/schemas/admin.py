from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import OrderStatus, VegType
from app.schemas.auth import _normalize_allergen_list


class AdminKPIs(BaseModel):
    total_orders: int
    total_revenue: int
    active_orders: int
    delivered_orders: int
    cancelled_orders: int
    total_customers: int
    total_eval_users: int
    total_restaurants: int
    open_restaurants: int
    pending_approvals: int = 0
    total_dishes: int


class TrendPoint(BaseModel):
    date: str
    orders: int
    revenue: int


class StatusBreakdownItem(BaseModel):
    status: str
    count: int


class PopularDishItem(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_name: str
    quantity_sold: int
    revenue: int


class TopRestaurantItem(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    is_open: bool
    rating: float
    order_count: int
    revenue: int


class AdminOrderItemRead(BaseModel):
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int


class AdminOrderRead(BaseModel):
    id: str
    user_id: str
    customer_name: str
    customer_email: Optional[str] = None
    restaurant_id: str
    restaurant_name: str
    restaurant_city: str
    status: str
    allowed_next_statuses: list[str]
    delivery_address: Optional[str] = None
    subtotal: int
    delivery_fee: int
    total_amount: int
    eta_minutes: Optional[int] = None
    items: list[AdminOrderItemRead]
    created_at: datetime
    updated_at: datetime


class AdminOrderStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: OrderStatus


class AdminOverviewResponse(BaseModel):
    kpis: AdminKPIs
    revenue_trends: list[TrendPoint]
    status_distribution: list[StatusBreakdownItem]
    popular_dishes: list[PopularDishItem]
    top_restaurants: list[TopRestaurantItem]
    recent_orders: list[AdminOrderRead]
    missing_features: list[str]


class AdminAnalyticsResponse(BaseModel):
    days: Optional[int]
    trends: list[TrendPoint]
    status_distribution: list[StatusBreakdownItem]
    popular_dishes: list[PopularDishItem]
    restaurant_performance: list[TopRestaurantItem]
    total_revenue: int
    total_orders: int
    average_order_value: Optional[float] = None
    customer_signups: list[TrendPoint]


class AdminRestaurantRead(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    dish_count: int
    order_count: int
    revenue: int
    approval_status: str = "approved"
    owner_user_id: Optional[str] = None
    owner_name: Optional[str] = None
    owner_email: Optional[str] = None


class AssignRestaurantOwnerRequest(BaseModel):
    """Assign an existing restaurant_manager/restaurant_owner or create a new one for a restaurant."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=255)
    password: Optional[str] = Field(default=None, min_length=8, max_length=72)
    full_name: str = Field(default="Restaurant Manager", min_length=1, max_length=120)
    role: str = Field(default="restaurant_manager")

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[1]:
            raise ValueError("Must be a valid email address.")
        return cleaned

    @field_validator("role")
    @classmethod
    def validate_staff_role(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in {"restaurant_manager", "restaurant_owner"}:
            raise ValueError("Role must be 'restaurant_manager' or 'restaurant_owner'.")
        return cleaned


class AssignedRestaurantRef(BaseModel):
    id: str
    name: str
    city: str
    assignment_role: str


class ReplaceAssignmentsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_ids: list[str] = Field(default_factory=list)


class RestaurantOwnerSummary(BaseModel):
    id: str
    full_name: str
    email: Optional[str] = None
    city: str
    role: str = "restaurant_manager"
    is_active: bool = True
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    assigned_restaurants: list[AssignedRestaurantRef] = Field(default_factory=list)
    created_at: datetime


class ManagerStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


class CategorySummaryItem(BaseModel):
    name: str
    count: int
    kind: str


class AdminCategoriesResponse(BaseModel):
    cuisines: list[CategorySummaryItem]
    dish_categories: list[CategorySummaryItem]


class AdminRestaurantCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=2, max_length=16, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(..., min_length=2, max_length=200)
    city: str = Field(..., min_length=2, max_length=100)
    cuisine: str = Field(..., min_length=2, max_length=100)
    description: str = Field(default="", max_length=2000)
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    rating: float = Field(default=4.0, ge=0, le=5)
    open_hours: str = Field(default="09:00-22:00", min_length=3, max_length=32)
    is_open: bool = Field(default=True)
    price_band: int = Field(default=2, ge=1, le=4)


class AdminRestaurantUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    city: Optional[str] = Field(default=None, min_length=2, max_length=100)
    cuisine: Optional[str] = Field(default=None, min_length=2, max_length=100)
    description: Optional[str] = Field(default=None, max_length=2000)
    rating: Optional[float] = Field(default=None, ge=0, le=5)
    open_hours: Optional[str] = Field(default=None, min_length=3, max_length=32)
    is_open: Optional[bool] = Field(default=None)
    price_band: Optional[int] = Field(default=None, ge=1, le=4)
    approval_status: Optional[str] = Field(default=None)

    @field_validator("approval_status")
    @classmethod
    def validate_approval_status(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if cleaned not in {"approved", "pending", "rejected"}:
            raise ValueError("approval_status must be 'approved', 'pending', or 'rejected'.")
        return cleaned


class AdminDishRead(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    category: str = ""
    description: Optional[str] = None
    is_available: bool = True
    image_url: Optional[str] = None
    restaurant_is_open: bool
    ingredients_verified: bool = False


class AdminDishCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=2, max_length=16, pattern=r"^[A-Za-z0-9_-]+$")
    restaurant_id: str = Field(..., min_length=2, max_length=16)
    name: str = Field(..., min_length=2, max_length=200)
    veg_type: VegType = Field(default=VegType.VEG)
    jain_friendly: bool = Field(default=False)
    spice_level: int = Field(default=1, ge=0, le=5)
    allergens: list[str] = Field(default_factory=list)
    price: int = Field(..., gt=0)
    prep_minutes: int = Field(default=20, gt=0)
    rating: float = Field(default=4.0, ge=0, le=5)

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, values: list[str]) -> list[str]:
        return sorted(_normalize_allergen_list(values))


class AdminDishUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    veg_type: Optional[VegType] = Field(default=None)
    jain_friendly: Optional[bool] = Field(default=None)
    spice_level: Optional[int] = Field(default=None, ge=0, le=5)
    allergens: Optional[list[str]] = Field(default=None)
    price: Optional[int] = Field(default=None, gt=0)
    prep_minutes: Optional[int] = Field(default=None, gt=0)
    rating: Optional[float] = Field(default=None, ge=0, le=5)

    @field_validator("allergens")
    @classmethod
    def clean_allergens(cls, values: Optional[list[str]]) -> Optional[list[str]]:
        if values is None:
            return None
        return sorted(_normalize_allergen_list(values))


class AdminCustomerRead(BaseModel):
    id: str
    full_name: str
    email: Optional[str] = None
    city: str
    diet: str
    allergens: list[str]
    default_budget: Optional[int] = None
    address: Optional[str] = None
    role: str
    is_eval_user: bool
    order_count: int
    total_spent: int
    created_at: datetime


class AdminCustomerDetail(AdminCustomerRead):
    orders: list[AdminOrderRead]


class AdminAccountRead(BaseModel):
    id: str
    full_name: str
    email: Optional[str] = None
    city: str
    role: str
    is_active: bool = True
    created_at: datetime


class AdminStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


class AdminAuditLogRead(BaseModel):
    id: int
    actor_user_id: Optional[str] = None
    actor_email: Optional[str] = None
    actor_role: str
    action: str
    target_type: str
    target_id: str
    details: dict
    created_at: datetime


class AdminAccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=72)
    full_name: str = Field(default="Twiggy Admin", min_length=1, max_length=120)
    city: str = Field(default="Bengaluru", min_length=1, max_length=100)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[1]:
            raise ValueError("Must be a valid email address.")
        return cleaned


class AdminRoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Never allows escalating to 'owner' via HTTP API.
    role: str

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in {"admin", "customer"}:
            raise ValueError("Role must be 'admin' or 'customer'.")
        return cleaned


class SystemHealthResponse(BaseModel):
    status: str
    app_name: str
    environment: str
    server_time_utc: datetime
    python_version: str
    sqlite_version: str
    database_connected: bool
    restaurants_count: int
    dishes_count: int
    customers_count: int
    admins_count: int
    owners_count: int
    orders_count: int
    order_simulator_enabled: bool
    order_simulator_interval_seconds: float
    gemini_api_key_configured: bool
    gemini_model: str
    mcp_endpoint: str
