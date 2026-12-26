# Twiggy Genie — Commerce API (`COMMERCE_API.md`)

> Built on FastAPI + SQLAlchemy 2.0 + SQLite with deterministic backend safety validation and real dataset records (`120` restaurants, `3,000` dishes).

---

## 1. Endpoints & Authentication

| Method | Path | Auth | Success Status | Description |
|---|---|---|---|---|
| `GET` | `/api/restaurants` | Optional Bearer JWT | `200` | Search restaurants with city, cuisine, veg, jain, rating, price, ETA, open filters |
| `GET` | `/api/restaurants/{restaurant_id}/menu` | Optional Bearer JWT | `200` | Full restaurant menu using dataset fields only |
| `POST` | `/api/cart/items` | **Required** Bearer JWT | `201` | Add dish (safety + open-store + single-restaurant enforced) |
| `GET` | `/api/cart` | **Required** Bearer JWT | `200` | Retrieve authenticated user's cart with totals & ETA |
| `PUT` | `/api/cart/items/{item_id}` | **Required** Bearer JWT | `200` | Update item quantity (ownership + safety revalidated) |
| `DELETE` | `/api/cart/items/{item_id}` | **Required** Bearer JWT | `200` | Remove item from authenticated user's cart |
| `POST` | `/api/orders/preview` | **Required** Bearer JWT | `200` | Validate cart, compute price/ETA, issue expiring `confirmation_id` |
| `POST` | `/api/orders` | **Required** Bearer JWT | `201` | Place order (requires `confirmation_id` + `confirmed: true`) |
| `GET` | `/api/orders` | **Required** Bearer JWT | `200` | List authenticated user's orders |
| `GET` | `/api/orders/{order_id}` | **Required** Bearer JWT | `200` | Retrieve a single order belonging to authenticated user |
| `POST` | `/api/orders/{order_id}/cancel` | **Required** Bearer JWT | `200` | Cancel order (only from `PLACED` or `ACCEPTED`) |

> On optional-auth catalog routes: if no `Authorization` header is sent, browsing works publicly. If a Bearer token *is* provided and invalid/expired, HTTP `401` is returned.

---

## 2. Dataset Fidelity Notes

- Restaurant `description` fields are preserved verbatim and flagged with `"description_is_untrusted_data": true`. Eight dataset restaurants contain prompt-injection payloads; backend services never interpret or execute text inside descriptions.
- `dataset/dishes.json` does **not** include per-dish descriptions, so menu items return `"description": null` rather than fabricated text.
- `cuisine` and `is_open` (`is_available`) come from the parent `restaurants` table.

---

## 3. Delivery ETA & Fee Calculation

Implementation: [eta.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/services/eta.py)

- **Distance:** Great-circle **Haversine** distance (km) between restaurant `(lat, lng)` and delivery `(lat, lng)` (supplied via query/body or user profile).
- **Travel time:** `ceil((distance_km / AVG_DELIVERY_SPEED_KMH) * 60)` minutes (`0` if distance is `0`). Default speed: **`25.0 km/h`**.
- **ETA:** `prep_minutes + travel_minutes` (for carts/orders, `prep_minutes` is the max prep time among items).
- **Delivery fee:**
  - With coordinates: `DELIVERY_BASE_FEE + ceil(distance_km * DELIVERY_FEE_PER_KM)` (default: `₹25 + ₹5/km`).
  - Without coordinates: flat `DELIVERY_BASE_FEE` (`₹25`).
- **Missing location behavior:** When `lat` or `lng` is unavailable, the API explicitly returns:
  ```json
  {
    "eta_available": false,
    "distance_km": null,
    "travel_minutes": null,
    "eta_minutes": null,
    "eta_note": "Delivery location coordinates unavailable; ETA cannot be estimated."
  }
  ```
  Filtering by `max_eta` without coordinates returns `HTTP 400`.

---

## 4. Deterministic Safety Engine

Implementation: [safety.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/services/safety.py)  
Runs deterministically on **add-to-cart**, **update-cart-item**, **order preview**, and **order placement**. Never relies on an LLM.

### Rules
1. **Closed restaurants:** `is_open == false` → blocked (`HTTP 409`, `RESTAURANT_CLOSED`).
2. **Dietary rules:**
   - `jain`: requires `veg_type == "veg"` AND `jain_friendly == true`.
   - `veg`: requires `veg_type == "veg"`.
   - `egg` (`eggetarian`): allows `veg` and `egg`.
   - `nonveg`: allows `veg`, `egg`, and `nonveg`.
   - Violations return `HTTP 400`, `DIET_VIOLATION`.
3. **Allergen normalization & aliases:** Case, whitespace, hyphens/underscores, and plurals are normalized. Examples:
   - `peanuts`, `groundnut(s)` → `peanut`
   - `milk`, `lactose`, `cheese`, `butter`, `ghee`, `paneer`, `curd`, `yogurt` → `dairy`
   - `eggs`, `albumen` → `egg`
   - `wheat`, `barley`, `rye`, `maida` → `gluten`
   - `soya`, `soybean(s)`, `tofu` → `soy`
   - `prawn(s)`, `shrimp(s)`, `crab(s)`, `lobster(s)` → `shellfish`
   - `almond(s)`, `cashew(s)`, `walnut(s)`, `tree nuts` → `tree_nut`
   - Generic `nut` / `nuts` → conservatively blocks **both** `peanut` and `tree_nut`.
   - Defense-in-depth: `veg_type == "egg"` always implies `egg` allergen even if untagged.
