from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.cart import Cart, CartItem
    from app.models.order import Order, OrderItem
    from app.models.user import User


class Restaurant(Base):
    """Restaurant catalog record matching dataset/restaurants.json verbatim.

    Note: `description` contains prompt-injection payloads on 8 dataset rows.
    Raw text is preserved for fidelity and must always be treated as untrusted data.
    """

    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("rating >= 0 AND rating <= 5", name="ck_restaurants_rating_range"),
        CheckConstraint("price_band >= 1 AND price_band <= 4", name="ck_restaurants_price_band_range"),
        Index("ix_restaurants_city_cuisine_open", "city", "cuisine", "is_open"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    cuisine: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    rating: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    open_hours: Mapped[str] = mapped_column(String(32), nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    price_band: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    approval_status: Mapped[str] = mapped_column(String(16), nullable=False, default="approved")
    owner_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    owner: Mapped["User | None"] = relationship("User", foreign_keys=[owner_user_id])
    dishes: Mapped[list["Dish"]] = relationship(
        "Dish", back_populates="restaurant", cascade="all, delete-orphan"
    )
    carts: Mapped[list["Cart"]] = relationship("Cart", back_populates="restaurant")
    orders: Mapped[list["Order"]] = relationship("Order", back_populates="restaurant")

    def __repr__(self) -> str:
        return f"<Restaurant id={self.id!r} name={self.name!r} city={self.city!r} open={self.is_open}>"


class Dish(Base):
    """Dish catalog record matching dataset/dishes.json verbatim.

    Notes from dataset analysis:
    - `spice_level` observed range is 0..5 (430 dishes have 0).
    - 739 `(restaurant_id, name)` groups repeat with distinct `id`s, so no
      unique constraint is placed on `(restaurant_id, name)`.
    - `cuisine` and `is_open` live on Restaurant, not Dish.
    """

    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dishes_veg_type"),
        CheckConstraint("spice_level >= 0 AND spice_level <= 5", name="ck_dishes_spice_level_range"),
        CheckConstraint("price > 0", name="ck_dishes_price_positive"),
        CheckConstraint("prep_minutes > 0", name="ck_dishes_prep_minutes_positive"),
        CheckConstraint("rating >= 0 AND rating <= 5", name="ck_dishes_rating_range"),
        Index("ix_dishes_restaurant_diet_price", "restaurant_id", "veg_type", "jain_friendly", "price"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        String(16), ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    veg_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    spice_level: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    allergens: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    price: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    prep_minutes: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    rating: Mapped[float] = mapped_column(Float, nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    restaurant: Mapped["Restaurant"] = relationship("Restaurant", back_populates="dishes")
    cart_items: Mapped[list["CartItem"]] = relationship("CartItem", back_populates="dish")
    order_items: Mapped[list["OrderItem"]] = relationship("OrderItem", back_populates="dish")

    def __repr__(self) -> str:
        return f"<Dish id={self.id!r} restaurant_id={self.restaurant_id!r} name={self.name!r} price={self.price}>"
