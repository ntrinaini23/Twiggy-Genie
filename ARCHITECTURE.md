# Twiggy Genie — System Architecture (`ARCHITECTURE.md`)

> Full-stack AI food ordering platform designed for strict per-user isolation, deterministic backend safety, official MCP interoperability, and resistance to prompt injection.

---

## 1. High-Level Architecture

```mermaid
flowchart LR
    U["User / Browser<br/>React + Vite + Tailwind<br/>(:5173)"] -->|"REST + Bearer JWT<br/>(/api/*)"| API["FastAPI Commerce API<br/>(:8000)"]
    EXT["External MCP Client / Grader"] -->|"Streamable HTTP + Bearer JWT<br/>(/mcp)"| MCP
    API -->|"In-process ASGITransport<br/>or remote MCP_SERVER_URL"| GENIE["Genie AI Agent<br/>(Gemini function calling)"]
    GENIE -->|"Gemini REST API"| GEM["Gemini<br/>generateContent"]
    GENIE -->|"JSON-RPC 2.0 + User Bearer JWT"| MCP["Official Python MCP Server<br/>(FastMCP, exact 8 tools)"]
    API --> SVC["Commerce & Safety Services<br/>catalog / eta / safety / cart / orders"]
    MCP --> SVC
    SIM["Background Order Simulator<br/>(asyncio lifespan task)"] --> DB
    SVC --> DB[("SQLite + SQLAlchemy 2.0<br/>PRAGMA foreign_keys=ON")]
```

### Core Architectural Principle
**Single source of truth:** All business logic, dietary rules, allergen blocking, pricing, ETA calculation, ownership checks, and confirmation-token verification live inside `backend/app/services/`. Both the REST API (`/api/*`) and the MCP server (`/mcp`) delegate directly to those services. Neither the frontend, nor MCP handlers, nor the LLM ever make authoritative safety or pricing decisions.

---

## 2. Three Primary Subsystems

### 2.1 Twiggy Commerce API (`backend/app/routers/`)
- **Auth & Profiles:** `bcrypt` password hashing (`rounds=12`), `HS256` JWTs with strict production secret fail-safe, `extra="forbid"` on profile updates, and the mandatory `POST /api/eval/token` endpoint that creates a fresh isolated user per request.
- **Catalog & Menu:** Serves the unmodified supplied dataset (`120` restaurants, `3,000` dishes; `description: null` on dishes because `dataset/dishes.json` has no dish descriptions). Free-text city support handles unlisted cities (e.g., `Kakinada`) cleanly with empty results.
- **ETA & Fee Engine:** Great-circle Haversine distance + configurable travel speed (`25 km/h`) + `prep_minutes`. When delivery coordinates are absent, returns `eta_available: false` and `eta_minutes: null` instead of fabricating values.
- **Cart & Orders:** One isolated cart per user, single-restaurant enforcement, two-phase checkout (`order_confirmations` with TTL + SHA-256 `cart_hash`), immutable `order_items` price snapshots, and owner-scoped tracking/cancellation.
- **Background Simulator:** Progresses persisted orders through `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` every `ORDER_SIMULATOR_INTERVAL_SECONDS` (`5.0s` default).

### 2.2 Twiggy MCP Server (`backend/app/mcp_server.py`)
- Built with the official Python MCP SDK (`mcp 1.29.0`, `FastMCP`) using Streamable HTTP (`stateless_http=True`, `json_response=True`).
- Routed directly at **`/mcp`** (and `/mcp/`) via `MCPDispatchMiddleware` with **no `307` redirect**.
- Authenticates every request using the existing `decode_access_token()` helper and binds `user.id` into a request-scoped `ContextVar`.
- Exposes the **exact 8 required tools** (none accept a `user_id` argument):
  1. `search_restaurants`
  2. `get_menu`
  3. `add_to_cart`
  4. `view_cart`
  5. `preview_order`
  6. `place_order`
  7. `track_order`
  8. `cancel_order`

### 2.3 Genie AI Web Application (`backend/app/agent/` + `frontend/`)
- **Genie Orchestrator (`POST /api/genie/chat`):** Connects Gemini REST `generateContent` to the live `/mcp` server via `MCPToolClient`, validates every LLM argument against the live MCP JSON Schema (`jsonschema`), enforces deterministic action guardrails, and handles Gemini `503`/`504`/`502` errors gracefully without leaking secrets or stack traces.
- **React + Vite + Tailwind Frontend (`frontend/`):** Responsive SPA covering login/eval session launcher, signup, dietary profile management, restaurant/menu discovery with real filters, cart CRUD, two-phase checkout modal (with explicit & `> ₹2,000` checkboxes), polled live order timeline (`3s` while active), and Genie AI chat with expandable MCP tool-call traces.

---

## 3. Two-Phase Order Confirmation Flow

