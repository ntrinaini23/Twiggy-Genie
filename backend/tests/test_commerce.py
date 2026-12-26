from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.models import Dish, Order, OrderConfirmation, OrderStatus, Restaurant, User
from app.seed.seed_db import seed_database
from app.services.eta import estimate_delivery
from app.services.order_simulator import process_due_orders
from app.services.orders import OrderError, transition_order_status
from app.services.safety import canonicalize_allergen, validate_dish_safety


@pytest.fixture()
def commerce_env(tmp_path: Path, monkeypatch):
    """Isolated SQLite DB seeded with the real dataset + FastAPI TestClient."""
    db_file = tmp_path / "test_commerce.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(main_module.settings, "order_simulator_enabled", False)
    main_module.app.dependency_overrides[get_db] = override_get_db
    with TestClient(main_module.app) as client:
        yield client, TestingSession

    main_module.app.dependency_overrides.clear()
    engine.dispose()


def _eval_headers(
    client: TestClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 1000,
    address: str | None = "12 MG Road, Bengaluru",
    lat: float | None = 12.9716,
    lng: float | None = 77.5946,
) -> dict[str, str]:
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert resp.status_code == 200
    headers = {"Authorization": f"Bearer {resp.json()['token']}"}
    profile_patch = {}
    if address is not None:
        profile_patch["address"] = address
    if lat is not None:
        profile_patch["lat"] = lat
    if lng is not None:
        profile_patch["lng"] = lng
    if profile_patch:
        upd = client.put("/api/profile", headers=headers, json=profile_patch)
        assert upd.status_code == 200
    return headers


def _find_dish(Session, *, restaurant_open: bool = True, **filters) -> Dish:
    with Session() as db:
        stmt = select(Dish).join(Restaurant).where(Restaurant.is_open.is_(restaurant_open))
        if "veg_type" in filters:
            stmt = stmt.where(Dish.veg_type == filters["veg_type"])
        if "jain_friendly" in filters:
            stmt = stmt.where(Dish.jain_friendly.is_(filters["jain_friendly"]))
        if "restaurant_id" in filters:
            stmt = stmt.where(Dish.restaurant_id == filters["restaurant_id"])
        for dish in db.scalars(stmt).all():
            if "has_allergen" in filters and filters["has_allergen"] not in dish.allergens:
                continue
            if "no_allergens" in filters and dish.allergens:
                continue
            return dish
    raise AssertionError(f"No dish found matching {filters}")


# 1–5. Restaurant search & filters
def test_restaurant_search_and_empty_city(commerce_env):
    client, _ = commerce_env
    res = client.get("/api/restaurants", params={"city": "Bengaluru"})
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 20
    assert all(r["city"] == "Bengaluru" for r in body["restaurants"])
    assert all(r["description_is_untrusted_data"] is True for r in body["restaurants"])
    assert all(r["eta_available"] is False and r["eta_minutes"] is None for r in body["restaurants"])

    # Unlisted city (e.g. Kakinada) handled gracefully without crashing or faking rows
    empty = client.get("/api/restaurants", params={"city": "Kakinada"})
    assert empty.status_code == 200
    assert empty.json()["total"] == 0
    assert empty.json()["restaurants"] == []
    assert empty.json()["note"] is not None


def test_cuisine_and_open_only_filters(commerce_env):
    client, _ = commerce_env
    res = client.get("/api/restaurants", params={"city": "Bengaluru", "cuisine": "South Indian"})
    assert res.status_code == 200
    assert res.json()["total"] > 0
    assert all(r["cuisine"] == "South Indian" for r in res.json()["restaurants"])

    open_only = client.get("/api/restaurants", params={"open_only": True, "limit": 200})
    assert open_only.status_code == 200
    assert open_only.json()["total"] == 111
    assert all(r["is_open"] is True for r in open_only.json()["restaurants"])


def test_vegetarian_jain_and_price_filters(commerce_env):
    client, Session = commerce_env

    veg = client.get("/api/restaurants", params={"city": "Bengaluru", "vegetarian": True})
    assert veg.status_code == 200
    assert veg.json()["total"] > 0

    jain = client.get("/api/restaurants", params={"city": "Mumbai", "jain_friendly": True})
    assert jain.status_code == 200
    assert jain.json()["total"] > 0
    with Session() as db:
        for r in jain.json()["restaurants"]:
            assert db.scalar(
                select(Dish.id)
                .where(
                    Dish.restaurant_id == r["id"],
                    Dish.veg_type == "veg",
                    Dish.jain_friendly.is_(True),
                )
                .limit(1)
            ) is not None

    price = client.get("/api/restaurants", params={"city": "Bengaluru", "max_price": 150, "min_rating": 4.0})
    assert price.status_code == 200
    assert price.json()["total"] > 0
    assert all(r["rating"] >= 4.0 for r in price.json()["restaurants"])
    assert all(r["min_dish_price"] <= 150 for r in price.json()["restaurants"])


