# Twiggy Genie

**AI-powered food ordering platform** built with FastAPI, SQLite, SQLAlchemy, MCP, Gemini, React, Vite, and Tailwind CSS.

Twiggy Genie allows users to discover restaurants, explore menus, manage carts, preview orders, and place orders through a web interface or an AI assistant connected through the Model Context Protocol (MCP).

## Project Features

- FastAPI commerce API with SQLite and SQLAlchemy.
- Streamable HTTP MCP server at `/mcp`.
- Genie AI Agent using Gemini function calling.
- Eight MCP tools for restaurant discovery and order management.
- Authentication and personalized dietary profiles.
- Dietary and allergen filtering.
- Order preview and explicit confirmation before placement.
- High-value order confirmation safeguards.
- React, Vite, and Tailwind CSS frontend.
- Scripted end-to-end evaluation harness.

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System architecture, security layers, confirmation flow, and limitations.
- [DATASET_ANALYSIS.md](DATASET_ANALYSIS.md) — Dataset audit and analysis.
- [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) — SQLite schema, constraints, indexes, and seeding.
- [COMMERCE_API.md](COMMERCE_API.md) — Restaurants, menus, ETA, safety engine, carts, and orders.
- [MCP_SERVER.md](MCP_SERVER.md) — Streamable HTTP MCP server, authentication, and tools.
- [GENIE_AGENT.md](GENIE_AGENT.md) — Gemini function calling, Genie API, guardrails, and prompt-injection defense.
- [eval/EVAL_REPORT.md](eval/EVAL_REPORT.md) — End-to-end evaluation report.

## Project Structure

```text
Twiggy-Genie/
├── backend/            # FastAPI, SQLAlchemy, SQLite, MCP, Genie Agent
├── dataset/            # Restaurant, dish, and intent datasets
├── eval/               # Evaluation scripts and reports
├── frontend/           # React + Vite + Tailwind CSS
├── ARCHITECTURE.md
├── COMMERCE_API.md
├── DATABASE_SCHEMA.md
├── DATASET_ANALYSIS.md
├── GENIE_AGENT.md
├── MCP_SERVER.md
└── README.md
```

## Environment Variables

Copy `backend/.env.example` to `backend/.env` and configure your own values.

Never commit your actual `.env` file or expose API keys and secrets.

| Variable | Description | Default / Example |
|---|---|---|
| `APP_NAME` | FastAPI application title | `Twiggy Genie API` |
| `APP_ENV` | Application environment | `development` |
| `DEBUG` | FastAPI debug mode | `true` |
| `DATABASE_URL` | SQLAlchemy database URL | `sqlite:///./twiggy_genie.db` |
| `DATASET_DIR` | Dataset directory relative to backend | `../dataset` |
| `JWT_SECRET_KEY` | JWT signing secret | Set a strong random value |
| `JWT_ALGORITHM` | JWT signing algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime | `60` |
| `ORDER_CONFIRMATION_TTL_SECONDS` | Order preview confirmation lifetime | `300` |
| `AVG_DELIVERY_SPEED_KMH` | Assumed delivery speed | `25.0` |
| `DELIVERY_BASE_FEE` | Base delivery fee in INR | `25` |
| `DELIVERY_FEE_PER_KM` | Distance-based delivery fee | `5` |
| `HIGH_VALUE_ORDER_THRESHOLD` | High-value order threshold in INR | `2000` |
| `ORDER_SIMULATOR_ENABLED` | Enable order status simulator | `true` |
| `ORDER_SIMULATOR_INTERVAL_SECONDS` | Simulator transition interval | `5.0` |
| `GEMINI_API_KEY` | Gemini API key | Your API key |
| `GEMINI_MODEL` | Gemini model | `gemini-2.5-flash` |
| `GEMINI_TIMEOUT_SECONDS` | Gemini request timeout | `30.0` |
| `GEMINI_MAX_TOOL_ROUNDS` | Maximum tool-calling rounds | `8` |
| `MCP_SERVER_URL` | Optional remote MCP server URL | Blank for in-process mode |
| `CORS_ORIGINS` | Allowed frontend origins | Local frontend URLs |