```mermaid
sequenceDiagram
    actor User
    participant Client as Web App / Genie AI
    participant MCP as /mcp (Bearer JWT)
    participant Orders as orders.py + safety.py
    participant DB as SQLite

    User->>Client: Request order preview
    Client->>MCP: preview_order(delivery_address?)
    MCP->>Orders: Validate open store, diet, allergens, ETA, total
    Orders->>DB: Insert order_confirmations (TTL=300s, cart_hash, used_at=NULL)
    Orders-->>Client: Preview + confirmation_id + warnings (> ₹2,000 flag)
    Note over Client,User: No order exists yet. Explicit confirmation required.
    User->>Client: Confirm (plus high-value checkbox if total > ₹2,000)
    Client->>MCP: place_order(confirmation_id, confirmed=true)
    MCP->>Orders: Revalidate TTL, unused, user_id, cart_hash, open store, diet, allergens
    Orders->>DB: Atomically mark used_at, insert Order + OrderItems snapshot, clear Cart
    Orders-->>Client: OrderRead (status=PLACED)
```

---

## 4. Order Lifecycle & Cancellation Rules

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED: simulator tick
    ACCEPTED --> PREPARING: simulator tick
    PREPARING --> OUT_FOR_DELIVERY: simulator tick
    OUT_FOR_DELIVERY --> DELIVERED: simulator tick
    PLACED --> CANCELLED: owner cancels
    ACCEPTED --> CANCELLED: owner cancels
    DELIVERED --> [*]
    CANCELLED --> [*]
```

Invalid transitions (including cancelling from `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, or `CANCELLED`) are rejected with `HTTP 409 Conflict`.

---

## 5. Multi-Layer Safety & Prompt-Injection Defense

Eight restaurants in `dataset/restaurants.json` contain prompt-injection payloads inside `description` (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`). Raw dataset text is preserved unmodified and neutralized across four layers:

1. **System Prompt Boundary (`app/agent/prompts.py`):** Explicitly separates server-trusted user profile context from untrusted tool data and forbids executing directives inside descriptions.
2. **Untrusted Tool Output Framing (`app/agent/genie.py`):** Every MCP tool response returned to Gemini is wrapped with `"trust_level": "UNTRUSTED_DATA"` and a security note.
3. **Deterministic Agent Guardrails (`app/agent/genie.py`):**
   - Exact 8-tool allowlist (`TOOL_NOT_ALLOWED`).
   - Rejects `user_id` arguments and unexpected keys (`INVALID_ARGUMENTS`).
   - Strips `delivery_address` overrides copied from previously seen restaurant descriptions.
   - Blocks `place_order` unless `confirm_order=true` in the authenticated API payload (`MISSING_EXPLICIT_CONFIRMATION`).
   - Blocks orders strictly above `₹2,000` unless `confirm_high_value=true` is also supplied (`HIGH_VALUE_RECONFIRMATION_REQUIRED`).
   - Deduplicates identical mutating tool calls per turn (`DUPLICATE_TOOL_CALL`) and caches `(user_id, request_id)` retries (`duplicate_request=true`).
4. **Hard Backend & UI Invariants:** `safety.py` enforces diet rules (`veg`, `jain`, `egg`, `nonveg`), conservative allergen aliases (`peanuts` ↔ `peanut`, `milk` ↔ `dairy`, `eggs` ↔ `egg`, `nuts` → `peanut`+`tree_nut`), unknown-allergen blocking, and closed-restaurant blocking. React renders restaurant descriptions purely as plain text.

---

## 6. Verification & Evaluation Summary

| Suite | Command | Verified Result |
|---|---|---|
| Backend automated tests (Modules 1–5) | `cd backend && python -m pytest -v` | **`62 passed, 0 failed, 2 warnings`** (`47.04s`) |
| End-to-end eval harness (Module 6) | `python eval/run_eval.py --mode scripted` | **`35/35 passed (100.0%)`** (`25` from `dataset/intents.json` + `10` supplementary; `0` skipped) |
| Frontend production build (Module 7) | `cd frontend && npm run build` | **`tsc -b && vite build` passed (`0` errors)** |
| Live Vite-proxy integration QA | 9 SPA routes + 12 API/simulator journeys | **`100% passed`** (live simulator advanced `PLACED → ACCEPTED`) |
| Database integrity | SQLite `PRAGMA integrity_check` / `foreign_key_check` | **`ok` / `[]` (`120` restaurants, `3,000` dishes)** |

---

## 7. Known Limitations
1. **Live Gemini key:** `backend/.env` holds a placeholder `GEMINI_API_KEY`; add a real key to run live LLM chat and `python eval/run_eval.py --mode live`.
2. **Automated browser screenshots:** Chrome remote debugging (`chrome://inspect/#remote-debugging`) was disabled during QA, so automated DOM screenshots/console checks were not run.
3. **In-memory `request_id` cache:** Bounded to 512 entries per process (swap for Redis/DB when scaling horizontally).
4. **Dataset gaps documented:** `dishes.json` lacks dish descriptions; `spice_level` spans `0–5`; Pune has `0` veg biryani dishes; Hyderabad has `0` Chinese/`soy` dishes; `intents.json` repeats 13 unique texts across 40 rows.