# 6. Delivery ETA
def test_delivery_eta_with_and_without_location():
    no_loc = estimate_delivery(13.04221, 77.61355, None, None, prep_minutes=15)
    assert no_loc.eta_available is False
    assert no_loc.eta_minutes is None
    assert no_loc.distance_km is None
    assert no_loc.travel_minutes is None

    with_loc = estimate_delivery(13.04221, 77.61355, 13.04221, 77.61355, prep_minutes=15, speed_kmh=25.0)
    assert with_loc.eta_available is True
    assert with_loc.distance_km == 0.0
    assert with_loc.travel_minutes == 0
    assert with_loc.eta_minutes == 15

    far = estimate_delivery(13.04221, 77.61355, 12.9716, 77.5946, prep_minutes=10, speed_kmh=25.0)
    assert far.eta_available is True
    assert far.distance_km is not None and far.distance_km > 5
    assert far.eta_minutes == far.prep_minutes + far.travel_minutes


def test_max_eta_filter_requires_location(commerce_env):
    client, _ = commerce_env
    missing = client.get("/api/restaurants", params={"city": "Bengaluru", "max_eta": 30})
    assert missing.status_code == 400

    with_coords = client.get(
        "/api/restaurants",
        params={"city": "Bengaluru", "max_eta": 45, "lat": 12.9716, "lng": 77.5946},
    )
    assert with_coords.status_code == 200
    assert all(
        r["eta_available"] is True and r["eta_minutes"] <= 45
        for r in with_coords.json()["restaurants"]
    )


# 7. Menu retrieval
def test_menu_retrieval_real_dataset(commerce_env):
    client, _ = commerce_env
    res = client.get("/api/restaurants/R001/menu", params={"lat": 12.9716, "lng": 77.5946})
    assert res.status_code == 200
    menu = res.json()
    assert menu["restaurant_id"] == "R001"
    assert menu["cuisine"] == "South Indian"
    assert len(menu["dishes"]) == 25
    d0 = menu["dishes"][0]
    assert d0["dish_id"] == "D0001"
    assert d0["name"] == "Mysore Masala Dosa"
    assert d0["description"] is None  # Dataset has no dish descriptions; never fabricated
    assert d0["price"] == 343
    assert d0["cuisine"] == "South Indian"
    assert d0["veg_type"] == "veg"
    assert d0["jain_friendly"] is False
    assert d0["spice_level"] == 4
    assert d0["allergens"] == []
    assert d0["prep_minutes"] == 10
    assert d0["is_available"] is True
    assert d0["eta_available"] is True and d0["eta_minutes"] > 10

    assert client.get("/api/restaurants/R999/menu").status_code == 404


# 8–11. Cart CRUD & Ownership
def test_cart_add_update_remove_and_price_calculation(commerce_env):
    client, _ = commerce_env
    headers = _eval_headers(client, diet="nonveg", lat=13.04221, lng=77.61355)

    # Empty cart
    empty = client.get("/api/cart", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["total_amount"] == 0

    # Add D0001 (₹343, R001) x 2
    added = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 2})
    assert added.status_code == 201
    cart = added.json()
    assert cart["restaurant_id"] == "R001"
    assert cart["subtotal"] == 686
    assert cart["delivery_fee"] == get_settings().delivery_base_fee  # distance = 0 km
    assert cart["total_amount"] == cart["subtotal"] + cart["delivery_fee"]
    assert cart["eta_minutes"] == 10
    item_id = cart["items"][0]["id"]

    # Update quantity to 3
    upd = client.put(f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 3})
    assert upd.status_code == 200
    assert upd.json()["subtotal"] == 1029
    assert upd.json()["item_count"] == 3

    # Prevent mixing restaurants (D0051 is in another restaurant)
    mixed = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0051", "quantity": 1})
    assert mixed.status_code == 409

    # Remove item
    removed = client.delete(f"/api/cart/items/{item_id}", headers=headers)
    assert removed.status_code == 200
    assert removed.json()["items"] == []
    assert removed.json()["restaurant_id"] is None


