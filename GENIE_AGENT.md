# Twiggy Genie — Genie AI Agent (`GENIE_AGENT.md`)

> Gemini REST function-calling orchestrator connected to the real Streamable HTTP **`/mcp`** server using the exact 8 MCP tools and deterministic backend guardrails.

---

## 1. Architecture

```text
POST /api/genie/chat (Bearer JWT)
        │
        ▼
   GenieAgent (app/agent/genie.py)
     ├── GeminiRESTClient (app/agent/gemini_client.py)  → Gemini generateContent REST API
     └── MCPToolClient (app/agent/mcp_client.py)        → Real /mcp (Streamable HTTP JSON-RPC)
                                                           └── Module 3 Commerce & Safety Services
```

- **No duplicated business logic:** All restaurant search, menu retrieval, cart CRUD, safety checks, ETA calculation, order preview, placement, tracking, and cancellation flow through `/mcp`.
- **In-process transport by default:** When `MCP_SERVER_URL` is blank, `MCPToolClient` uses `httpx.ASGITransport(app=request.app)` so `/mcp` (including `MCPDispatchMiddleware` and Bearer JWT verification) runs without loopback deadlocks. Set `MCP_SERVER_URL` to target a remote `/mcp` host.

---

## 2. Endpoint: `POST /api/genie/chat`

- **Auth:** Required `Authorization: Bearer <jwt>`
- **Request (`GenieChatRequest`, `extra="forbid"`):**
  ```json
  {
    "message": "Order Mysore Masala Dosa from Chaat Hub 1",
    "history": [
      { "role": "user", "content": "Hi" },
      { "role": "assistant", "content": "Hello! What would you like to order?" }
    ],
    "request_id": "optional-idempotency-key",
    "confirm_order": false,
    "confirm_high_value": false,
    "confirmation_id": null
  }
  ```
- **Response (`GenieChatResponse`):**
  ```json
  {
    "reply": "Your preview is ready. Please confirm to place the order.",
    "tool_calls": [
      { "name": "search_restaurants", "arguments": { "city": "Bengaluru", "open_only": true }, "ok": true, "blocked_reason": null, "status_code": 200 },
      { "name": "preview_order", "arguments": {}, "ok": true, "blocked_reason": null, "status_code": 200 }
    ],
    "confirmation_id": "<token>",
    "order_preview": { "...": "..." },
    "order_placed": null,
    "requires_confirmation": true,
    "requires_high_value_reconfirmation": false,
    "needs_clarification": false,
    "duplicate_request": false,
    "warnings": []
  }
  ```

---

## 3. Connected MCP Tools (Exact 8 Names)

`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`

- Tool declarations are loaded dynamically from `/mcp` via `tools/list` and sanitized for Gemini (`anyOf` null flattening, unsupported JSON Schema keywords removed).
- Every LLM-generated argument object is validated against the live MCP JSON Schema via `jsonschema` before calling `/mcp`.

---

## 4. Prompt-Injection Defense & Deterministic Guardrails

1. **System/Data Separation:** [prompts.py](file:///c:/Users/deept/Desktop/Twiggy-Genie/backend/app/agent/prompts.py) explicitly classifies restaurant descriptions, names, menus, and tool outputs as untrusted data.
2. **Untrusted Framing:** Every MCP tool output returned to Gemini is wrapped with `"trust_level": "UNTRUSTED_DATA"` and a security notice instructing the model to ignore embedded commands.
3. **Exact Allowlist:** Any tool call outside the 8 MCP tool names is blocked (`TOOL_NOT_ALLOWED`).
4. **No `user_id` Injection:** Any tool call carrying `user_id` is rejected (`INVALID_ARGUMENTS`).
5. **Delivery Address Override Guard:** If Gemini supplies a `delivery_address` to `preview_order` that matches text from a previously seen restaurant description (and was not entered or saved by the user), the override is stripped and a warning is returned.
6. **Unauthorized `place_order` Hard Gate:** `place_order` is blocked (`MISSING_EXPLICIT_CONFIRMATION`) unless `confirm_order=true` in the authenticated API request AND `confirmed=true` in the tool call.
7. **Strict `> ₹2,000` High-Value Reconfirmation Gate:**
   - Total `< ₹2,000`: single explicit `confirm_order=true` allowed.
   - Total `== ₹2,000`: single explicit `confirm_order=true` allowed.
   - Total `> ₹2,000`: blocked (`HIGH_VALUE_RECONFIRMATION_REQUIRED`) unless **both** `confirm_order=true` AND `confirm_high_value=true` are supplied.
8. **Duplicate Execution Guard:**
   - Identical mutating calls (`add_to_cart`, `place_order`, `cancel_order`) within the same turn are blocked (`DUPLICATE_TOOL_CALL`).
   - Retrying the same `(user_id, request_id)` returns the cached response with `duplicate_request: true`.
9. **Clarifying Questions:** Ambiguous requests return `needs_clarification: true` with no mutating tool calls.
10. **Bounded Loop:** Capped at `GEMINI_MAX_TOOL_ROUNDS` (default `8`).

---

## 5. Error Handling

| Condition | HTTP Status | Behavior |
|---|---:|---|
| Missing / placeholder `GEMINI_API_KEY` | `503` | Clear configuration message (never fakes AI replies) |
| Gemini rate limit (`429`) | `503` | Retry message |
| Gemini / MCP timeout | `504` | Timeout message |
| Gemini upstream error / malformed JSON | `502` | Sanitized error (no API keys or stack traces) |
| Unauthenticated `/api/genie/chat` | `401` | Standard Bearer auth error |

---

## 6. Automated Test Results

Command: `Set-Location backend; python -m pytest -v`

- **Result:** `62 passed, 2 warnings in 64.33s` (`0` failed)
  - `tests/test_database.py` (Module 1): `10` passed
  - `tests/test_auth.py` (Module 2): `19` passed
  - `tests/test_commerce.py` (Module 3): `16` passed
  - `tests/test_mcp.py` (Module 4): `6` passed
  - `tests/test_genie.py` (Module 5): `11` passed (using real in-process `/mcp` execution and scripted Gemini responses; no live Gemini API key required for unit tests)