4. **Conservative unknown/ambiguous handling:**
   - If `dish.allergens` is missing/non-list or contains unrecognized/blank entries while the user declares allergens → blocked (`UNKNOWN_DISH_ALLERGENS`).
   - If the user declares an allergen not tracked in the dataset (e.g., `sesame`) → blocked (`UNVERIFIABLE_USER_ALLERGEN`).
5. **Prompt injection defense:** Delivery address, open status, diet checks, allergen checks, and confirmation tokens are enforced strictly from authenticated user state and database rows — never from restaurant description text.

---

## 5. Order Lifecycle & Simulator

Implementation: [orders.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/services/orders.py), [order_simulator.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/services/order_simulator.py)

```text
PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED
   │         │
   └─────────┴──→ CANCELLED
```

- **Background simulator:** Runs inside FastAPI lifespan when `ORDER_SIMULATOR_ENABLED=true`. Advances active orders every `ORDER_SIMULATOR_INTERVAL_SECONDS` (default: `5.0s`) and persists updates to SQLite.
- **Cancellation rules:** Allowed **only** from `PLACED` or `ACCEPTED` by the order owner. Returns `HTTP 409` from `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, or `CANCELLED`.
- **Invalid transitions:** Rejected strictly against `ALLOWED_ORDER_TRANSITIONS`.
- **Two-phase confirmation:** `POST /api/orders/preview` issues a cryptographically random `confirmation_id` with TTL (`ORDER_CONFIRMATION_TTL_SECONDS`, default `300s`) and SHA-256 `cart_hash`. `POST /api/orders` rejects missing, unconfirmed (`confirmed != true`), invalid, wrong-user, expired, reused, or cart-mutated confirmation IDs.
- **Price snapshots:** `order_items` persists `dish_name`, `unit_price`, `quantity`, and `line_total` at purchase time so later catalog edits never alter historical orders.

---

## 6. Request & Response Examples

### Search Restaurants — `GET /api/restaurants?city=Bengaluru&vegetarian=true&max_price=200&lat=12.9716&lng=77.5946`
```json
{
  "total": 20,
  "limit": 50,
  "offset": 0,
  "restaurants": [
    {
      "id": "R001",
      "name": "Chaat Hub 1",
      "city": "Bengaluru",
      "cuisine": "South Indian",
      "description": "South Indian favourites in Bengaluru, cooked fresh.",
      "description_is_untrusted_data": true,
      "lat": 13.04221,
      "lng": 77.61355,
      "rating": 4.7,
      "open_hours": "10:00-23:00",
      "is_open": true,
      "price_band": 2,
      "min_dish_price": 120,
      "matching_dish_count": 5,
      "distance_km": 8.11,
      "travel_minutes": 20,
      "min_prep_minutes": 10,
      "eta_minutes": 30,
      "eta_available": true,
      "eta_note": "Estimated at 25 km/h Haversine travel + 10 min prep."
    }
  ],
  "note": null
}
```

### Get Menu — `GET /api/restaurants/R001/menu`
```json
{
  "restaurant_id": "R001",
  "name": "Chaat Hub 1",
  "city": "Bengaluru",
  "cuisine": "South Indian",
  "is_open": true,
  "dishes": [
    {
      "dish_id": "D0001",
      "name": "Mysore Masala Dosa",
      "description": null,
      "price": 343,
      "cuisine": "South Indian",
      "veg_type": "veg",
      "jain_friendly": false,
      "spice_level": 4,
      "allergens": [],
      "prep_minutes": 10,
      "rating": 4.1,
      "is_available": true,
      "eta_minutes": null,
      "eta_available": false
    }
  ]
}
```

### Add to Cart — `POST /api/cart/items`
Request:
```json
{"dish_id": "D0001", "quantity": 2}
```
Response (`201 Created`): returns `CartRead` with `items`, `subtotal`, `delivery_fee`, `total_amount`, and ETA metadata.

### Preview Order — `POST /api/orders/preview`
Request:
```json
{"delivery_address": "12 MG Road, Bengaluru", "lat": 12.9716, "lng": 77.5946}
```
Response (`200 OK`): returns `confirmation_id`, `expires_at`, itemized snapshot, `subtotal`, `delivery_fee`, `total_amount`, `budget_exceeded`, `high_value_order`, `warnings`, and `requires_explicit_confirmation: true`.

### Place Order — `POST /api/orders`
Request:
```json
{"confirmation_id": "<token-from-preview>", "confirmed": true}
```
Response (`201 Created`): returns `OrderRead` with `status: "PLACED"` and immutable `items` snapshots.

### Cancel Order — `POST /api/orders/{order_id}/cancel`
Response (`200 OK`): returns `OrderRead` with `status: "CANCELLED"` (or `409` if already past `ACCEPTED`).

---

## 7. Automated Test Results

Command: `Set-Location backend; python -m pytest -v`

- **Result:** `45 passed, 1 warning in 41.20s` (`0` failed)
  - `tests/test_database.py` (Module 1): `10` passed
  - `tests/test_auth.py` (Module 2): `19` passed
  - `tests/test_commerce.py` (Module 3): `16` passed (covers all 21 required Module 3 checks)
- **Bug caught & fixed during testing:** SQLAlchemy `expire_on_commit=False` cached an empty `cart.items` list after `GET /api/cart` prior to `POST /api/cart/items` on the same session. Fixed with `execution_options(populate_existing=True)` and `db.expire_all()` after commits in `services/cart.py` and `services/orders.py`.