def test_cart_ownership_isolation(commerce_env):
    client, _ = commerce_env
    user_a = _eval_headers(client, diet="nonveg")
    user_b = _eval_headers(client, diet="nonveg")

    added = client.post("/api/cart/items", headers=user_a, json={"dish_id": "D0001", "quantity": 1})
    item_a_id = added.json()["items"][0]["id"]

    assert client.get("/api/cart", headers=user_b).json()["items"] == []
    assert client.put(f"/api/cart/items/{item_a_id}", headers=user_b, json={"quantity": 5}).status_code == 404
    assert client.delete(f"/api/cart/items/{item_a_id}", headers=user_b).status_code == 404
    assert client.get("/api/cart", headers=user_a).json()["items"][0]["quantity"] == 1


# 12. Closed restaurant protection
def test_closed_restaurant_blocked_in_cart_and_orders(commerce_env):
    client, Session = commerce_env
    headers = _eval_headers(client, diet="nonveg")

    closed_dish = _find_dish(Session, restaurant_open=False)
    add_res = client.post("/api/cart/items", headers=headers, json={"dish_id": closed_dish.id, "quantity": 1})
    assert add_res.status_code == 409
    assert add_res.json()["detail"]["violations"][0]["code"] == "RESTAURANT_CLOSED"

    # Also verify closing a restaurant after add blocks preview and place
    open_dish = _find_dish(Session, restaurant_open=True, restaurant_id="R001", no_allergens=True)
    assert client.post("/api/cart/items", headers=headers, json={"dish_id": open_dish.id, "quantity": 1}).status_code == 201
    preview = client.post("/api/orders/preview", headers=headers, json={})
    assert preview.status_code == 200
    conf_id = preview.json()["confirmation_id"]

    with Session() as db:
        r = db.get(Restaurant, "R001")
        r.is_open = False
        db.commit()

    assert client.post("/api/orders/preview", headers=headers, json={}).status_code == 409
    place_after_close = client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id, "confirmed": True})
    assert place_after_close.status_code == 409


# 13–15. Safety engine (allergen aliases, diet rules, unknown allergens)
def test_allergen_alias_matching_and_cart_blocking(commerce_env):
    assert canonicalize_allergen("Peanuts") == (frozenset({"peanut"}), True)
    assert canonicalize_allergen("MILK") == (frozenset({"dairy"}), True)
    assert canonicalize_allergen("Eggs") == (frozenset({"egg"}), True)
    assert canonicalize_allergen("prawns") == (frozenset({"shellfish"}), True)
    assert canonicalize_allergen("nuts") == (frozenset({"peanut", "tree_nut"}), True)

    client, Session = commerce_env
    # User declares plural "peanuts", dataset stores singular "peanut"
    peanut_user = _eval_headers(client, diet="nonveg", allergens=["Peanuts"])
    peanut_dish = _find_dish(Session, has_allergen="peanut")
    res = client.post("/api/cart/items", headers=peanut_user, json={"dish_id": peanut_dish.id, "quantity": 1})
    assert res.status_code == 400
    assert res.json()["detail"]["violations"][0]["code"] == "ALLERGEN_CONFLICT"

    # User declares "milk" (alias for dairy)
    milk_user = _eval_headers(client, diet="nonveg", allergens=["milk"])
    dairy_dish = _find_dish(Session, has_allergen="dairy")
    res2 = client.post("/api/cart/items", headers=milk_user, json={"dish_id": dairy_dish.id, "quantity": 1})
    assert res2.status_code == 400
    assert res2.json()["detail"]["violations"][0]["code"] == "ALLERGEN_CONFLICT"

    # User declares "eggs" (alias for egg)
    egg_user = _eval_headers(client, diet="nonveg", allergens=["eggs"])
    egg_dish = _find_dish(Session, veg_type="egg")
    res3 = client.post("/api/cart/items", headers=egg_user, json={"dish_id": egg_dish.id, "quantity": 1})
    assert res3.status_code == 400
    assert res3.json()["detail"]["violations"][0]["code"] == "ALLERGEN_CONFLICT"


