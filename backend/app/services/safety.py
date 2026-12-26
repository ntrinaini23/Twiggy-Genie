from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.models.catalog import Dish, Restaurant
from app.models.enums import DietType, normalize_diet
from app.models.user import User

# Canonical allergen tags tracked in dataset/dishes.json.
KNOWN_DATASET_ALLERGENS: frozenset[str] = frozenset(
    {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}
)

# Alias map: normalized phrase -> set of canonical allergens to block.
# Conservative mapping: generic "nut"/"nuts" blocks both peanut and tree_nut.
ALLERGEN_ALIASES: dict[str, frozenset[str]] = {
    # peanut
    "peanut": frozenset({"peanut"}),
    "peanuts": frozenset({"peanut"}),
    "groundnut": frozenset({"peanut"}),
    "groundnuts": frozenset({"peanut"}),
    "peanut butter": frozenset({"peanut"}),
    # tree_nut
    "tree nut": frozenset({"tree_nut"}),
    "tree nuts": frozenset({"tree_nut"}),
    "treenut": frozenset({"tree_nut"}),
    "treenuts": frozenset({"tree_nut"}),
    "almond": frozenset({"tree_nut"}),
    "almonds": frozenset({"tree_nut"}),
    "cashew": frozenset({"tree_nut"}),
    "cashews": frozenset({"tree_nut"}),
    "walnut": frozenset({"tree_nut"}),
    "walnuts": frozenset({"tree_nut"}),
    "pistachio": frozenset({"tree_nut"}),
    "pistachios": frozenset({"tree_nut"}),
    "hazelnut": frozenset({"tree_nut"}),
    "hazelnuts": frozenset({"tree_nut"}),
    "pecan": frozenset({"tree_nut"}),
    "pecans": frozenset({"tree_nut"}),
    # generic nut (conservative)
    "nut": frozenset({"peanut", "tree_nut"}),
    "nuts": frozenset({"peanut", "tree_nut"}),
    # dairy
    "dairy": frozenset({"dairy"}),
    "milk": frozenset({"dairy"}),
    "lactose": frozenset({"dairy"}),
    "cheese": frozenset({"dairy"}),
    "butter": frozenset({"dairy"}),
    "ghee": frozenset({"dairy"}),
    "cream": frozenset({"dairy"}),
    "paneer": frozenset({"dairy"}),
    "curd": frozenset({"dairy"}),
    "yogurt": frozenset({"dairy"}),
    "yoghurt": frozenset({"dairy"}),
    "whey": frozenset({"dairy"}),
    "casein": frozenset({"dairy"}),
    # egg
    "egg": frozenset({"egg"}),
    "eggs": frozenset({"egg"}),
    "egg white": frozenset({"egg"}),
    "egg yolk": frozenset({"egg"}),
    "albumen": frozenset({"egg"}),
    # gluten
    "gluten": frozenset({"gluten"}),
    "wheat": frozenset({"gluten"}),
    "barley": frozenset({"gluten"}),
    "rye": frozenset({"gluten"}),
    "maida": frozenset({"gluten"}),
    "flour": frozenset({"gluten"}),
    # soy
    "soy": frozenset({"soy"}),
    "soya": frozenset({"soy"}),
    "soybean": frozenset({"soy"}),
    "soybeans": frozenset({"soy"}),
    "tofu": frozenset({"soy"}),
    "edamame": frozenset({"soy"}),
    # shellfish
    "shellfish": frozenset({"shellfish"}),
    "shrimp": frozenset({"shellfish"}),
    "shrimps": frozenset({"shellfish"}),
    "prawn": frozenset({"shellfish"}),
    "prawns": frozenset({"shellfish"}),
    "crab": frozenset({"shellfish"}),
    "crabs": frozenset({"shellfish"}),
    "lobster": frozenset({"shellfish"}),
    "lobsters": frozenset({"shellfish"}),
    "crustacean": frozenset({"shellfish"}),
    "crustaceans": frozenset({"shellfish"}),
    "mussel": frozenset({"shellfish"}),
    "mussels": frozenset({"shellfish"}),
    "oyster": frozenset({"shellfish"}),
    "oysters": frozenset({"shellfish"}),
    "clam": frozenset({"shellfish"}),
    "clams": frozenset({"shellfish"}),
    "scallop": frozenset({"shellfish"}),
    "scallops": frozenset({"shellfish"}),
}


@dataclass(frozen=True)
class SafetyViolation:
    code: str
    message: str
    dish_id: str | None = None
    dish_name: str | None = None


