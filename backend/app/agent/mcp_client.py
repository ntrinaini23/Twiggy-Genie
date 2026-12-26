from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

import httpx
from starlette.types import ASGIApp

from app.mcp_server import EXACT_MCP_TOOL_NAMES

logger = logging.getLogger(__name__)

MCP_ACCEPT = "application/json, text/event-stream"
_ALLOWED_TOOL_SET = frozenset(EXACT_MCP_TOOL_NAMES)


@dataclass(frozen=True)
class MCPToolDefinition:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class MCPToolCallResult:
    is_error: bool
    payload: dict[str, Any]


class MCPClientError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class MCPToolClient:
    """Streamable HTTP client invoking the real /mcp server with the user's Bearer token."""

    def __init__(
        self,
        *,
        bearer_token: str,
        mcp_url: str = "",
        asgi_app: ASGIApp | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.bearer_token = bearer_token
        self.mcp_url = mcp_url.strip()
        self.asgi_app = asgi_app
        self.timeout_seconds = timeout_seconds
        self._rpc_counter = 0

    def _next_id(self) -> int:
        self._rpc_counter += 1
        return self._rpc_counter

    async def _post_rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
        }
        if params is not None:
            body["params"] = params

        headers = {
            "Authorization": f"Bearer {self.bearer_token}",
            "Accept": MCP_ACCEPT,
            "Content-Type": "application/json",
        }

        try:
            if self.mcp_url:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    resp = await client.post(self.mcp_url, headers=headers, json=body)
            elif self.asgi_app is not None:
                transport = httpx.ASGITransport(app=self.asgi_app)
                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="http://twiggy.internal",
                    timeout=self.timeout_seconds,
                ) as client:
                    resp = await client.post("/mcp", headers=headers, json=body)
            else:
                raise MCPClientError(500, "MCP client is missing both mcp_url and asgi_app.")
        except httpx.TimeoutException:
            raise MCPClientError(504, "MCP server request timed out.")
        except httpx.HTTPError:
            logger.exception("MCP transport error on method=%s", method)
            raise MCPClientError(502, "Failed to communicate with MCP server.")

        if resp.status_code == 401:
            raise MCPClientError(401, "Unauthorized MCP request.")
        if resp.status_code >= 400:
            raise MCPClientError(502, f"MCP server returned HTTP {resp.status_code}.")

        try:
            rpc_data = resp.json()
        except ValueError:
            raise MCPClientError(502, "MCP server returned non-JSON response.")

        if not isinstance(rpc_data, dict):
            raise MCPClientError(502, "MCP server returned invalid JSON-RPC envelope.")
        if "error" in rpc_data:
            err = rpc_data.get("error")
            msg = err.get("message", "MCP JSON-RPC error.") if isinstance(err, dict) else "MCP JSON-RPC error."
            raise MCPClientError(502, str(msg))
        result = rpc_data.get("result")
        if not isinstance(result, dict):
            raise MCPClientError(502, "MCP server returned invalid result object.")
        return result

    async def list_tools(self) -> list[MCPToolDefinition]:
        """Fetch live tool definitions from /mcp and verify exact allowlist."""
        result = await self._post_rpc("tools/list", {})
        raw_tools = result.get("tools")
        if not isinstance(raw_tools, list):
            raise MCPClientError(502, "MCP tools/list returned invalid tool array.")

        defs: list[MCPToolDefinition] = []
        for tool in raw_tools:
            if not isinstance(tool, dict):
                continue
            name = tool.get("name")
            if not isinstance(name, str) or name not in _ALLOWED_TOOL_SET:
                logger.warning("Ignoring unexpected MCP tool: %r", name)
                continue
            schema = tool.get("inputSchema")
            defs.append(
                MCPToolDefinition(
                    name=name,
                    description=str(tool.get("description") or ""),
                    input_schema=schema if isinstance(schema, dict) else {"type": "object", "properties": {}},
                )
            )
        return defs

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> MCPToolCallResult:
        """Invoke a single allowlisted tool on /mcp."""
        if name not in _ALLOWED_TOOL_SET:
            return MCPToolCallResult(
                is_error=True,
                payload={"ok": False, "status_code": 400, "error": f"Tool '{name}' is not allowed."},
            )

        result = await self._post_rpc("tools/call", {"name": name, "arguments": arguments})
        is_error = bool(result.get("isError", False))
        content = result.get("content")

        if not isinstance(content, list) or not content or not isinstance(content[0], dict):
            return MCPToolCallResult(
                is_error=True,
                payload={"ok": False, "status_code": 502, "error": "Malformed MCP tool result content."},
            )

        text = content[0].get("text")
        if not isinstance(text, str):
            return MCPToolCallResult(
                is_error=True,
                payload={"ok": False, "status_code": 502, "error": "MCP tool returned non-text content."},
            )

        if is_error and text.startswith("Error executing tool ") and ": {" in text:
            text = text.split(": ", 1)[1]

        try:
            parsed = json.loads(text)
        except ValueError:
            if is_error:
                return MCPToolCallResult(
                    is_error=True,
                    payload={"ok": False, "status_code": 400, "error": text[:400]},
                )
            return MCPToolCallResult(
                is_error=True,
                payload={"ok": False, "status_code": 502, "error": "MCP tool returned non-JSON result."},
            )

        if not isinstance(parsed, dict):
            return MCPToolCallResult(
                is_error=True,
                payload={"ok": False, "status_code": 502, "error": "MCP tool result must be a JSON object."},
            )
        return MCPToolCallResult(is_error=is_error, payload=parsed)