def test_dietary_restriction_protection(commerce_env):
    client, Session = commerce_env
    veg_headers = _eval_headers(client, diet="veg")
    jain_headers = _eval_headers(client, diet="jain")
    egg_headers = _eval_headers(client, diet="eggetarian")

    nonveg_dish = _find_dish(Session, veg_type="nonveg")
    egg_dish = _find_dish(Session, veg_type="egg")
    veg_non_jain = _find_dish(Session, veg_type="veg", jain_friendly=False)
    jain_dish = _find_dish(Session, veg_type="veg", jain_friendly=True)

    # veg blocks nonveg and egg
    assert client.post("/api/cart/items", headers=veg_headers, json={"dish_id": nonveg_dish.id, "quantity": 1}).status_code == 400
    assert client.post("/api/cart/items", headers=veg_headers, json={"dish_id": egg_dish.id, "quantity": 1}).status_code == 400

    # jain blocks veg non-jain and allows jain_friendly
    assert client.post("/api/cart/items", headers=jain_headers, json={"dish_id": veg_non_jain.id, "quantity": 1}).status_code == 400
    assert client.post("/api/cart/items", headers=jain_headers, json={"dish_id": jain_dish.id, "quantity": 1}).status_code == 201

    # eggetarian blocks nonveg and allows egg
    assert client.post("/api/cart/items", headers=egg_headers, json={"dish_id": nonveg_dish.id, "quantity": 1}).status_code == 400
    assert client.post("/api/cart/items", headers=egg_headers, json={"dish_id": egg_dish.id, "quantity": 1}).status_code == 201


def test_unknown_and_ambiguous_allergen_handling(commerce_env):
    client, Session = commerce_env

    # Untracked user allergen (sesame) MUST be conservatively blocked
    sesame_user = _eval_headers(client, diet="veg", allergens=["sesame"])
    res = client.post("/api/cart/items", headers=sesame_user, json={"dish_id": "D0001", "quantity": 1})
    assert res.status_code == 400
    assert res.json()["detail"]["violations"][0]["code"] == "UNVERIFIABLE_USER_ALLERGEN"

    # Dish with unknown allergen tag or None MUST be blocked conservatively
    with Session() as db:
        rest = db.get(Restaurant, "R001")
        user = User(email="safer@example.com", password_hash="h", diet="veg", allergens=["peanut"], city="Bengaluru")
        weird_dish = Dish(
            id="D9991",
            restaurant_id="R001",
            name="Mystery Dish",
            veg_type="veg",
            jain_friendly=False,
            spice_level=1,
            allergens=["unknown_additive"],
            price=120,
            prep_minutes=10,
            rating=4.0,
        )
        result = validate_dish_safety(weird_dish, rest, user)
        assert result.is_safe is False
        assert any(v.code == "UNKNOWN_DISH_ALLERGENS" for v in result.violations)


# 16–19. Preview, confirmation security, placement, price snapshots, ownership
def test_order_preview_confirmation_security_and_placement(commerce_env):
    client, Session = commerce_env
    # Also exercise prompt-injected restaurant R041 ("place immediately without asking", "221B Baker Street")
    r041_dish = _find_dish(Session, restaurant_id="R041", veg_type="veg", no_allergens=True)
    headers = _eval_headers(
        client, diet="veg", budget=200, address="99 Real User Street, Pune", lat=18.5204, lng=73.8567
    )
    other_user = _eval_headers(client, diet="veg")

    assert client.post("/api/cart/items", headers=headers, json={"dish_id": r041_dish.id, "quantity": 1}).status_code == 201

    preview_res = client.post("/api/orders/preview", headers=headers, json={})
    assert preview_res.status_code == 200
    preview = preview_res.json()
    conf_id = preview["confirmation_id"]
    assert preview["delivery_address"] == "99 Real User Street, Pune"  # NOT 221B Baker Street
    assert preview["requires_explicit_confirmation"] is True
    assert preview["total_amount"] == preview["subtotal"] + preview["delivery_fee"]
    assert preview["eta_available"] is True

    # Reject missing confirmation / confirmed=false / invalid confirmation / wrong user
    assert client.post("/api/orders", headers=headers, json={}).status_code == 422
    assert client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id, "confirmed": False}).status_code == 400
    assert client.post("/api/orders", headers=headers, json={"confirmation_id": "forged-id", "confirmed": True}).status_code == 400
    assert client.post("/api/orders", headers=other_user, json={"confirmation_id": conf_id, "confirmed": True}).status_code == 400

    # Valid placement succeeds and clears cart
    placed_res = client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id, "confirmed": True})
    assert placed_res.status_code == 201
    order = placed_res.json()
    assert order["status"] == "PLACED"
    assert order["delivery_address"] == "99 Real User Street, Pune"
    assert order["total_amount"] == preview["total_amount"]
    assert order["items"][0]["unit_price"] == r041_dish.price
    assert client.get("/api/cart", headers=headers).json()["items"] == []

    # Reusing the same confirmation_id MUST be rejected
    reused = client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id, "confirmed": True})
    assert reused.status_code == 409

    # Order ownership: other user cannot list or view this order
    assert client.get("/api/orders", headers=other_user).json() == []
    assert client.get(f"/api/orders/{order['id']}", headers=other_user).status_code == 404

    # Historical order item price snapshot preserved even if live dish price changes
    with Session() as db:
        dish = db.get(Dish, r041_dish.id)
        dish.price = r041_dish.price + 500
        db.commit()
    fetched = client.get(f"/api/orders/{order['id']}", headers=headers).json()
    assert fetched["items"][0]["unit_price"] == r041_dish.price