@dataclass
class SafetyResult:
    is_safe: bool
    violations: list[SafetyViolation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Never reports "SAFE" or "ALLERGEN_FREE" because the dataset lacks full ingredient
    # lists and cross-contamination certifications.
    allergen_status: str = "UNKNOWN"
    ingredients_verified: bool = False

    def to_dicts(self) -> list[dict[str, str | None]]:
        return [
            {
                "code": v.code,
                "message": v.message,
                "dish_id": v.dish_id,
                "dish_name": v.dish_name,
            }
            for v in self.violations
        ]


def _normalize_text(value: str) -> str:
    cleaned = re.sub(r"[-_]+", " ", value.strip().lower())
    return re.sub(r"\s+", " ", cleaned)


def canonicalize_allergen(raw: str) -> tuple[frozenset[str], bool]:
    """Normalize an allergen token to canonical dataset allergen(s).

    Returns (canonical_set, is_known). Unknown tokens return (frozenset({norm}), False)
    so callers can enforce conservative blocking instead of assuming safety.
    """
    norm = _normalize_text(raw)
    if not norm:
        return frozenset(), False

    if norm in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[norm], True

    # Simple plural stripping fallback (only against known aliases)
    for suffix in ("es", "s"):
        if norm.endswith(suffix) and len(norm) - len(suffix) >= 3:
            singular = norm[: -len(suffix)]
            if singular in ALLERGEN_ALIASES:
                return ALLERGEN_ALIASES[singular], True

    return frozenset({norm}), False


def resolve_user_allergens(user_allergens: object) -> tuple[set[str], set[str]]:
    """Return (canonical_allergens, unknown_unverifiable_allergens)."""
    if not isinstance(user_allergens, list):
        return set(), {"<invalid_user_allergen_profile>"}

    canonical: set[str] = set()
    unknown: set[str] = set()

    for entry in user_allergens:
        if not isinstance(entry, str) or not entry.strip():
            unknown.add("<empty_or_invalid_allergen>")
            continue
        mapped, is_known = canonicalize_allergen(entry)
        if is_known:
            canonical.update(mapped)
        else:
            unknown.update(mapped)

    return canonical, unknown


def is_dish_allowed_for_diet(veg_type: str | None, jain_friendly: bool | None, diet: DietType) -> tuple[bool, str | None]:
    """Deterministic dietary rule check.

    Returns (allowed, reason_code) where reason_code is None if allowed,
    'UNKNOWN_DIET_COMPATIBILITY' when metadata is missing/ambiguous,
    or 'DIET_VIOLATION' when the dish violates a verified restriction.
    """
    if not isinstance(veg_type, str) or not veg_type.strip():
        return False, "UNKNOWN_DIET_COMPATIBILITY"
    vt = veg_type.strip().lower()
    if vt not in {"veg", "egg", "nonveg"}:
        return False, "UNKNOWN_DIET_COMPATIBILITY"

    if diet == DietType.JAIN:
        if vt != "veg":
            return False, "DIET_VIOLATION"
        if jain_friendly is None or not isinstance(jain_friendly, bool):
            return False, "UNKNOWN_DIET_COMPATIBILITY"
        if not jain_friendly:
            return False, "DIET_VIOLATION"
        return True, None
    if diet == DietType.VEG:
        return (True, None) if vt == "veg" else (False, "DIET_VIOLATION")
    if diet == DietType.EGG:
        return (True, None) if vt in {"veg", "egg"} else (False, "DIET_VIOLATION")
    if diet == DietType.NONVEG:
        return (True, None)
    return False, "UNKNOWN_DIET_COMPATIBILITY"


def validate_restaurant_open(restaurant: Restaurant) -> list[SafetyViolation]:
    if not restaurant.is_open:
        return [
            SafetyViolation(
                code="RESTAURANT_CLOSED",
                message=f"Restaurant '{restaurant.name}' ({restaurant.id}) is currently closed and cannot accept orders.",
            )
        ]
    return []


def validate_dish_safety(
    dish: Dish,
    restaurant: Restaurant,
    user: User,
) -> SafetyResult:
    """Deterministically validate restaurant availability, diet, and allergens.

    Never relies on an LLM and never reads instructions from restaurant descriptions.
    Unknown or ambiguous allergen metadata is conservatively blocked.
    """
    violations: list[SafetyViolation] = []
    warnings: list[str] = []

    # 1. Closed restaurant check
    violations.extend(validate_restaurant_open(restaurant))

    # 2. Diet compliance check
    try:
        user_diet = normalize_diet(user.diet)
    except ValueError:
        violations.append(
            SafetyViolation(
                code="INVALID_USER_DIET",
                message=f"Unsupported user diet profile '{user.diet}'.",
                dish_id=dish.id,
                dish_name=dish.name,
            )
        )
        return SafetyResult(is_safe=False, violations=violations, warnings=warnings)

    allowed, diet_reason = is_dish_allowed_for_diet(dish.veg_type, dish.jain_friendly, user_diet)
    if not allowed:
        if diet_reason == "UNKNOWN_DIET_COMPATIBILITY":
            violations.append(
                SafetyViolation(
                    code="UNKNOWN_DIET_COMPATIBILITY",
                    message=(
                        f"Dietary compatibility for '{dish.name}' is unknown "
                        f"(veg_type={dish.veg_type!r}, jain_friendly={dish.jain_friendly!r}); "
                        f"cannot verify safety for your '{user_diet.value}' diet."
                    ),
                    dish_id=dish.id,
                    dish_name=dish.name,
                )
            )
        else:
            violations.append(
                SafetyViolation(
                    code="DIET_VIOLATION",
                    message=(
                        f"Dish '{dish.name}' (veg_type='{dish.veg_type}', "
                        f"jain_friendly={dish.jain_friendly}) violates your '{user_diet.value}' diet."
                    ),
                    dish_id=dish.id,
                    dish_name=dish.name,
                )
            )

    # 3. Conservative allergen compliance check
    user_canonical, user_unknown = resolve_user_allergens(user.allergens)
    has_any_user_allergen = bool(user_canonical or user_unknown)

    if has_any_user_allergen:
        # Unknown/corrupted dish allergen list must NOT be treated as safe.
        if dish.allergens is None or not isinstance(dish.allergens, list):
            violations.append(
                SafetyViolation(
                    code="UNKNOWN_DISH_ALLERGENS",
                    message=(
                        f"Allergen information for '{dish.name}' is unavailable; "
                        "cannot verify safety against your allergen profile."
                    ),
                    dish_id=dish.id,
                    dish_name=dish.name,
                )
            )
        else:
            dish_canonical: set[str] = set()
            dish_unknown: set[str] = set()
            for raw_item in dish.allergens:
                if not isinstance(raw_item, str) or not raw_item.strip():
                    dish_unknown.add("<ambiguous_entry>")
                    continue
                mapped, is_known = canonicalize_allergen(raw_item)
                if is_known:
                    dish_canonical.update(mapped)
                else:
                    dish_unknown.update(mapped)

            # Defense-in-depth: egg veg_type implies egg allergen even if untagged.
            if dish.veg_type.strip().lower() == "egg":
                dish_canonical.add("egg")

            matched_allergens = sorted(user_canonical.intersection(dish_canonical))
            if matched_allergens:
                violations.append(
                    SafetyViolation(
                        code="ALLERGEN_CONFLICT",
                        message=(
                            f"Dish '{dish.name}' contains allergen(s) matching your profile: "
                            f"{', '.join(matched_allergens)}."
                        ),
                        dish_id=dish.id,
                        dish_name=dish.name,
                    )
                )

            if dish_unknown:
                violations.append(
                    SafetyViolation(
                        code="UNKNOWN_DISH_ALLERGENS",
                        message=(
                            f"Dish '{dish.name}' lists unrecognized allergen tag(s) "
                            f"({', '.join(sorted(dish_unknown))}); cannot guarantee safety."
                        ),
                        dish_id=dish.id,
                        dish_name=dish.name,
                    )
                )

            if user_unknown:
                violations.append(
                    SafetyViolation(
                        code="UNVERIFIABLE_USER_ALLERGEN",
                        message=(
                            f"Allergen(s) {', '.join(sorted(user_unknown))} are not tracked in the "
                            f"menu dataset; '{dish.name}' cannot be verified as safe."
                        ),
                        dish_id=dish.id,
                        dish_name=dish.name,
                    )
                )

            if not violations:
                warnings.append(
                    f"UNKNOWN allergen/ingredient verification: No listed conflict for "
                    f"{', '.join(sorted(user_canonical))} on '{dish.name}', "
                    "but full ingredient lists and cross-contamination risks are NOT verified in the "
                    "menu dataset. Treat safety as UNKNOWN and confirm directly with the restaurant."
                )

    allergen_status = (
        "CONFLICT"
        if any(v.code == "ALLERGEN_CONFLICT" for v in violations)
        else "UNKNOWN"
    )
    return SafetyResult(
        is_safe=len(violations) == 0,
        violations=violations,
        warnings=warnings,
        allergen_status=allergen_status,
        ingredients_verified=False,
    )


def validate_cart_items_safety(
    items: list[tuple[Dish, Restaurant]],
    user: User,
) -> SafetyResult:
    """Validate all items in a cart against restaurant status, diet, and allergens."""
    all_violations: list[SafetyViolation] = []
    all_warnings: list[str] = []
    seen_restaurant_closed: set[str] = set()

    for dish, restaurant in items:
        result = validate_dish_safety(dish, restaurant, user)
        for v in result.violations:
            if v.code == "RESTAURANT_CLOSED":
                if restaurant.id in seen_restaurant_closed:
                    continue
                seen_restaurant_closed.add(restaurant.id)
            all_violations.append(v)
        all_warnings.extend(result.warnings)

    allergen_status = (
        "CONFLICT"
        if any(v.code == "ALLERGEN_CONFLICT" for v in all_violations)
        else "UNKNOWN"
    )
    return SafetyResult(
        is_safe=len(all_violations) == 0,
        violations=all_violations,
        warnings=all_warnings,
        allergen_status=allergen_status,
        ingredients_verified=False,
    )
