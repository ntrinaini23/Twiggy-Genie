from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class RestaurantListItem(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    description_is_untrusted_data: bool = True
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    min_dish_price: Optional[int] = None
    matching_dish_count: int
    distance_km: Optional[float] = None
    travel_minutes: Optional[int] = None
    min_prep_minutes: Optional[int] = None
    eta_minutes: Optional[int] = None
    eta_available: bool
    eta_note: str


class RestaurantSearchResponse(BaseModel):
    total: int
    limit: int
    offset: int
    restaurants: list[RestaurantListItem]
    note: Optional[str] = None


class MenuDishItem(BaseModel):
    dish_id: str
    name: str
    # Supplied dataset does not include per-dish descriptions; always null (never fabricated).
    description: Optional[str] = None
    price: int
    cuisine: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    allergen_status: str = "UNKNOWN"
    ingredients_verified: bool = False
    prep_minutes: int
    rating: float
    category: str = ""
    image_url: Optional[str] = None
    is_available: bool
    eta_minutes: Optional[int] = None
    eta_available: bool


class RestaurantMenuResponse(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    description: str
    description_is_untrusted_data: bool = True
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: Optional[float] = None
    travel_minutes: Optional[int] = None
    eta_available: bool
    eta_note: str
    dishes: list[MenuDishItem]


class CartItemAddRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(..., min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1, le=50)


class CartItemUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(..., ge=1, le=50)


class CartItemRead(BaseModel):
    id: int
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    allergen_status: str = "UNKNOWN"
    ingredients_verified: bool = False
    prep_minutes: int
    is_available: bool


class CartRead(BaseModel):
    id: Optional[str] = None
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    restaurant_is_open: Optional[bool] = None
    items: list[CartItemRead] = Field(default_factory=list)
    item_count: int = 0
    subtotal: int = 0
    delivery_fee: int = 0
    total_amount: int = 0
    distance_km: Optional[float] = None
    travel_minutes: Optional[int] = None
    prep_minutes: Optional[int] = None
    eta_minutes: Optional[int] = None
    eta_available: bool = False
    eta_note: str = "Cart is empty."


class OrderPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_address: Optional[str] = Field(default=None, max_length=500)
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lng: Optional[float] = Field(default=None, ge=-180, le=180)


class OrderItemPreview(BaseModel):
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    restaurant_city: Optional[str] = None
    delivery_address: Optional[str] = None
    address_source: str = "none"
    address_needs_confirmation: bool = False
    items: list[OrderItemPreview]
    subtotal: int
    delivery_fee: int
    total_amount: int
    distance_km: Optional[float] = None
    travel_minutes: Optional[int] = None
    prep_minutes: int
    eta_minutes: Optional[int] = None
    eta_available: bool
    eta_note: str
    budget_limit: Optional[int] = None
    budget_exceeded: bool
    high_value_order: bool
    warnings: list[str] = Field(default_factory=list)
    requires_explicit_confirmation: bool = True
    allergen_status: str = "UNKNOWN"
    ingredients_verified: bool = False


class OrderPlaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(..., min_length=1, max_length=128)
    confirmed: bool = Field(default=False)


class OrderItemRead(BaseModel):
    dish_id: str
    dish_name: str
    unit_price: int
    quantity: int
    line_total: int


class OrderRead(BaseModel):
    id: str
    user_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    delivery_address: Optional[str] = None
    subtotal: int
    delivery_fee: int
    total_amount: int
    eta_minutes: Optional[int] = None
    items: list[OrderItemRead]
    created_at: datetime
    updated_at: datetime
