"""Blinkit: planned, deliberately not runnable.

Blinkit publishes no remote MCP server. Its official agent guidance (https://blinkit.com/llms.txt)
describes in-page browser tools (``document.modelContext``), which need a browser-session adapter,
not an MCP client. Re-checked 2026-12-05: llms.txt still says "there is no endpoint to call".
Plan: use an official MCP server if Blinkit ever ships one; otherwise a browser-session adapter.
Community projects use reverse-engineered private APIs; those are intentionally not used here.
"""

from .base import ProviderSpec

BLINKIT = ProviderSpec(
    id="blinkit",
    display_name="Blinkit",
    status="planned",
    docs_url="https://blinkit.com/llms.txt",
    verification="Documentation reviewed 2026-12-05. No official remote MCP endpoint exists.",
    unsupported_reason=(
        "Blinkit has no official remote MCP server; its agent interface is in-page browser tools "
        "(see https://blinkit.com/llms.txt). A browser-session adapter is planned. Unofficial "
        "reverse-engineered APIs are intentionally not used."
    ),
)
