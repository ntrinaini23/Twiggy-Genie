# Twiggy Genie — Database Schema (`DATABASE_SCHEMA.md`)

> Database engine: **SQLite** via **SQLAlchemy 2.0** (`PRAGMA foreign_keys=ON` enforced on every connection).  
> Source dataset: `dataset/restaurants.json` (`restaurants.csv`) and `dataset/dishes.json` (`dishes.csv`).  
> No dataset fields were invented; see [DATASET_ANALYSIS.md](file:///c:/Users/deept/Desktop/Twiggy-Genie/DATASET_ANALYSIS.md) for the full source audit.

---

## 1. Dataset Mapping Clarification

The module brief asked to include dish price, cuisine, spice level, allergens, preparation time, and availability *wherever supported by the dataset*. In the supplied dataset:

- **On `restaurants` (NOT on `dishes`):** `cuisine`, `is_open` (availability), `open_hours`, `description`, `city`, `lat`, `lng`, `price_band`.
- **On `dishes`:** `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `prep_minutes`, `rating`.

Accordingly, `cuisine` and `is_open` remain on `restaurants` and are accessed from a dish via `dish.restaurant` without duplicating or inventing columns.

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o| carts : "owns (1 active)"
    users ||--o{ orders : "places"
    users ||--o{ order_confirmations : "requests preview"
    users ||--o{ cart_items : "owns (owner check)"
    restaurants ||--o{ dishes : "serves"
    restaurants ||--o{ carts : "selected in"
    restaurants ||--o{ orders : "fulfills"
    restaurants ||--o{ order_confirmations : "quoted for"
    carts ||--o{ cart_items : "contains"
    dishes ||--o{ cart_items : "added as"
    orders ||--o{ order_items : "snapshots"
    dishes ||--o{ order_items : "referenced by"
```

---

## 3. Tables, Columns, Indexes & Constraints

### 3.1 `users`
Model: [user.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/models/user.py)

| Column | Type | Nullable | Default / Key | Constraints & Indexes |
|---|---|---|---|---|
| `id` | `VARCHAR(36)` | No | UUID4 string | **PK** |
| `email` | `VARCHAR(255)` | Yes | `NULL` | **UNIQUE**, indexed (nullable for eval users) |
| `password_hash` | `VARCHAR(255)` | No | — | Hashed password (never plaintext) |
| `full_name` | `VARCHAR(120)` | No | `""` | — |
| `diet` | `VARCHAR(16)` | No | `"veg"` | Indexed, `CHECK (diet IN ('veg', 'nonveg', 'jain', 'egg'))` (`eggetarian` normalizes to `egg`) |
| `allergens` | `JSON` | No | `[]` | List of normalized lowercase allergen strings |
| `city` | `VARCHAR(100)` | No | — | Indexed, free text (accepts cities outside the 6 dataset cities, e.g., `"Kakinada"`) |
| `default_budget` | `INTEGER` | Yes | `NULL` | `CHECK (default_budget IS NULL OR default_budget > 0)` |
| `address` | `TEXT` | Yes | `NULL` | User delivery address |
| `lat` | `FLOAT` | Yes | `NULL` | Optional delivery latitude |
| `lng` | `FLOAT` | Yes | `NULL` | Optional delivery longitude |
| `is_eval_user` | `BOOLEAN` | No | `false` | Marks users created via `POST /api/eval/token` |
| `created_at` | `DATETIME` | No | UTC now | Timezone-aware UTC |
| `updated_at` | `DATETIME` | No | UTC now | Auto-updated on change |

### 3.2 `restaurants`
Model: [catalog.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/models/catalog.py) — mirrors `dataset/restaurants.json` verbatim.

| Column | Type | Nullable | Key | Constraints & Indexes |
|---|---|---|---|---|
| `id` | `VARCHAR(16)` | No | **PK** | Preserves dataset IDs (`R001`–`R120`) |
| `name` | `VARCHAR(200)` | No | — | Indexed |
| `city` | `VARCHAR(100)` | No | — | Indexed |
| `cuisine` | `VARCHAR(100)` | No | — | Indexed |
| `description` | `TEXT` | No | — | Raw text preserved (untrusted data; 8 rows contain prompt injections) |
| `lat` | `FLOAT` | No | — | — |
| `lng` | `FLOAT` | No | — | — |
| `rating` | `FLOAT` | No | — | Indexed, `CHECK (rating >= 0 AND rating <= 5)` |
| `open_hours` | `VARCHAR(32)` | No | — | Observed values: `10:00-23:00`, `18:00-02:00` |
| `is_open` | `BOOLEAN` | No | — | Indexed (`false` on 9 restaurants; must block orders) |
| `price_band` | `INTEGER` | No | — | Indexed, `CHECK (price_band >= 1 AND price_band <= 4)` (1–3 observed) |

**Composite index:** `ix_restaurants_city_cuisine_open (city, cuisine, is_open)`.

### 3.3 `dishes`
Model: [catalog.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/models/catalog.py) — mirrors `dataset/dishes.json` verbatim.

| Column | Type | Nullable | Key | Constraints & Indexes |
|---|---|---|---|---|
| `id` | `VARCHAR(16)` | No | **PK** | Preserves dataset IDs (`D0001`–`D3000`) |
| `restaurant_id` | `VARCHAR(16)` | No | **FK** → `restaurants.id` | Indexed, `ON DELETE CASCADE` |
| `name` | `VARCHAR(200)` | No | — | Indexed (**no** unique constraint on `(restaurant_id, name)` — 739 groups repeat in dataset) |
| `veg_type` | `VARCHAR(16)` | No | — | Indexed, `CHECK (veg_type IN ('veg', 'egg', 'nonveg'))` |
| `jain_friendly` | `BOOLEAN` | No | — | Indexed |
| `spice_level` | `INTEGER` | No | — | Indexed, `CHECK (spice_level >= 0 AND spice_level <= 5)` (0–5 observed) |
| `allergens` | `JSON` | No | — | Default `[]` (7 distinct values observed in dataset) |
| `price` | `INTEGER` | No | — | Indexed, `CHECK (price > 0)` |
| `prep_minutes` | `INTEGER` | No | — | Indexed, `CHECK (prep_minutes > 0)` |
| `rating` | `FLOAT` | No | — | `CHECK (rating >= 0 AND rating <= 5)` |

**Composite index:** `ix_dishes_restaurant_diet_price (restaurant_id, veg_type, jain_friendly, price)`.

### 3.4 `carts`
Model: [cart.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/models/cart.py)

| Column | Type | Nullable | Key | Constraints & Indexes |
|---|---|---|---|---|
| `id` | `VARCHAR(36)` | No | **PK** | UUID4 string |
| `user_id` | `VARCHAR(36)` | No | **FK** → `users.id` | **UNIQUE**, indexed, `ON DELETE CASCADE` (strict 1 active cart per user) |
| `restaurant_id` | `VARCHAR(16)` | Yes | **FK** → `restaurants.id` | Indexed, `ON DELETE SET NULL` |
| `created_at` | `DATETIME` | No | — | UTC now |
| `updated_at` | `DATETIME` | No | — | UTC now, auto-updated |

### 3.5 `cart_items`
Model: [cart.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/models/cart.py)

| Column | Type | Nullable | Key | Constraints & Indexes |
|---|---|---|---|---|
| `id` | `INTEGER` | No | **PK** | Autoincrement |
| `cart_id` | `VARCHAR(36)` | No | **FK** → `carts.id` | Indexed, `ON DELETE CASCADE` |
| `user_id` | `VARCHAR(36)` | No | **FK** → `users.id` | Indexed, `ON DELETE CASCADE` (denormalized owner reference for isolation) |
| `dish_id` | `VARCHAR(16)` | No | **FK** → `dishes.id` | Indexed, `ON DELETE CASCADE` |
| `quantity` | `INTEGER` | No | — | `CHECK (quantity >= 1)` |
| `created_at` | `DATETIME` | No | — | UTC now |
| `updated_at` | `DATETIME` | No | — | UTC now, auto-updated |

**Unique constraint:** `uq_cart_items_cart_dish (cart_id, dish_id)`.  
**Composite index:** `ix_cart_items_user_cart (user_id, cart_id)`.

### 3.6 `order_confirmations`
Model: [order.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/models/order.py) — server-issued, expiring, single-use confirmation records generated by `preview_order`.

| Column | Type | Nullable | Key | Constraints & Indexes |
|---|---|---|---|---|
| `confirmation_id` | `VARCHAR(128)` | No | **PK** | Cryptographically random `secrets.token_urlsafe(32)` |
| `user_id` | `VARCHAR(36)` | No | **FK** → `users.id` | Indexed, `ON DELETE CASCADE` |
| `restaurant_id` | `VARCHAR(16)` | No | **FK** → `restaurants.id` | Indexed, `ON DELETE RESTRICT` |
| `cart_hash` | `VARCHAR(64)` | No | — | SHA-256 of `(user_id, restaurant_id, delivery_address, sorted dish/qty/price)` |
| `snapshot` | `JSON` | No | — | Itemized preview, address, and optional coordinates |
| `subtotal` | `INTEGER` | No | — | `CHECK (subtotal >= 0)` |
| `delivery_fee` | `INTEGER` | No | — | `CHECK (delivery_fee >= 0)` |
| `total_amount` | `INTEGER` | No | — | `CHECK (total_amount >= 0)` |
| `eta_minutes` | `INTEGER` | Yes | — | `CHECK (eta_minutes IS NULL OR eta_minutes >= 0)` |
| `budget_exceeded` | `BOOLEAN` | No | — | `true` when `total_amount > user.default_budget` |
| `requires_high_value_confirm` | `BOOLEAN` | No | — | `true` when `total_amount > 2000` (configurable) |
| `expires_at` | `DATETIME` | No | — | Indexed, default `created_at + ORDER_CONFIRMATION_TTL_SECONDS` (`300s`) |
| `used_at` | `DATETIME` | Yes | — | Set atomically when consumed by `place_order` |
| `created_at` | `DATETIME` | No | — | UTC now |

### 3.7 `orders`
Model: [order.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/models/order.py)

| Column | Type | Nullable | Key | Constraints & Indexes |
|---|---|---|---|---|
| `id` | `VARCHAR(36)` | No | **PK** | UUID4 string |
| `user_id` | `VARCHAR(36)` | No | **FK** → `users.id` | Indexed, `ON DELETE CASCADE` |
| `restaurant_id` | `VARCHAR(16)` | No | **FK** → `restaurants.id` | Indexed, `ON DELETE RESTRICT` |
| `confirmation_id` | `VARCHAR(128)` | Yes | — | **UNIQUE** (prevents replay of `preview_order` tokens) |
| `status` | `VARCHAR(32)` | No | — | Indexed, `CHECK (status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED'))` |
| `delivery_address` | `TEXT` | Yes | — | Snapshot of user delivery address |
| `subtotal` | `INTEGER` | No | — | `CHECK (subtotal >= 0)` |
| `delivery_fee` | `INTEGER` | No | — | `CHECK (delivery_fee >= 0)` |
| `total_amount` | `INTEGER` | No | — | `CHECK (total_amount >= 0)` |
| `eta_minutes` | `INTEGER` | Yes | — | `CHECK (eta_minutes IS NULL OR eta_minutes >= 0)` |
| `created_at` | `DATETIME` | No | — | UTC now |
| `updated_at` | `DATETIME` | No | — | UTC now, auto-updated |

**Composite index:** `ix_orders_user_status_created (user_id, status, created_at)`.

### 3.8 `order_items`
Model: [order.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/models/order.py)

| Column | Type | Nullable | Key | Constraints & Indexes |
|---|---|---|---|---|
| `id` | `INTEGER` | No | **PK** | Autoincrement |
| `order_id` | `VARCHAR(36)` | No | **FK** → `orders.id` | Indexed, `ON DELETE CASCADE` |
| `dish_id` | `VARCHAR(16)` | No | **FK** → `dishes.id` | Indexed, `ON DELETE RESTRICT` |
| `dish_name` | `VARCHAR(200)` | No | — | Immutable snapshot at order time |
| `unit_price` | `INTEGER` | No | — | `CHECK (unit_price > 0)` (immutable snapshot) |
| `quantity` | `INTEGER` | No | — | `CHECK (quantity >= 1)` |
| `line_total` | `INTEGER` | No | — | `CHECK (line_total > 0)` |

**Unique constraint:** `uq_order_items_order_dish (order_id, dish_id)`.

---

## 4. User Isolation Guarantees

- `carts.user_id` is **UNIQUE** and non-null: every user gets at most one isolated cart.
- `cart_items.user_id` mirrors the cart owner for strict query scoping (`WHERE user_id = :current_user_id`).
- `orders.user_id` is non-null and indexed: order listings and lookups must always filter by the authenticated user's ID (enforced in the upcoming API/service modules).
- SQLite `PRAGMA foreign_keys=ON` is executed automatically on every new connection in [database.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/database.py).

---

## 5. Dataset Seeding Process

Script: [seed_db.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/seed/seed_db.py)  
Initializer: [init_db.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/init_db.py)

### How to Run (from `backend/`)
```bash
# Create tables + seed (auto-selects JSON if present, falls back to CSV)
python -m app.init_db

# Force JSON or CSV explicitly
python -m app.seed.seed_db --format json
python -m app.seed.seed_db --format csv
```

### Design Properties
1. **Supports JSON and CSV:** Parses JSON arrays natively; parses CSV via `csv.DictReader` and splits `;`-separated `allergens` via Pydantic `field_validator`.
2. **Validation before insert:** Every restaurant and dish row is validated with `RestaurantSchema` / `DishSchema`. Invalid rows and orphan `restaurant_id` references are skipped and recorded in `SeedReport.errors` instead of crashing the batch.
3. **Idempotent / repeatable:** Existing DB IDs and duplicate IDs inside the same source file are skipped cleanly. Re-running produces `inserted: 0` and preserves exact row counts (`120` restaurants, `3,000` dishes).
4. **Relationship preservation:** Restaurants are seeded and flushed before dishes, guaranteeing valid `dishes.restaurant_id` foreign keys.
5. **Clear import report:** Outputs `records_read`, `inserted`, `skipped_existing`, `skipped_duplicate_in_source`, `skipped_invalid`, `total_in_db`, and any validation warnings.
6. **Automatic dev table creation:** `init_db()` runs both inside `app.init_db` and in FastAPI's startup lifespan in [main.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/main.py).