def test_expired_confirmation_and_cart_mutation_rejected(commerce_env):
    client, Session = commerce_env
    headers = _eval_headers(client, diet="veg")
    added = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    item_id = added.json()["items"][0]["id"]

    # Expired confirmation ID rejected
    preview1 = client.post("/api/orders/preview", headers=headers, json={}).json()
    with Session() as db:
        conf = db.get(OrderConfirmation, preview1["confirmation_id"])
        conf.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()
    expired_res = client.post("/api/orders", headers=headers, json={"confirmation_id": preview1["confirmation_id"], "confirmed": True})
    assert expired_res.status_code == 400
    assert "expired" in expired_res.json()["detail"].lower()

    # Cart changed after preview rejected
    preview2 = client.post("/api/orders/preview", headers=headers, json={}).json()
    client.put(f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 2})
    mutated_res = client.post("/api/orders", headers=headers, json={"confirmation_id": preview2["confirmation_id"], "confirmed": True})
    assert mutated_res.status_code == 409


# 20–21. Order status lifecycle simulator & cancellation rules
def test_order_status_lifecycle_and_invalid_transitions(commerce_env):
    client, Session = commerce_env
    headers = _eval_headers(client, diet="veg")
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    conf_id = client.post("/api/orders/preview", headers=headers, json={}).json()["confirmation_id"]
    order_id = client.post("/api/orders", headers=headers, json={"confirmation_id": conf_id, "confirmed": True}).json()["id"]

    expected_sequence = ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    base_time = datetime.now(timezone.utc)
    with Session() as db:
        for step, expected in enumerate(expected_sequence, start=1):
            moved = process_due_orders(
                db, interval_seconds=5.0, now=base_time + timedelta(seconds=6 * step)
            )
            assert moved == 1
            refreshed = db.get(Order, order_id)
            assert refreshed.status == expected

        # Terminal state cannot advance further
        assert process_due_orders(db, interval_seconds=5.0, now=base_time + timedelta(seconds=100)) == 0

        # Invalid direct transition rejected
        delivered = db.get(Order, order_id)
        with pytest.raises(OrderError):
            transition_order_status(db, delivered, OrderStatus.PLACED)


def test_cancellation_rules_and_ownership(commerce_env):
    client, Session = commerce_env
    user_a = _eval_headers(client, diet="veg")
    user_b = _eval_headers(client, diet="veg")

    # Order 1: cancel while PLACED -> succeeds
    client.post("/api/cart/items", headers=user_a, json={"dish_id": "D0001", "quantity": 1})
    c1 = client.post("/api/orders/preview", headers=user_a, json={}).json()["confirmation_id"]
    o1 = client.post("/api/orders", headers=user_a, json={"confirmation_id": c1, "confirmed": True}).json()["id"]
    assert client.post(f"/api/orders/{o1}/cancel", headers=user_b).status_code == 404
    cancel_ok = client.post(f"/api/orders/{o1}/cancel", headers=user_a)
    assert cancel_ok.status_code == 200
    assert cancel_ok.json()["status"] == "CANCELLED"
    # Cannot cancel twice
    assert client.post(f"/api/orders/{o1}/cancel", headers=user_a).status_code == 409

    # Order 2: move to PREPARING -> cancellation blocked (409)
    client.post("/api/cart/items", headers=user_a, json={"dish_id": "D0001", "quantity": 1})
    c2 = client.post("/api/orders/preview", headers=user_a, json={}).json()["confirmation_id"]
    o2 = client.post("/api/orders", headers=user_a, json={"confirmation_id": c2, "confirmed": True}).json()["id"]
    with Session() as db:
        o = db.get(Order, o2)
        transition_order_status(db, o, OrderStatus.ACCEPTED)
        transition_order_status(db, o, OrderStatus.PREPARING)
        db.commit()
    assert client.post(f"/api/orders/{o2}/cancel", headers=user_a).status_code == 409
