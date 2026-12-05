"""A model-free path to the platform: call READ-ONLY tools directly and get structured data.

Comparison must not depend on what a language model says, so prices come from tool output through
this gateway. It can reach only the provider's ``read_only_tools`` (search, product, serviceability,
cart view). Cart writes, address/store selection and everything forbidden are unreachable, enforced
twice: the toolset only exposes the read-only subset, and every call is checked again here.
"""

from __future__ import annotations

import logging
from typing import Any

from google.adk.tools.mcp_tool import McpToolset

from ..agent import build_connection_params
from ..config import Settings
from ..providers import ProviderSpec, get_provider
from . import zepto
from .models import SearchResult

logger = logging.getLogger(__name__)

DEFAULT_MAX_CALLS = 50


class ReadOnlyViolation(PermissionError):
    """Something other than a read-only tool was requested. Never reaches the platform."""


class GatewayError(RuntimeError):
    """The platform failed or answered unusably."""


class AdapterUnavailable(GatewayError):
    """No verified response parser for this provider yet (never guessed)."""


# Verified response parsers. A provider is added only after its real responses were inspected.
_SEARCH_ADAPTERS = {
    "zepto": (zepto.SEARCH_TOOL, zepto.search_args, zepto.parse_search),
}


class ReadOnlyGateway:
    def __init__(
        self,
        settings: Settings,
        spec: ProviderSpec | None = None,
        *,
        connection_params: Any | None = None,
        max_calls: int = DEFAULT_MAX_CALLS,
    ) -> None:
        self.spec = spec or get_provider(settings.provider)
        if not self.spec.read_only_tools:
            raise ReadOnlyViolation(f"{self.spec.id} defines no read-only tools")
        self._max_calls = max_calls
        self._calls = 0
        self._tools: dict[str, Any] | None = None
        self._toolset = McpToolset(
            connection_params=connection_params or build_connection_params(settings, self.spec),
            tool_filter=list(self.spec.read_only_tools),
        )

    async def __aenter__(self) -> ReadOnlyGateway:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def close(self) -> None:
        await self._toolset.close()

    async def call(self, tool: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call one read-only tool. Only the tool name is logged, never arguments or results."""
        if tool not in self.spec.read_only_tools:
            logger.warning("gateway BLOCKED not_read_only name=%s", tool)
            raise ReadOnlyViolation(f"'{tool}' is not a read-only tool on {self.spec.id}")
        self._calls += 1
        if self._calls > self._max_calls:
            raise GatewayError(f"call budget ({self._max_calls}) used up")
        if self._tools is None:
            self._tools = {t.name: t for t in await self._toolset.get_tools()}
        handle = self._tools.get(tool)
        if handle is None:
            raise GatewayError(f"'{tool}' is not offered by the {self.spec.display_name} server")
        logger.info("gateway call name=%s", tool)
        result = await handle.run_async(args=args or {}, tool_context=None)
        if not isinstance(result, dict):
            raise GatewayError(f"unexpected result type from '{tool}'")
        return result

    async def search(self, query: str) -> SearchResult:
        adapter = _SEARCH_ADAPTERS.get(self.spec.id)
        if adapter is None:
            raise AdapterUnavailable(
                f"{self.spec.display_name}: search response format not verified yet. It is added "
                "only after a real login test (see docs/ROADMAP.md, phase 1)."
            )
        tool, build_args, parse = adapter
        result = await self.call(tool, build_args(query))
        return parse(result)
