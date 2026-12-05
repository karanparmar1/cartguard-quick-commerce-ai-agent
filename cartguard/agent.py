"""CartGuard: a safe-by-design quick-commerce shopping agent on Google ADK + MCP.

The active platform (Zepto, Swiggy Instamart, ...) and the model are chosen by configuration;
see ``cartguard.toml``. It prepares a cart and can never place an order or pay.

Exposes ``root_agent`` so ``adk web`` / ``adk run`` can discover it.
"""

from __future__ import annotations

from typing import Any

from google.adk.agents import LlmAgent
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from google.genai import types
from mcp import StdioServerParameters

from .config import Settings, resolve_mcp_url
from .guardrails import ToolPolicy
from .models import is_gemini_api_model, resolve_model
from .prompts import build_instruction
from .providers import ProviderSpec, get_provider


def build_connection_params(settings: Settings, spec: ProviderSpec) -> StdioConnectionParams:
    """The pinned ``mcp-remote`` bridge to the provider's official, host-checked URL."""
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


def build_toolset(
    settings: Settings,
    spec: ProviderSpec,
    connection_params: Any | None = None,
) -> McpToolset:
    """Create the provider's MCP toolset, restricted to its allowlist.

    ``connection_params`` is only for tests (point at a fake server); production uses
    the pinned ``mcp-remote`` bridge to the provider's official URL.
    """
    if connection_params is None:
        connection_params = build_connection_params(settings, spec)
    return McpToolset(
        connection_params=connection_params,
        tool_filter=list(spec.safe_tools),  # hard allowlist - strongest guardrail
    )


def build_generate_config(settings: Settings) -> types.GenerateContentConfig:
    """Temperature always; timeout + retries only where the genai client applies."""
    http_options = None
    if is_gemini_api_model(settings.model):
        http_options = types.HttpOptions(
            timeout=int(settings.model_timeout_s * 1000),  # milliseconds
            retry_options=types.HttpRetryOptions(
                attempts=settings.model_retries,
                http_status_codes=[429, 500, 503],
            ),
        )
    return types.GenerateContentConfig(
        temperature=settings.model_temperature, http_options=http_options
    )


def build_agent(
    settings: Settings | None = None,
    *,
    toolset: McpToolset | None = None,
    model: Any | None = None,
) -> LlmAgent:
    """Build the agent for the configured provider. Fails closed on any unsafe setup.

    ``toolset`` and ``model`` are injection points for tests.
    """
    settings = settings or Settings.load()
    spec = get_provider(settings.provider)  # raises for unknown / planned providers
    policy = ToolPolicy.from_spec(spec, settings.max_tool_calls_per_turn)
    return LlmAgent(
        model=model if model is not None else resolve_model(settings.model),
        name="cartguard",
        description=(
            f"Prepares a {spec.display_name} grocery cart. Never places orders or handles payment."
        ),
        instruction=build_instruction(spec),
        tools=[toolset if toolset is not None else build_toolset(settings, spec)],
        before_tool_callback=policy.callback(),
        generate_content_config=build_generate_config(settings),
    )


root_agent = build_agent()
