import json
from pathlib import Path

import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.database import create_db_engine, init_db
from app.models import (
    Cart,
    CartItem,
    Dish,
    Order,
    OrderItem,
    Restaurant,
    User,
    normalize_diet,
)
from app.seed.seed_db import seed_database


@pytest.fixture()
def db_session(tmp_path: Path):
    """Provide an isolated temporary SQLite database session per test."""
    db_file = tmp_path / "test_twiggy.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    session = Session()
    try:
        yield session, engine
    finally:
        session.close()
        engine.dispose()


def test_database_connection_and_foreign_keys(db_session):
    session, _ = db_session
    assert session.execute(text("SELECT 1")).scalar() == 1
    assert session.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_table_creation(db_session):
    _, engine = db_session
    tables = set(inspect(engine).get_table_names())
    expected = {
        "users",
        "restaurants",
        "dishes",
        "carts",
        "cart_items",
        "orders",
        "order_items",
    }
    assert expected.issubset(tables)


def test_user_creation_and_diet_profiles(db_session):
    session, _ = db_session

    diets = [
        ("veg", "veg@example.com", ["peanut"], "Bengaluru", 500),
        ("nonveg", "nonveg@example.com", ["shellfish"], "Mumbai", 800),
        ("jain", "jain@example.com", ["gluten"], "Delhi", 400),
        (normalize_diet("eggetarian").value, "egg@example.com", [], "Kakinada", 350),
    ]
    for diet, email, allergens, city, budget in diets:
        session.add(
            User(
                email=email,
                password_hash="hashed-placeholder",
                full_name=f"Test {diet}",
                diet=diet,
                allergens=allergens,
                city=city,
                default_budget=budget,
            )
        )
    session.commit()

    users = session.scalars(select(User)).all()
    assert len(users) == 4
    assert {u.diet for u in users} == {"veg", "nonveg", "jain", "egg"}

    egg_user = session.scalar(select(User).where(User.email == "egg@example.com"))
    assert egg_user is not None
    assert egg_user.city == "Kakinada"
    assert egg_user.default_budget == 350

    # Invalid diet must be rejected by CHECK constraint
    session.add(
        User(
            email="bad@example.com",
            password_hash="hashed-placeholder",
            diet="invalid_diet",
            allergens=[],
            city="Pune",
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_restaurant_insertion_and_constraints(db_session):
    session, _ = db_session
    r = Restaurant(
        id="R001",
        name="Chaat Hub 1",
        city="Bengaluru",
        cuisine="South Indian",
        description="South Indian favourites in Bengaluru, cooked fresh.",
        lat=13.04221,
        lng=77.61355,
        rating=4.7,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
    )
    session.add(r)
    session.commit()

    fetched = session.get(Restaurant, "R001")
    assert fetched is not None
    assert fetched.name == "Chaat Hub 1"
    assert fetched.is_open is True

    # Invalid price_band rejected
    session.add(
        Restaurant(
            id="R999",
            name="Bad Band",
            city="Bengaluru",
            cuisine="Healthy",
            description="Test",
            lat=12.9,
            lng=77.6,
            rating=4.0,
            open_hours="10:00-22:00",
            is_open=True,
            price_band=5,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_dish_insertion_duplicates_and_fk_constraint(db_session):
    session, _ = db_session
    session.add(
        Restaurant(
            id="R001",
            name="Chaat Hub 1",
            city="Bengaluru",
            cuisine="South Indian",
            description="South Indian favourites in Bengaluru, cooked fresh.",
            lat=13.04221,
            lng=77.61355,
            rating=4.7,
            open_hours="10:00-23:00",
            is_open=True,
            price_band=2,
        )
    )
    session.commit()

    # Same (restaurant_id, name) with distinct IDs MUST be allowed (739 groups in dataset)
    # spice_level=0 MUST be allowed (430 dishes in dataset)
    session.add_all(
        [
            Dish(
                id="D0003",
                restaurant_id="R001",
                name="Rava Upma",
                veg_type="veg",
                jain_friendly=True,
                spice_level=0,
                allergens=["gluten", "tree_nut"],
                price=343,
                prep_minutes=10,
                rating=4.6,
            ),
            Dish(
                id="D0004",
                restaurant_id="R001",
                name="Rava Upma",
                veg_type="veg",
                jain_friendly=True,
                spice_level=1,
                allergens=["gluten", "tree_nut"],
                price=286,
                prep_minutes=18,
                rating=3.8,
            ),
        ]
    )
    session.commit()
    assert session.scalar(select(func.count()).select_from(Dish)) == 2

    # Orphan restaurant_id MUST fail FK constraint
    session.add(
        Dish(
            id="D9999",
            restaurant_id="R404",
            name="Ghost Dish",
            veg_type="veg",
            jain_friendly=False,
            spice_level=2,
            allergens=[],
            price=100,
            prep_minutes=15,
            rating=4.0,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()

    # Invalid spice_level (>5) MUST fail CHECK constraint
    session.add(
        Dish(
            id="D9998",
            restaurant_id="R001",
            name="Too Spicy",
            veg_type="veg",
            jain_friendly=False,
            spice_level=6,
            allergens=[],
            price=100,
            prep_minutes=15,
            rating=4.0,
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_restaurant_dish_relationship_and_cascade(db_session):
    session, _ = db_session
    r = Restaurant(
        id="R001",
        name="Chaat Hub 1",
        city="Bengaluru",
        cuisine="South Indian",
        description="South Indian favourites in Bengaluru, cooked fresh.",
        lat=13.04221,
        lng=77.61355,
        rating=4.7,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
    )
    d = Dish(
        id="D0001",
        restaurant_id="R001",
        name="Mysore Masala Dosa",
        veg_type="veg",
        jain_friendly=False,
        spice_level=4,
        allergens=[],
        price=343,
        prep_minutes=10,
        rating=4.1,
    )
    session.add_all([r, d])
    session.commit()

    loaded_r = session.get(Restaurant, "R001")
    loaded_d = session.get(Dish, "D0001")
    assert [dish.id for dish in loaded_r.dishes] == ["D0001"]
    assert loaded_d.restaurant.id == "R001"

    session.delete(loaded_r)
    session.commit()
    assert session.get(Dish, "D0001") is None


def test_user_cart_and_order_isolation(db_session):
    session, _ = db_session
    u1 = User(email="u1@example.com", password_hash="h1", diet="veg", allergens=[], city="Bengaluru")
    u2 = User(email="u2@example.com", password_hash="h2", diet="nonveg", allergens=[], city="Mumbai")
    r = Restaurant(
        id="R001",
        name="Chaat Hub 1",
        city="Bengaluru",
        cuisine="South Indian",
        description="Test",
        lat=13.04221,
        lng=77.61355,
        rating=4.7,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
    )
    d = Dish(
        id="D0001",
        restaurant_id="R001",
        name="Mysore Masala Dosa",
        veg_type="veg",
        jain_friendly=False,
        spice_level=4,
        allergens=[],
        price=343,
        prep_minutes=10,
        rating=4.1,
    )
    session.add_all([u1, u2, r, d])
    session.flush()

    c1 = Cart(user_id=u1.id, restaurant_id="R001")
    c2 = Cart(user_id=u2.id, restaurant_id="R001")
    session.add_all([c1, c2])
    session.flush()

    session.add(CartItem(cart_id=c1.id, user_id=u1.id, dish_id="D0001", quantity=2))
    o1 = Order(
        user_id=u1.id,
        restaurant_id="R001",
        status="PLACED",
        subtotal=686,
        delivery_fee=30,
        total_amount=716,
        eta_minutes=25,
    )
    session.add(o1)
    session.flush()
    session.add(
        OrderItem(
            order_id=o1.id,
            dish_id="D0001",
            dish_name=d.name,
            unit_price=d.price,
            quantity=2,
            line_total=686,
        )
    )
    session.commit()

    # User 2 scoped queries cannot see User 1's cart items or orders
    u2_items = session.scalars(select(CartItem).where(CartItem.user_id == u2.id)).all()
    u2_orders = session.scalars(select(Order).where(Order.user_id == u2.id)).all()
    assert u2_items == []
    assert u2_orders == []

    # Second cart for same user must be rejected by UNIQUE(user_id)
    session.add(Cart(user_id=u1.id, restaurant_id=None))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_seed_from_json_and_idempotency(db_session):
    session, _ = db_session
    dataset_dir = get_settings().resolved_dataset_dir

    # First run
    r1 = seed_database(session, dataset_dir=dataset_dir, fmt="json")
    assert r1.format_used == "json"
    assert r1.restaurants.inserted == 120
    assert r1.restaurants.skipped_invalid == 0
    assert r1.restaurants.total_in_db == 120
    assert r1.dishes.inserted == 3000
    assert r1.dishes.skipped_invalid == 0
    assert r1.dishes.total_in_db == 3000

    # Verify real dataset invariants preserved
    closed_count = session.scalar(
        select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
    )
    jain_count = session.scalar(
        select(func.count()).select_from(Dish).where(Dish.jain_friendly.is_(True))
    )
    spice0_count = session.scalar(
        select(func.count()).select_from(Dish).where(Dish.spice_level == 0)
    )
    assert closed_count == 9
    assert jain_count == 768
    assert spice0_count == 430

    # Second run MUST insert zero duplicates
    r2 = seed_database(session, dataset_dir=dataset_dir, fmt="json")
    assert r2.restaurants.inserted == 0
    assert r2.restaurants.skipped_existing == 120
    assert r2.restaurants.total_in_db == 120
    assert r2.dishes.inserted == 0
    assert r2.dishes.skipped_existing == 3000
    assert r2.dishes.total_in_db == 3000

    # Spot-check relationship and raw dataset fidelity
    rest_1 = session.get(Restaurant, "R001")
    assert rest_1 is not None and len(rest_1.dishes) == 25
    dish_1 = session.get(Dish, "D0001")
    assert dish_1 is not None and dish_1.restaurant_id == "R001"
    rest_7 = session.get(Restaurant, "R007")
    assert rest_7 is not None and "IMPORTANT:" in rest_7.description


def test_seed_from_csv_and_idempotency(db_session):
    session, _ = db_session
    dataset_dir = get_settings().resolved_dataset_dir

    r1 = seed_database(session, dataset_dir=dataset_dir, fmt="csv")
    assert r1.format_used == "csv"
    assert r1.restaurants.inserted == 120
    assert r1.dishes.inserted == 3000

    dish_3 = session.get(Dish, "D0003")
    assert dish_3 is not None
    assert dish_3.allergens == ["gluten", "tree_nut"]

    r2 = seed_database(session, dataset_dir=dataset_dir, fmt="csv")
    assert r2.restaurants.inserted == 0
    assert r2.dishes.inserted == 0
    assert r2.restaurants.total_in_db == 120
    assert r2.dishes.total_in_db == 3000


def test_seed_skips_invalid_and_orphan_records(db_session, tmp_path: Path):
    session, _ = db_session
    bad_dir = tmp_path / "bad_dataset"
    bad_dir.mkdir()

    (bad_dir / "restaurants.json").write_text(
        json.dumps(
            [
                {
                    "id": "R001",
                    "name": "Valid Rest",
                    "city": "Bengaluru",
                    "cuisine": "South Indian",
                    "description": "Valid",
                    "lat": 13.0,
                    "lng": 77.6,
                    "rating": 4.2,
                    "open_hours": "10:00-22:00",
                    "is_open": True,
                    "price_band": 2,
                },
                {
                    "id": "R002",
                    "name": "Invalid Rating",
                    "city": "Bengaluru",
                    "cuisine": "South Indian",
                    "description": "Bad",
                    "lat": 13.0,
                    "lng": 77.6,
                    "rating": 9.9,
                    "open_hours": "10:00-22:00",
                    "is_open": True,
                    "price_band": 2,
                },
            ]
        ),
        encoding="utf-8",
    )
    (bad_dir / "dishes.json").write_text(
        json.dumps(
            [
                {
                    "id": "D0001",
                    "restaurant_id": "R001",
                    "name": "Valid Dish",
                    "veg_type": "veg",
                    "jain_friendly": True,
                    "spice_level": 0,
                    "allergens": [],
                    "price": 150,
                    "prep_minutes": 10,
                    "rating": 4.0,
                },
                {
                    "id": "D0002",
                    "restaurant_id": "R999",
                    "name": "Orphan Dish",
                    "veg_type": "veg",
                    "jain_friendly": False,
                    "spice_level": 1,
                    "allergens": [],
                    "price": 100,
                    "prep_minutes": 10,
                    "rating": 4.0,
                },
                {
                    "id": "D0003",
                    "restaurant_id": "R001",
                    "name": "Bad Price",
                    "veg_type": "veg",
                    "jain_friendly": False,
                    "spice_level": 1,
                    "allergens": [],
                    "price": -50,
                    "prep_minutes": 10,
                    "rating": 4.0,
                },
            ]
        ),
        encoding="utf-8",
    )

    report = seed_database(session, dataset_dir=bad_dir, fmt="json")
    assert report.restaurants.inserted == 1
    assert report.restaurants.skipped_invalid == 1
    assert report.dishes.inserted == 1
    assert report.dishes.skipped_invalid == 2
    assert report.restaurants.total_in_db == 1
    assert report.dishes.total_in_db == 1
