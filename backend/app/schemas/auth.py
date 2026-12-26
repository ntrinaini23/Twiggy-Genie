import re
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.enums import normalize_diet
from app.schemas.user import UserRead

# Literal OpenAPI/Swagger/UI placeholder strings that must never be stored as real allergens.
# Real rare allergens (e.g. "sesame", "mustard", "celery") remain allowed so backend safety
# can conservatively block dishes when the dataset lacks tracking for them.
_INVALID_ALLERGEN_PLACEHOLDERS = frozenset(
    {
        "string",
        "str",
        "null",
        "none",
        "nil",
        "undefined",
        "nan",
        "n/a",
        "na",
        "test",
        "example",
        "placeholder",
        "sample",
        "default",
        "true",
        "false",
        "unknown",
        "other",
        "[]",
        "{}",
    }
)
_INVALID_TEXT_PLACEHOLDERS = frozenset(
    {
        "string",
        "str",
        "null",
        "none",
        "nil",
        "undefined",
        "nan",
        "n/a",
        "na",
        "test",
        "example",
        "placeholder",
        "sample",
        "default",
    }
)
_VALID_ALLERGEN_CHARS_RE = re.compile(r"^[a-z][a-z\s_-]{1,48}$")


def _validate_non_placeholder_city(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("city must not be empty")
    if cleaned.lower() in _INVALID_TEXT_PLACEHOLDERS:
        raise ValueError(
            f"Invalid city '{cleaned}'. Enter a real city name instead of a placeholder."
        )
    return cleaned


def _validate_optional_address(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if cleaned.lower() in _INVALID_TEXT_PLACEHOLDERS:
        raise ValueError(
            f"Invalid address '{cleaned}'. Leave blank or enter a real delivery address."
        )
    return cleaned


def _validate_coordinate_pair(lat: Optional[float], lng: Optional[float]) -> None:
    if (lat is None) != (lng is None):
        raise ValueError("Latitude and longitude must both be provided together, or both omitted.")
    if lat is not None and lng is not None:
        if (abs(lat) == 90.0 and abs(lng) == 180.0):
            raise ValueError(
                "Invalid placeholder coordinates. Provide real delivery coordinates or leave both empty."
            )


def _normalize_allergen_list(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in values:
        if not isinstance(item, str):
            raise ValueError("Allergen entries must be strings.")
        cleaned = item.strip().lower()
        if not cleaned:
            raise ValueError("Allergen entries must not be empty.")
        if cleaned in _INVALID_ALLERGEN_PLACEHOLDERS:
            raise ValueError(
                f"Invalid allergen identifier '{item.strip()}'. Remove schema placeholders and enter real allergens only."
            )
        if not _VALID_ALLERGEN_CHARS_RE.match(cleaned):
            raise ValueError(
                f"Invalid allergen identifier '{item.strip()}'. Use alphabetic allergen names (2–49 characters)."
            )
        if cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


class SignupRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "email": "customer@example.com",
                    "password": "StrongPassword123!",
                    "full_name": "Asha Nair",
                    "city": "Hyderabad",
                    "address": "12 Banjara Hills Road No 1, Hyderabad",
                    "diet": "veg",
                    "allergens": [],
                    "default_budget": 500,
                }
            ]
        }
    )

    email: EmailStr
    password: str = Field(..., min_length=8, max_length=72)
    full_name: str = Field(default="", max_length=120)
    address: Optional[str] = Field(default=None)
    city: str = Field(..., min_length=1, max_length=100)
    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list)
    default_budget: Optional[int] = Field(default=None, gt=0)
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lng: Optional[float] = Field(default=None, ge=-180, le=180)

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("password")
    @classmethod
    def check_password_bytes(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must not exceed 72 UTF-8 bytes.")
        return value

    @field_validator("full_name")
    @classmethod
    def strip_full_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("address")
    @classmethod
    def validate_address(cls, value: Optional[str]) -> Optional[str]:
        return _validate_optional_address(value)

    @field_validator("city")
    @classmethod
    def strip_city(cls, value: str) -> str:
        return _validate_non_placeholder_city(value)

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value: str) -> str:
        return normalize_diet(value).value

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, values: list[str]) -> list[str]:
        return _normalize_allergen_list(values)

    @model_validator(mode="after")
    def validate_coordinates(self) -> "SignupRequest":
        _validate_coordinate_pair(self.lat, self.lng)
        return self


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(..., min_length=1)

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserRead


class ProfileUpdateRequest(BaseModel):
    """Allowlisted mutable profile fields. Identity/auth fields are strictly forbidden."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "full_name": "Asha Nair",
                    "city": "Hyderabad",
                    "address": "12 Banjara Hills Road No 1, Hyderabad",
                    "diet": "veg",
                    "allergens": [],
                    "default_budget": 500,
                }
            ]
        },
    )

    full_name: Optional[str] = Field(default=None, max_length=120)
    address: Optional[str] = Field(default=None)
    city: Optional[str] = Field(default=None, min_length=1, max_length=100)
    diet: Optional[str] = Field(default=None)
    allergens: Optional[list[str]] = Field(default=None)
    default_budget: Optional[int] = Field(default=None, gt=0)
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lng: Optional[float] = Field(default=None, ge=-180, le=180)

    @field_validator("full_name")
    @classmethod
    def strip_full_name(cls, value: Optional[str]) -> Optional[str]:
        return None if value is None else value.strip()

    @field_validator("address")
    @classmethod
    def validate_address(cls, value: Optional[str]) -> Optional[str]:
        return _validate_optional_address(value)

    @field_validator("city")
    @classmethod
    def strip_city(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _validate_non_placeholder_city(value)

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_diet(value).value

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, values: Optional[list[str]]) -> Optional[list[str]]:
        if values is None:
            return None
        return _normalize_allergen_list(values)

    @model_validator(mode="after")
    def validate_coordinates(self) -> "ProfileUpdateRequest":
        # Only enforce pair rule if at least one coordinate field was explicitly provided.
        if "lat" in self.model_fields_set or "lng" in self.model_fields_set:
            if (self.lat is None) != (self.lng is None):
                raise ValueError(
                    "Latitude and longitude must both be provided together, or both set to null."
                )
            _validate_coordinate_pair(self.lat, self.lng)
        return self


class EvalTokenRequest(BaseModel):
    """Mandatory request schema for POST /api/eval/token."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "diet": "veg",
                    "allergens": [],
                    "city": "Kakinada",
                    "budget": 500,
                }
            ]
        }
    )

    diet: str
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(..., min_length=1, max_length=100)
    budget: int = Field(..., gt=0)

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value: str) -> str:
        return normalize_diet(value).value

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, values: list[str]) -> list[str]:
        return _normalize_allergen_list(values)

    @field_validator("city")
    @classmethod
    def strip_city(cls, value: str) -> str:
        return _validate_non_placeholder_city(value)


class EvalTokenResponse(BaseModel):
    """Mandatory response schema for POST /api/eval/token."""

    token: str
