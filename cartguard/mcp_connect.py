"""Pinned mcp-remote bridge to each provider's official URL."""

from __future__ import annotations

from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters

from .config import Settings, resolve_mcp_url
from .providers import ProviderSpec


def build_connection_params(settings: Settings, spec: ProviderSpec) -> StdioConnectionParams:
    return StdioConnectionParams(
        server_params=StdioServerParameters(
            command="npx",
            args=[
                "-y",
                f"mcp-remote@{settings.mcp_remote_version}",
                resolve_mcp_url(settings, spec),
            ],
        ),
        timeout=settings.mcp_timeout_s,
    )
