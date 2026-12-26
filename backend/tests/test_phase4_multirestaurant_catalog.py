"""Phase 4 tests: multi-restaurant manager API scoping, restaurant switcher auth,
approval_status & dish availability filtering across REST + MCP + cart + orders,
kitchen transitions, and menu-to-catalog synchronization.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import main as main_module
from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.models import Dish, Restaurant, RestaurantAssignment, User
from app.security import hash_password
from app.seed.seed_db import seed_database
from app.services.catalog import get_restaurant_menu, search_restaurants


@pytest.fixture()
def p4_env(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "test_phase4.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with TestingSession() as db:
        seed_database(db, dataset_dir=get_settings().resolved_dataset_dir, fmt="json")
        # Ensure R001, R002, R010 are open for deterministic order/menu tests
        for rid in ("R001", "R002", "R010"):
            db.get(Restaurant, rid).is_open = True

        owner = User(
            email="p4-owner@example.com",
            password_hash=hash_password("P4OwnerPass1!"),
            full_name="P4 Owner",
            city="Hyderabad",
            diet="veg",
            allergens=[],
            role="owner",
        )
        cust = User(
            email="p4-cust@example.com",
            password_hash=hash_password("P4Customer1!"),
            full_name="P4 Customer",
            city="Bengaluru",
            address="MG Road, Bengaluru",
            diet="nonveg",
            allergens=[],
            role="customer",
        )
        single_mgr = User(
            email="p4-single@example.com",
            password_hash=hash_password("P4SingleMgr1!"),
            full_name="Single Manager",
            city="Hyderabad",
            diet="veg",
            allergens=[],
            role="restaurant_manager",
        )
        multi_mgr = User(
            email="p4-multi@example.com",
            password_hash=hash_password("P4MultiMgr1!"),
            full_name="Multi Owner",
            city="Bengaluru",
            diet="veg",
            allergens=[],
            role="restaurant_owner",
        )
        db.add_all([owner, cust, single_mgr, multi_mgr])
        db.flush()

        db.add_all(
            [
                RestaurantAssignment(
                    user_id=single_mgr.id,
                    restaurant_id="R002",
                    assignment_role="restaurant_manager",
                    assigned_by_user_id=owner.id,
                ),
                RestaurantAssignment(
                    user_id=multi_mgr.id,
                    restaurant_id="R001",
                    assignment_role="restaurant_owner",
                    assigned_by_user_id=owner.id,
                ),
                RestaurantAssignment(
                    user_id=multi_mgr.id,
                    restaurant_id="R010",
                    assignment_role="restaurant_owner",
                    assigned_by_user_id=owner.id,
                ),
            ]
        )
        db.get(Restaurant, "R002").owner_user_id = single_mgr.id
        db.get(Restaurant, "R001").owner_user_id = multi_mgr.id
        db.get(Restaurant, "R010").owner_user_id = multi_mgr.id
        db.commit()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(main_module.settings, "order_simulator_enabled", False)
    main_module.app.dependency_overrides[get_db] = override_get_db
    main_module.app.state.db_session_factory = TestingSession

    with TestClient(main_module.app) as client:
        yield client, TestingSession

    main_module.app.dependency_overrides.clear()
    if hasattr(main_module.app.state, "db_session_factory"):
        delattr(main_module.app.state, "db_session_factory")
    engine.dispose()


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _place_order(client: TestClient, cust_h: dict[str, str], dish_id: str, addr: str) -> str:
    add = client.post("/api/cart/items", headers=cust_h, json={"dish_id": dish_id, "quantity": 1})
    assert add.status_code in (200, 201), add.text
    prev = client.post("/api/orders/preview", headers=cust_h, json={"delivery_address": addr})
    assert prev.status_code == 200, prev.text
    cid = prev.json()["confirmation_id"]
    placed = client.post(
        "/api/orders",
        headers=cust_h,
        json={"confirmation_id": cid, "confirmed": True},
    )
    assert placed.status_code == 201, placed.text
    return placed.json()["id"]


def test_single_and_multi_restaurant_manager_scoping_and_isolation(p4_env):
    client, Session = p4_env
    single_h = _login(client, "p4-single@example.com", "P4SingleMgr1!")
    multi_h = _login(client, "p4-multi@example.com", "P4MultiMgr1!")
    cust_h = _login(client, "p4-cust@example.com", "P4Customer1!")

    # my-restaurants lists strictly assigned restaurants
    assert [r["id"] for r in client.get("/api/restaurant/my-restaurants", headers=single_h).json()] == ["R002"]
    assert [r["id"] for r in client.get("/api/restaurant/my-restaurants", headers=multi_h).json()] == ["R001", "R010"]

    # Unauthorized restaurant_id manipulation rejected with 403 across all endpoints
    for method, url in (
        ("GET", "/api/restaurant/me?restaurant_id=R001"),
        ("GET", "/api/restaurant/analytics?restaurant_id=R001"),
        ("GET", "/api/restaurant/orders?restaurant_id=R001"),
        ("GET", "/api/restaurant/menu?restaurant_id=R001"),
    ):
        assert client.request(method, url, headers=single_h).status_code == 403, url

    assert client.patch("/api/restaurant/me?restaurant_id=R001", headers=single_h, json={"is_open": False}).status_code == 403
    assert client.get("/api/restaurant/me?restaurant_id=R002", headers=multi_h).status_code == 403

    # Multi-restaurant manager switches smoothly between R001 and R010
    assert client.get("/api/restaurant/me?restaurant_id=R001", headers=multi_h).json()["id"] == "R001"
    assert client.get("/api/restaurant/me?restaurant_id=R010", headers=multi_h).json()["id"] == "R010"

    # Place orders on R001 and R010 (multi_mgr) and R002 (single_mgr)
    with Session() as db:
        d1 = db.scalars(select(Dish).where(Dish.restaurant_id == "R001")).first().id
        d2 = db.scalars(select(Dish).where(Dish.restaurant_id == "R002")).first().id
        d10 = db.scalars(select(Dish).where(Dish.restaurant_id == "R010")).first().id

    o1 = _place_order(client, cust_h, d1, "Bengaluru")
    o10 = _place_order(client, cust_h, d10, "Hyderabad")
    o2 = _place_order(client, cust_h, d2, "Mumbai")

    # Multi manager sees o1 under R001, o10 under R010, and can transition both
    assert [o["id"] for o in client.get("/api/restaurant/orders?restaurant_id=R001", headers=multi_h).json()] == [o1]
    assert [o["id"] for o in client.get("/api/restaurant/orders?restaurant_id=R010", headers=multi_h).json()] == [o10]

    # Cross-restaurant order access blocked (403)
    assert client.get(f"/api/restaurant/orders/{o2}", headers=multi_h).status_code == 403
    assert client.patch(f"/api/restaurant/orders/{o2}/status", headers=multi_h, json={"status": "ACCEPTED"}).status_code == 403
    assert client.get(f"/api/restaurant/orders/{o1}", headers=single_h).status_code == 403

    # Full kitchen transition lifecycle on R001
    for next_st in ("ACCEPTED", "PREPARING", "READY_FOR_PICKUP", "OUT_FOR_DELIVERY", "DELIVERED"):
        res = client.patch(f"/api/restaurant/orders/{o1}/status", headers=multi_h, json={"status": next_st})
        assert res.status_code == 200 and res.json()["status"] == next_st
    # Invalid transition from DELIVERED rejected (409)
    assert client.patch(f"/api/restaurant/orders/{o1}/status", headers=multi_h, json={"status": "PREPARING"}).status_code == 409

    # Rejection path on R010
    rej = client.patch(f"/api/restaurant/orders/{o10}/status", headers=multi_h, json={"status": "REJECTED"})
    assert rej.status_code == 200 and rej.json()["status"] == "REJECTED"


def test_approval_status_and_dish_availability_filtered_across_catalog_cart_and_orders(p4_env):
    client, Session = p4_env
    owner_h = _login(client, "p4-owner@example.com", "P4OwnerPass1!")
    multi_h = _login(client, "p4-multi@example.com", "P4MultiMgr1!")
    cust_h = _login(client, "p4-cust@example.com", "P4Customer1!")

    # Add a dish with description on R010 -> synced immediately to customer catalog
    created = client.post(
        "/api/restaurant/menu?restaurant_id=R010",
        headers=multi_h,
        json={
            "id": "D9801",
            "name": "Phase4 Special Idli",
            "category": "Tiffin",
            "description": "Steamed rice cakes served with chutney",
            "veg_type": "veg",
            "jain_friendly": True,
            "spice_level": 1,
            "allergens": [],
            "price": 120,
            "prep_minutes": 12,
            "rating": 4.5,
            "is_available": True,
        },
    )
    assert created.status_code == 201, created.text

    menu_ok = client.get("/api/restaurants/R010/menu").json()
    found = next(d for d in menu_ok["dishes"] if d["dish_id"] == "D9801")
    assert found["description"] == "Steamed rice cakes served with chutney"
    assert found["category"] == "Tiffin"

    # Put dish in customer cart BEFORE marking it unavailable
    assert client.post("/api/cart/items", headers=cust_h, json={"dish_id": "D9801", "quantity": 1}).status_code == 201

    # Mark dish unavailable -> hidden from customer menu/search AND blocks checkout preview (409)
    assert client.patch("/api/restaurant/menu/D9801", headers=multi_h, json={"is_available": False}).status_code == 200
    menu_after = client.get("/api/restaurants/R010/menu").json()
    assert all(d["dish_id"] != "D9801" for d in menu_after["dishes"])
    assert client.post("/api/orders/preview", headers=cust_h, json={"delivery_address": "Hyderabad"}).status_code == 409

    # Fresh add of unavailable dish rejected (409)
    client.delete("/api/cart/items/" + str(client.get("/api/cart", headers=cust_h).json()["items"][0]["id"]), headers=cust_h)
    assert client.post("/api/cart/items", headers=cust_h, json={"dish_id": "D9801", "quantity": 1}).status_code == 409

    # Re-enable dish -> visible and addable again
    assert client.patch("/api/restaurant/menu/D9801", headers=multi_h, json={"is_available": True}).status_code == 200
    assert any(d["dish_id"] == "D9801" for d in client.get("/api/restaurants/R010/menu").json()["dishes"])
    assert client.post("/api/cart/items", headers=cust_h, json={"dish_id": "D9801", "quantity": 1}).status_code == 201

    # Set R010 approval_status = 'pending' -> hidden from REST, MCP service layer, cart add, and preview!
    assert client.patch("/api/admin/restaurants/R010", headers=owner_h, json={"approval_status": "pending"}).status_code == 200
    assert client.get("/api/restaurants/R010/menu").status_code == 404
    all_rests = client.get("/api/restaurants?limit=200").json()["restaurants"]
    assert all(r["id"] != "R010" for r in all_rests)
    assert client.post("/api/orders/preview", headers=cust_h, json={"delivery_address": "Hyderabad"}).status_code == 409

    with Session() as db:
        assert get_restaurant_menu(db, "R010") is None
        assert all(r.id != "R010" for r in search_restaurants(db, limit=200).restaurants)

    # Rejecting R010 also keeps it hidden and blocks new cart additions
    assert client.patch("/api/admin/restaurants/R010", headers=owner_h, json={"approval_status": "rejected"}).status_code == 200
    item_id = client.get("/api/cart", headers=cust_h).json()["items"][0]["id"]
    client.delete(f"/api/cart/items/{item_id}", headers=cust_h)
    assert client.post("/api/cart/items", headers=cust_h, json={"dish_id": "D9801", "quantity": 1}).status_code == 409

    # Re-approving restores R010 everywhere
    assert client.patch("/api/admin/restaurants/R010", headers=owner_h, json={"approval_status": "approved"}).status_code == 200
    assert client.get("/api/restaurants/R010/menu").status_code == 200
