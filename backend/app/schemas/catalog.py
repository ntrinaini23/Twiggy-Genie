from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import VegType


class RestaurantSchema(BaseModel):
    """Pydantic schema matching dataset/restaurants.json & restaurants.csv."""

    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)

    id: str = Field(..., min_length=1, max_length=16)
    name: str = Field(..., min_length=1, max_length=200)
    city: str = Field(..., min_length=1, max_length=100)
    cuisine: str = Field(..., min_length=1, max_length=100)
    description: str = Field(..., min_length=1)
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    rating: float = Field(..., ge=0, le=5)
    open_hours: str = Field(..., min_length=1, max_length=32)
    is_open: bool
    price_band: int = Field(..., ge=1, le=4)


class DishSchema(BaseModel):
    """Pydantic schema matching dataset/dishes.json & dishes.csv."""

    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)

    id: str = Field(..., min_length=1, max_length=16)
    restaurant_id: str = Field(..., min_length=1, max_length=16)
    name: str = Field(..., min_length=1, max_length=200)
    veg_type: VegType
    jain_friendly: bool
    spice_level: int = Field(..., ge=0, le=5)
    allergens: list[str] = Field(default_factory=list)
    price: int = Field(..., gt=0)
    prep_minutes: int = Field(..., gt=0)
    rating: float = Field(..., ge=0, le=5)

    @field_validator("allergens", mode="before")
    @classmethod
    def parse_allergens(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [part.strip().lower() for part in value.split(";") if part.strip()]
        if isinstance(value, list):
            return [str(part).strip().lower() for part in value if str(part).strip()]
        raise ValueError(f"Unsupported allergens value: {value!r}")
