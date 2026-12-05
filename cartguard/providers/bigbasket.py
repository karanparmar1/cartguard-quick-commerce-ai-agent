"""BigBasket: planned, deliberately not runnable yet.

BigBasket runs a remote MCP endpoint on its own domain (``mcp.bigbasket.com/mcp``, OAuth with
dynamic client registration; scopes read, write, cart, products). It publishes **no tool catalogue
or documentation**, and the tool list is only visible after sign-in. Every tool must be seen and
classified before this provider may run, so it stays planned until that review is done.

To unlock it: sign in, list the real tools (``cartguard discover bigbasket``), classify each one as
safe or forbidden in this file, then follow docs/PROVIDERS.md. Tool names are never guessed.
"""

from .base import ProviderSpec

BIGBASKET = ProviderSpec(
    id="bigbasket",
    display_name="BigBasket",
    status="planned",
    docs_url="https://www.bigbasket.com/",
    verification=(
        "Endpoint probed 2026-12-05: mcp.bigbasket.com/mcp answers 401 with OAuth metadata. "
        "No public documentation; tools not yet seen or classified."
    ),
    unsupported_reason=(
        "BigBasket has an MCP endpoint (mcp.bigbasket.com/mcp) but publishes no tool list, and "
        "tools are only visible after sign-in. Each tool must be reviewed and classified before "
        "it can be enabled; none are assumed."
    ),
)