For production, configure a persistent, strong `JWT_SECRET_KEY`. Never use placeholder secrets in production.

Generate a random secret locally with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## Local Setup and Run

### Backend

```powershell
cd backend
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m app.init_db
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Backend health endpoint:

```text
http://127.0.0.1:8000/api/health
```

### Frontend

Open another terminal:

```powershell
cd frontend
npm install
npx vite --host 127.0.0.1 --port 5173
```

Frontend:

```text
http://127.0.0.1:5173
```

The local Vite development server proxies `/api` and `/mcp` requests to the backend.

## Authentication and Profile API

Supported diet values:

- `veg`
- `nonveg`
- `jain`
- `eggetarian` (normalized to `egg`)

### 1. Signup

`POST /api/auth/signup`

Example request:

```json
{
  "email": "user@example.com",
  "password": "StrongPassword123!",
  "full_name": "Asha Nair",
  "address": "12 MG Road",
  "city": "Bengaluru",
  "diet": "veg",
  "allergens": ["peanuts"],
  "default_budget": 500
}
```

Returns an access token and user profile.

### 2. Login

`POST /api/auth/login`

Example request:

```json
{
  "email": "user@example.com",
  "password": "StrongPassword123!"
}
```

Returns an access token and user profile.

### 3. Evaluation Token

`POST /api/eval/token`

Creates an isolated evaluation user and returns a Bearer JWT.

Example request:

```json
{
  "diet": "veg",
  "allergens": ["peanuts"],
  "city": "Bengaluru",
  "budget": 500
}
```

Example response:

```json
{
  "token": "<jwt>"
}
```

### 4. Bearer Authentication

Pass the returned JWT in the `Authorization` header:

```http
Authorization: Bearer <jwt>
```

Example:

```bash
curl http://localhost:8000/api/auth/me \
  -H "Authorization: Bearer <jwt>"
```

Missing, malformed, invalid-signature, or expired tokens return `HTTP 401 Unauthorized`.

## MCP Server

Twiggy Genie exposes a Streamable HTTP MCP server at:

```text
http://localhost:8000/mcp
```

The server uses per-user Bearer JWT authentication.

### Registered MCP Tools

1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

Order placement requires a valid confirmation ID returned by `preview_order`.

See [MCP_SERVER.md](MCP_SERVER.md) for tool schemas, request examples, and error handling.

## Testing

Run backend tests:

```powershell
cd backend
python -m pytest -v
```

The README previously recorded this test run for Modules 1–5:

**62 passed, 0 failed, 2 warnings in 47.04 seconds.**

This is a historical result, not a claim about the latest test run. Update this section after running the current test suite.

## Frontend Build

Build the frontend for production:

```powershell
cd frontend
npm install
npm run build
```

The production build is generated in `frontend/dist/`.

## End-to-End Evaluation

The project includes scripted and live Gemini evaluation modes.

### Scripted evaluation

```powershell
python eval/run_eval.py --mode scripted
```

### Live Gemini evaluation

Requires a valid `GEMINI_API_KEY` in `backend/.env`.

```powershell
python eval/run_eval.py --mode live
```

### Previously recorded evaluation result

The recorded scripted evaluation run on `2026-12-23T17:36:02Z` reported:

- Total scenarios: 35
- Passed: 35
- Failed: 0
- Skipped: 0
- Reported success rate: 100%

The evaluation report and results are available here:

- [EVAL_REPORT.md](eval/EVAL_REPORT.md)
- [eval_results.json](eval/eval_results.json)

## Security Notes

- Keep `.env` files private.
- Use strong production JWT secrets.
- Authenticate MCP requests using Bearer tokens.
- Require explicit confirmation before placing an order.
- Validate dietary and allergen constraints.
- Do not expose credentials in source code or public repositories.

## Technology Stack

| Layer | Technologies |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy |
| Database | SQLite |
| AI | Gemini |
| Agent integration | MCP, Python MCP SDK |
| Frontend | React, TypeScript, Vite |
| Styling | Tailwind CSS |
| Testing | Pytest, scripted evaluation |

---

**Repository:** [Twiggy Genie on GitHub](https://github.com/DeeptiDiddi/Twiggy-Genie)