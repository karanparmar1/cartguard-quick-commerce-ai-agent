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

from ..config import Settings
from ..mcp_connect import build_connection_params
from ..providers import ProviderSpec, get_provider
from . import instamart, zepto
from .instamart import AddressBook, SavedAddress
from .models import SearchResult

logger = logging.getLogger(__name__)

DEFAULT_MAX_CALLS = 50


class _HeadlessContext:
    """Stands in for ADK's ToolContext. Some platform tools (Instamart) carry a UI widget, and ADK
    calls ``render_ui_widget`` after the call succeeds; there is no UI here, so it is ignored."""

    function_call_id = "cartguard-gateway"

    def render_ui_widget(self, widget: object) -> None:
        return None


class ReadOnlyViolation(PermissionError):
    """Something other than a read-only tool was requested. Never reaches the platform."""


class GatewayError(RuntimeError):
    """The platform failed or answered unusably."""


class AdapterUnavailable(GatewayError):
    """No verified response parser for this provider yet (never guessed)."""


class NeedsAddressChoice(GatewayError):
    """Several saved addresses and no safe default. The user must choose; we never guess."""

    def __init__(self, candidates: tuple[SavedAddress, ...], reason: str) -> None:
        super().__init__(reason)
        self.candidates = candidates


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
        result = await handle.run_async(args=args or {}, tool_context=_HeadlessContext())
        if not isinstance(result, dict):
            raise GatewayError(f"unexpected result type from '{tool}'")
        return result

    async def addresses(self, near: tuple[float, float] | None = None) -> AddressBook:
        """Saved addresses (Instamart). ``near`` is a latitude/longitude hint for ranking."""
        if self.spec.id != instamart.PROVIDER:
            raise AdapterUnavailable(
                f"{self.spec.display_name} keeps your delivery location on its server, so there "
                "is no address to choose here."
            )
        result = await self.call(instamart.ADDRESS_TOOL, instamart.address_args(near))
        return instamart.parse_addresses(result)

    async def search(
        self,
        query: str,
        address: str | None = None,
        near: tuple[float, float] | None = None,
    ) -> SearchResult:
        """Search the platform. Where an address is required it is chosen safely or asked for."""
        if self.spec.id == instamart.PROVIDER:
            book = await self.addresses(near)
            chosen = self._choose_address(book, address)
            result = await self.call(instamart.SEARCH_TOOL, instamart.search_args(query, chosen.id))
            return instamart.parse_search(result)
        adapter = _SEARCH_ADAPTERS.get(self.spec.id)
        if adapter is None:
            raise AdapterUnavailable(
                f"{self.spec.display_name}: search response format not verified yet. It is added "
                "only after a real login test (see docs/ROADMAP.md, phase 1)."
            )
        tool, build_args, parse = adapter
        return parse(await self.call(tool, build_args(query)))

    @staticmethod
    def _choose_address(book: AddressBook, wanted: str | None) -> SavedAddress:
        if not book.addresses:
            raise GatewayError("no saved addresses found; add one in the Swiggy app first")
        if wanted:
            needle = wanted.strip().lower()
            exact = [a for a in book.addresses if a.id.lower() == needle]
            by_prefix = [
                a for a in book.addresses if len(needle) >= 4 and a.id.lower().startswith(needle)
            ]
            by_tag = [a for a in book.addresses if a.tag.lower() == needle]
            for matches in (exact, by_prefix, by_tag):
                if len(matches) == 1:
                    return matches[0]
            raise NeedsAddressChoice(
                book.addresses, f"'{wanted}' does not match exactly one saved address"
            )
        if book.default_id:
            return next(a for a in book.addresses if a.id == book.default_id)
        if len(book.addresses) == 1 and not book.has_more:
            return book.addresses[0]
        raise NeedsAddressChoice(
            book.addresses, "choose which saved address to search near (--address)"
        )
