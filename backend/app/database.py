from collections.abc import Generator
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Base declarative class for all SQLAlchemy models."""


def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    """Enable foreign key enforcement and sensible SQLite settings on each connection."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy engine."""
    url = database_url or get_settings().resolved_database_url
    connect_args: dict[str, Any] = {}

    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        if url.startswith("sqlite:///") and url != "sqlite:///:memory:":
            db_path = Path(url[len("sqlite:///"):])
            db_path.parent.mkdir(parents=True, exist_ok=True)

    db_engine = create_engine(
        url,
        connect_args=connect_args,
        future=True,
        pool_pre_ping=True,
    )

    if url.startswith("sqlite"):
        event.listen(db_engine, "connect", _configure_sqlite_pragmas)

    return db_engine


engine: Engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _ensure_user_role_column(target_engine: Engine) -> None:
    """Safely add users.role and users.is_active columns to existing SQLite databases without losing data."""
    inspector = inspect(target_engine)
    if "users" not in inspector.get_table_names():
        return
    cols = {c["name"] for c in inspector.get_columns("users")}
    with target_engine.begin() as conn:
        if "role" not in cols:
            conn.execute(
                text("ALTER TABLE users ADD COLUMN role VARCHAR(32) NOT NULL DEFAULT 'customer'")
            )
        if "is_active" not in cols:
            conn.execute(
                text("ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 1")
            )


def _ensure_user_role_column_width(target_engine: Engine) -> None:
    """Safely widen SQLite users.role from VARCHAR(16) to VARCHAR(32) preserving all data.

    'restaurant_manager' is 18 characters; SQLite accepts it dynamically, but the
    declared schema width must be >= 32 for portability and accuracy.
    """
    if not str(target_engine.url).startswith("sqlite"):
        return
    with target_engine.connect() as conn:
        cols = conn.execute(text("PRAGMA table_info(users)")).fetchall()
    role_col = next((c for c in cols if c[1] == "role"), None)
    if role_col is None:
        return
    declared_type = str(role_col[2] or "").upper()
    if "VARCHAR(32)" in declared_type or "VARCHAR(64)" in declared_type:
        return
    if "16" not in declared_type:
        return

    raw = target_engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute("PRAGMA foreign_keys=OFF")
        cur.execute("BEGIN")
        cur.execute(
            """
            CREATE TABLE users_new (
                id VARCHAR(36) NOT NULL,
                email VARCHAR(255),
                password_hash VARCHAR(255) NOT NULL,
                full_name VARCHAR(120) NOT NULL,
                diet VARCHAR(16) NOT NULL,
                allergens JSON NOT NULL,
                city VARCHAR(100) NOT NULL,
                default_budget INTEGER,
                address TEXT,
                lat FLOAT,
                lng FLOAT,
                role VARCHAR(32) NOT NULL DEFAULT 'customer',
                is_active BOOLEAN NOT NULL DEFAULT 1,
                is_eval_user BOOLEAN NOT NULL,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL,
                PRIMARY KEY (id),
                CONSTRAINT ck_users_diet CHECK (diet IN ('veg', 'nonveg', 'jain', 'egg')),
                CONSTRAINT ck_users_role CHECK (role IN ('customer', 'restaurant_owner', 'restaurant_manager', 'admin', 'owner')),
                CONSTRAINT ck_users_default_budget_positive CHECK (default_budget IS NULL OR default_budget > 0),
                UNIQUE (email)
            )
            """
        )
        cur.execute(
            """
            INSERT INTO users_new (
                id, email, password_hash, full_name, diet, allergens, city,
                default_budget, address, lat, lng, role, is_active, is_eval_user,
                created_at, updated_at
            )
            SELECT
                id, email, password_hash, full_name, diet, allergens, city,
                default_budget, address, lat, lng, role, is_active, is_eval_user,
                created_at, updated_at
            FROM users
            """
        )
        cur.execute("DROP TABLE users")
        cur.execute("ALTER TABLE users_new RENAME TO users")
        cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON users (email)")
        cur.execute("CREATE INDEX IF NOT EXISTS ix_users_diet ON users (diet)")
        cur.execute("CREATE INDEX IF NOT EXISTS ix_users_city ON users (city)")
        cur.execute("CREATE INDEX IF NOT EXISTS ix_users_role ON users (role)")
        cur.execute("COMMIT")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()


def _ensure_restaurant_owner_column(target_engine: Engine) -> None:
    """Safely add restaurants.owner_user_id and approval_status columns to existing SQLite databases."""
    inspector = inspect(target_engine)
    if "restaurants" not in inspector.get_table_names():
        return
    cols = {c["name"] for c in inspector.get_columns("restaurants")}
    with target_engine.begin() as conn:
        if "owner_user_id" not in cols:
            conn.execute(
                text(
                    "ALTER TABLE restaurants ADD COLUMN owner_user_id VARCHAR(36) "
                    "REFERENCES users(id) ON DELETE SET NULL"
                )
            )
            conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_restaurants_owner_user_id "
                    "ON restaurants (owner_user_id)"
                )
            )
        if "approval_status" not in cols:
            conn.execute(
                text(
                    "ALTER TABLE restaurants ADD COLUMN approval_status VARCHAR(16) "
                    "NOT NULL DEFAULT 'approved'"
                )
            )


