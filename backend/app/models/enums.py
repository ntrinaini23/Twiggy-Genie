from enum import Enum


class DietType(str, Enum):
    VEG = "veg"
    NONVEG = "nonveg"
    JAIN = "jain"
    EGG = "egg"


DIET_ALIASES: dict[str, DietType] = {
    "veg": DietType.VEG,
    "vegetarian": DietType.VEG,
    "nonveg": DietType.NONVEG,
    "non-veg": DietType.NONVEG,
    "non_veg": DietType.NONVEG,
    "non-vegetarian": DietType.NONVEG,
    "jain": DietType.JAIN,
    "egg": DietType.EGG,
    "eggetarian": DietType.EGG,
}


def normalize_diet(value: str) -> DietType:
    """Normalize user-supplied dietary label to canonical DietType."""
    key = value.strip().lower()
    if key not in DIET_ALIASES:
        allowed = ", ".join(sorted(DIET_ALIASES.keys()))
        raise ValueError(f"Unsupported diet '{value}'. Allowed values: {allowed}")
    return DIET_ALIASES[key]


class VegType(str, Enum):
    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"


class OrderStatus(str, Enum):
    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    PREPARING = "PREPARING"
    READY_FOR_PICKUP = "READY_FOR_PICKUP"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


ALLOWED_ORDER_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PLACED: {OrderStatus.ACCEPTED, OrderStatus.REJECTED, OrderStatus.CANCELLED},
    OrderStatus.ACCEPTED: {OrderStatus.PREPARING, OrderStatus.CANCELLED},
    OrderStatus.REJECTED: set(),
    OrderStatus.PREPARING: {OrderStatus.READY_FOR_PICKUP, OrderStatus.OUT_FOR_DELIVERY},
    OrderStatus.READY_FOR_PICKUP: {OrderStatus.OUT_FOR_DELIVERY},
    OrderStatus.OUT_FOR_DELIVERY: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
}

RESTAURANT_OWNER_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PLACED: {OrderStatus.ACCEPTED, OrderStatus.REJECTED},
    OrderStatus.ACCEPTED: {OrderStatus.PREPARING},
    OrderStatus.PREPARING: {OrderStatus.READY_FOR_PICKUP, OrderStatus.OUT_FOR_DELIVERY},
    OrderStatus.READY_FOR_PICKUP: {OrderStatus.OUT_FOR_DELIVERY},
    OrderStatus.OUT_FOR_DELIVERY: {OrderStatus.DELIVERED},
    OrderStatus.REJECTED: set(),
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
}

NEXT_SIMULATED_STATUS: dict[OrderStatus, OrderStatus] = {
    OrderStatus.PLACED: OrderStatus.ACCEPTED,
    OrderStatus.ACCEPTED: OrderStatus.PREPARING,
    OrderStatus.PREPARING: OrderStatus.OUT_FOR_DELIVERY,
    OrderStatus.OUT_FOR_DELIVERY: OrderStatus.DELIVERED,
}

CANCELLABLE_STATUSES: set[OrderStatus] = {
    OrderStatus.PLACED,
    OrderStatus.ACCEPTED,
}
