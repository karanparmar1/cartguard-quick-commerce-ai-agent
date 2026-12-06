"""MCP access for cart snapshot and restore (no checkout or payment tools)."""

from __future__ import annotations

import logging
from typing import Any

from google.adk.tools.mcp_tool import McpToolset

from ..config import Settings
from ..mcp_connect import build_connection_params
from ..providers import ProviderSpec, get_provider

logger = logging.getLogger(__name__)

INSTAMART = "swiggy_instamart"
ZEPTO = "zepto"

_ALLOWED = {
    INSTAMART: frozenset({"get_cart", "update_cart"}),
    ZEPTO: frozenset({"view_cart", "update_cart"}),
}


class CartGatewayError(RuntimeError):
    pass


class _HeadlessContext:
    function_call_id = "cartguard-cart"

    def render_ui_widget(self, widget: object) -> None:
        return None


class CartGateway:
    """Call only cart read/write tools that are on the provider allowlist."""

    def __init__(
        self,
        settings: Settings,
        spec: ProviderSpec | None = None,
        *,
        connection_params: Any | None = None,
        max_calls: int = 20,
    ) -> None:
        self.spec = spec or get_provider(settings.provider)
        allowed = _ALLOWED.get(self.spec.id)
        if not allowed:
            raise CartGatewayError(f"{self.spec.display_name} has no cart gateway tools")
        self._allowed = allowed
        self._max_calls = max_calls
        self._calls = 0
        self._tools: dict[str, Any] | None = None
        self._toolset = McpToolset(
            connection_params=connection_params or build_connection_params(settings, self.spec),
            tool_filter=sorted(allowed),
        )

    async def __aenter__(self) -> CartGateway:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def close(self) -> None:
        await self._toolset.close()

    async def _tool(self, name: str) -> Any:
        if self._tools is None:
            self._tools = {t.name: t for t in await self._toolset.get_tools()}
        tool = self._tools.get(name)
        if tool is None:
            raise CartGatewayError(f"tool {name!r} is not available on the server")
        return tool

    async def call(self, tool: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        if tool not in self._allowed:
            raise CartGatewayError(f"tool {tool!r} is not permitted on {self.spec.id}")
        if tool not in self.spec.safe_tools:
            raise CartGatewayError(f"tool {tool!r} is not on the provider allowlist")
        self._calls += 1
        if self._calls > self._max_calls:
            raise CartGatewayError("cart gateway call budget exceeded")
        logger.info("cart_gateway tool=%s", tool)
        handle = await self._tool(tool)
        result = await handle.run_async(args=args or {}, tool_context=_HeadlessContext())
        if not isinstance(result, dict):
            raise CartGatewayError(f"unexpected result type from '{tool}'")
        if result.get("isError"):
            raise CartGatewayError(f"{tool} failed")
        structured = result.get("structuredContent")
        if isinstance(structured, dict):
            return structured
        return result

    async def read_cart(self) -> dict[str, Any]:
        if self.spec.id == INSTAMART:
            return await self.call("get_cart")
        return await self.call("view_cart")

    async def write_cart(self, args: dict[str, Any]) -> dict[str, Any]:
        return await self.call("update_cart", args)