def _ensure_dish_manager_columns(target_engine: Engine) -> None:
    """Safely add category, is_available, and image_url columns to existing dishes tables."""
    inspector = inspect(target_engine)
    if "dishes" not in inspector.get_table_names():
        return
    cols = {c["name"] for c in inspector.get_columns("dishes")}
    with target_engine.begin() as conn:
        if "category" not in cols:
            conn.execute(text("ALTER TABLE dishes ADD COLUMN category VARCHAR(80) NOT NULL DEFAULT ''"))
        if "description" not in cols:
            conn.execute(text("ALTER TABLE dishes ADD COLUMN description TEXT"))
        if "is_available" not in cols:
            conn.execute(text("ALTER TABLE dishes ADD COLUMN is_available BOOLEAN NOT NULL DEFAULT 1"))
        if "image_url" not in cols:
            conn.execute(text("ALTER TABLE dishes ADD COLUMN image_url VARCHAR(500)"))


def _ensure_orders_rejected_status(target_engine: Engine) -> None:
    """Safely rebuild SQLite orders table if its CHECK constraint lacks 'REJECTED' or 'READY_FOR_PICKUP'."""
    if not str(target_engine.url).startswith("sqlite"):
        return
    with target_engine.connect() as conn:
        row = conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name='orders'")
        ).fetchone()
        if not row or not row[0] or ("REJECTED" in row[0] and "READY_FOR_PICKUP" in row[0]):
            return

    # Safe transactional rebuild with foreign_keys temporarily disabled so order_items stay intact.
    raw = target_engine.raw_connection()
    try:
        cur = raw.cursor()
        cur.execute("PRAGMA foreign_keys=OFF")
        cur.execute("BEGIN")
        cur.execute(
            """
            CREATE TABLE orders_new (
                id VARCHAR(36) NOT NULL,
                user_id VARCHAR(36) NOT NULL,
                restaurant_id VARCHAR(16) NOT NULL,
                confirmation_id VARCHAR(128),
                status VARCHAR(32) NOT NULL,
                delivery_address TEXT,
                subtotal INTEGER NOT NULL,
                delivery_fee INTEGER NOT NULL,
                total_amount INTEGER NOT NULL,
                eta_minutes INTEGER,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL,
                PRIMARY KEY (id),
                CONSTRAINT ck_orders_status CHECK (status IN ('PLACED', 'ACCEPTED', 'REJECTED', 'PREPARING', 'READY_FOR_PICKUP', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')),
                CONSTRAINT ck_orders_subtotal_nonneg CHECK (subtotal >= 0),
                CONSTRAINT ck_orders_delivery_fee_nonneg CHECK (delivery_fee >= 0),
                CONSTRAINT ck_orders_total_nonneg CHECK (total_amount >= 0),
                CONSTRAINT ck_orders_eta_nonneg CHECK (eta_minutes IS NULL OR eta_minutes >= 0),
                FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY(restaurant_id) REFERENCES restaurants (id) ON DELETE RESTRICT,
                UNIQUE (confirmation_id)
            )
            """
        )
        cur.execute(
            """
            INSERT INTO orders_new (
                id, user_id, restaurant_id, confirmation_id, status, delivery_address,
                subtotal, delivery_fee, total_amount, eta_minutes, created_at, updated_at
            )
            SELECT
                id, user_id, restaurant_id, confirmation_id, status, delivery_address,
                subtotal, delivery_fee, total_amount, eta_minutes, created_at, updated_at
            FROM orders
            """
        )
        cur.execute("DROP TABLE orders")
        cur.execute("ALTER TABLE orders_new RENAME TO orders")
        cur.execute("CREATE INDEX IF NOT EXISTS ix_orders_user_id ON orders (user_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS ix_orders_restaurant_id ON orders (restaurant_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS ix_orders_status ON orders (status)")
        cur.execute(
            "CREATE INDEX IF NOT EXISTS ix_orders_user_status_created "
            "ON orders (user_id, status, created_at)"
        )
        cur.execute("COMMIT")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()


def _backfill_restaurant_assignments(target_engine: Engine) -> None:
    """Idempotently backfill restaurant_assignments from legacy restaurants.owner_user_id."""
    inspector = inspect(target_engine)
    tables = set(inspector.get_table_names())
    if not {"restaurant_assignments", "restaurants", "users"}.issubset(tables):
        return
    with target_engine.begin() as conn:
        rows = conn.execute(
            text(
                """
                SELECT r.id, r.owner_user_id, u.role
                FROM restaurants r
                JOIN users u ON u.id = r.owner_user_id
                WHERE r.owner_user_id IS NOT NULL
                  AND u.role IN ('restaurant_owner', 'restaurant_manager')
                """
            )
        ).fetchall()
        for rest_id, owner_id, role in rows:
            exists = conn.execute(
                text(
                    "SELECT 1 FROM restaurant_assignments "
                    "WHERE user_id = :uid AND restaurant_id = :rid"
                ),
                {"uid": owner_id, "rid": rest_id},
            ).fetchone()
            if exists is None:
                conn.execute(
                    text(
                        """
                        INSERT INTO restaurant_assignments
                            (user_id, restaurant_id, assignment_role, assigned_by_user_id, created_at)
                        VALUES
                            (:uid, :rid, :role, NULL, CURRENT_TIMESTAMP)
                        """
                    ),
                    {"uid": owner_id, "rid": rest_id, "role": role},
                )


def init_db(target_engine: Engine | None = None) -> None:
    """Create all registered database tables idempotently."""
    # Import models so all mappers are registered on Base.metadata before create_all.
    from app import models  # noqa: F401

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    _ensure_user_role_column(eng)
    _ensure_user_role_column_width(eng)
    _ensure_restaurant_owner_column(eng)
    _ensure_dish_manager_columns(eng)
    _ensure_orders_rejected_status(eng)
    _backfill_restaurant_assignments(eng)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
