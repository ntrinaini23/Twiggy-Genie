from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.agent.mcp_client import MCPToolDefinition
from app.config import get_settings

logger = logging.getLogger(__name__)

_PLACEHOLDER_KEYS = {"", "your_gemini_api_key_here"}


@dataclass(frozen=True)
class GeminiFunctionCall:
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class GeminiResponse:
    text: str | None = None
    function_calls: list[GeminiFunctionCall] = field(default_factory=list)
    raw_content: dict[str, Any] | None = None


class GeminiAPIError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class GeminiClientProtocol(Protocol):
    async def generate(
        self,
        *,
        system_instruction: str,
        contents: list[dict[str, Any]],
        tools: list[MCPToolDefinition],
    ) -> GeminiResponse: ...


def _sanitize_schema_for_gemini(schema: dict[str, Any]) -> dict[str, Any]:
    """Convert JSON Schema from MCP into Gemini OpenAPI-subset schema."""
    if not isinstance(schema, dict):
        return {"type": "STRING"}

    nullable = False
    if "anyOf" in schema and isinstance(schema["anyOf"], list):
        non_null = []
        for branch in schema["anyOf"]:
            if isinstance(branch, dict) and branch.get("type") == "null":
                nullable = True
            elif isinstance(branch, dict):
                non_null.append(branch)
        if non_null:
            merged = dict(non_null[0])
            base = _sanitize_schema_for_gemini(merged)
            if nullable:
                base["nullable"] = True
            if "description" in schema:
                base["description"] = str(schema["description"])
            return base

    raw_type = schema.get("type", "object")
    if isinstance(raw_type, list):
        non_null_types = [t for t in raw_type if t != "null"]
        nullable = nullable or ("null" in raw_type)
        raw_type = non_null_types[0] if non_null_types else "string"

    type_map = {
        "object": "OBJECT",
        "string": "STRING",
        "integer": "INTEGER",
        "number": "NUMBER",
        "boolean": "BOOLEAN",
        "array": "ARRAY",
    }
    gem_type = type_map.get(str(raw_type).lower(), "STRING")
    out: dict[str, Any] = {"type": gem_type}

    if "description" in schema and schema["description"]:
        out["description"] = str(schema["description"])
    if nullable:
        out["nullable"] = True
    if "enum" in schema and isinstance(schema["enum"], list):
        out["enum"] = schema["enum"]

    if gem_type == "OBJECT":
        props = schema.get("properties")
        if isinstance(props, dict):
            out["properties"] = {
                str(k): _sanitize_schema_for_gemini(v)
                for k, v in props.items()
                if isinstance(v, dict)
            }
        required = schema.get("required")
        if isinstance(required, list):
            out["required"] = [str(r) for r in required]
    elif gem_type == "ARRAY":
        items = schema.get("items")
        if isinstance(items, dict):
            out["items"] = _sanitize_schema_for_gemini(items)

    return out


def build_gemini_tools_payload(tools: list[MCPToolDefinition]) -> list[dict[str, Any]]:
    declarations = []
    for tool in tools:
        declarations.append(
            {
                "name": tool.name,
                "description": tool.description,
                "parameters": _sanitize_schema_for_gemini(tool.input_schema),
            }
        )
    return [{"functionDeclarations": declarations}] if declarations else []


def parse_gemini_response(data: dict[str, Any]) -> GeminiResponse:
    """Safely parse and validate Gemini generateContent JSON payload."""
    if not isinstance(data, dict):
        raise GeminiAPIError(502, "Genie AI returned an invalid response envelope.")

    candidates = data.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise GeminiAPIError(502, "Genie AI returned no response candidates.")

    first = candidates[0]
    if not isinstance(first, dict):
        raise GeminiAPIError(502, "Genie AI returned a malformed candidate.")

    content = first.get("content")
    if not isinstance(content, dict):
        # Safety blocks or empty stops return a finishReason without content
        finish_reason = first.get("finishReason")
        if finish_reason:
            return GeminiResponse(
                text="I could not complete that request safely. Please rephrase your food order.",
                function_calls=[],
                raw_content=None,
            )
        raise GeminiAPIError(502, "Genie AI returned missing content.")

    parts = content.get("parts")
    if not isinstance(parts, list):
        raise GeminiAPIError(502, "Genie AI returned malformed content parts.")

    text_chunks: list[str] = []
    fn_calls: list[GeminiFunctionCall] = []

    for part in parts:
        if not isinstance(part, dict):
            continue
        if isinstance(part.get("text"), str):
            text_chunks.append(part["text"])
        if "functionCall" in part:
            fc = part["functionCall"]
            if not isinstance(fc, dict) or not isinstance(fc.get("name"), str) or not fc["name"].strip():
                raise GeminiAPIError(502, "Genie AI returned a malformed function call.")
            args = fc.get("args", {})
            if not isinstance(args, dict):
                raise GeminiAPIError(502, "Genie AI function call args must be an object.")
            fn_calls.append(GeminiFunctionCall(name=fc["name"].strip(), args=args))

    joined_text = "\n".join(chunk.strip() for chunk in text_chunks if chunk.strip()) or None
    return GeminiResponse(text=joined_text, function_calls=fn_calls, raw_content=content)


class GeminiRESTClient:
    """Async httpx client for the Gemini REST generateContent API."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        settings = get_settings()
        self.api_key = (settings.gemini_api_key if api_key is None else api_key).strip()
        self.model = (settings.gemini_model if model is None else model).strip()
        self.timeout_seconds = (
            settings.gemini_timeout_seconds if timeout_seconds is None else timeout_seconds
        )

    async def generate(
        self,
        *,
        system_instruction: str,
        contents: list[dict[str, Any]],
        tools: list[MCPToolDefinition],
    ) -> GeminiResponse:
        if self.api_key in _PLACEHOLDER_KEYS:
            raise GeminiAPIError(
                503,
                "Gemini API key is not configured. Set GEMINI_API_KEY in backend/.env.",
            )

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "contents": contents,
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 1024,
            },
        }
        gem_tools = build_gemini_tools_payload(tools)
        if gem_tools:
            payload["tools"] = gem_tools

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    url,
                    headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                    json=payload,
                )
        except httpx.TimeoutException:
            raise GeminiAPIError(504, "Genie AI service timed out. Please try again.")
        except httpx.HTTPError:
            logger.exception("Gemini network error")
            raise GeminiAPIError(502, "Genie AI service is temporarily unavailable.")

        if resp.status_code == 429:
            retry_after = resp.headers.get("retry-after", "").strip()
            msg = "Genie AI rate limit reached. Please retry shortly."
            if retry_after.isdigit():
                msg = f"Genie AI rate limit reached. Please retry in {retry_after} seconds."
            logger.warning("Gemini API returned HTTP 429 (retry-after=%s)", retry_after or "n/a")
            raise GeminiAPIError(503, msg)
        if resp.status_code >= 400:
            # Never leak API key or verbose upstream body.
            logger.warning("Gemini API returned HTTP %s", resp.status_code)
            raise GeminiAPIError(502, "Genie AI service returned an error.")

        try:
            data = resp.json()
        except ValueError:
            raise GeminiAPIError(502, "Genie AI returned invalid JSON.")

        return parse_gemini_response(data)
