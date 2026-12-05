"""Setup and health checks behind ``cartguard doctor``.

Each check returns a :class:`Check`. Network-touching helpers are injectable so the
logic is unit-tested without credentials.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
import sys
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from .config import ConfigError, Settings, find_config_file, resolve, resolve_mcp_url
from .providers import (
    ProviderSpec,
    ProviderUnavailableError,
    UnknownProviderError,
    get_provider,
)

OK, WARN, FAIL = "ok", "warn", "fail"
MIN_PYTHON = (3, 11)
MCP_AUTH_DIR = Path.home() / ".mcp-auth"

# ADK talks to the Gemini API on v1beta, while google-genai defaults to v1. Some models (for
# example the ``*-latest`` aliases) exist only on v1beta, so probes must use the same version.
GEMINI_API_VERSION = "v1beta"

ToolLister = Callable[[Settings, ProviderSpec], Awaitable[list[str]]]


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str


def mask(secret: str) -> str:
    """Show just enough of a secret to recognise it."""
    return f"{secret[:4]}…{secret[-2:]}" if len(secret) > 8 else "***"


def check_python(version: tuple[int, ...] | None = None) -> Check:
    v = version or sys.version_info[:3]
    text = ".".join(map(str, v[:3]))
    if tuple(v[:2]) >= MIN_PYTHON:
        return Check("Python", OK, text)
    return Check("Python", FAIL, f"{text}; need >= {'.'.join(map(str, MIN_PYTHON))}")


def check_node(which: Callable[[str], str | None] = shutil.which) -> Check:
    if which("npx"):
        return Check("Node.js / npx", OK, "npx found (needed to run mcp-remote)")
    return Check("Node.js / npx", FAIL, "npx not found; install Node.js from https://nodejs.org")


def check_config(env: Mapping[str, str] | None = None) -> tuple[Check, Settings | None]:
    try:
        path = find_config_file(env)
        settings, _ = resolve(env)
    except ConfigError as exc:
        return Check("Config", FAIL, str(exc)), None
    where = str(path) if path else "built-in defaults (no cartguard.toml found)"
    return Check("Config", OK, f"loaded from {where}"), settings


def check_provider(settings: Settings) -> tuple[Check, ProviderSpec | None]:
    """Provider exists, can run, and its URL setting is acceptable."""
    try:
        spec = get_provider(settings.provider)
        resolve_mcp_url(settings, spec)
    except (UnknownProviderError, ProviderUnavailableError, ConfigError) as exc:
        return Check("Provider", FAIL, str(exc)), None
    if spec.status == "experimental":
        return (
            Check(
                "Provider",
                WARN,
                f"{spec.display_name} is EXPERIMENTAL: {spec.verification}",
            ),
            spec,
        )
    return Check("Provider", OK, f"{spec.display_name} ({spec.status})"), spec


def check_allowlist(spec: ProviderSpec) -> Check:
    # ProviderSpec validates itself at import; this reports the numbers.
    return Check(
        "Tool allowlist",
        OK,
        f"{len(spec.safe_tools)} allowed, {len(spec.forbidden_tools)} forbidden, no overlap",
    )


def check_api_key(env: Mapping[str, str] | None = None) -> tuple[Check, str | None]:
    env = os.environ if env is None else env
    key = (env.get("GOOGLE_API_KEY") or env.get("GEMINI_API_KEY") or "").strip()
    if not key or key == "your-gemini-api-key":
        return (
            Check("Gemini API key", FAIL, "missing; run `cartguard init` or edit .env"),
            None,
        )
    return Check("Gemini API key", OK, f"set ({mask(key)})"), key


def probe_model(api_key: str, model: str, timeout_s: float = 30.0) -> None:
    """Send a tiny request. Listing models is not enough: some listed models 404."""
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            api_version=GEMINI_API_VERSION, timeout=int(timeout_s * 1000)
        ),
    )
    client.models.generate_content(
        model=model,
        contents="Reply with the single word: ok",
        config=types.GenerateContentConfig(max_output_tokens=32),
    )


def list_models(api_key: str) -> list[str]:
    """Models that support ``generateContent`` for this key (listed, not guaranteed usable)."""
    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=api_key, http_options=types.HttpOptions(api_version=GEMINI_API_VERSION)
    )
    return sorted(
        m.name.removeprefix("models/")
        for m in client.models.list()
        if "generateContent" in (m.supported_actions or [])
    )


def check_model(
    settings: Settings, api_key: str, probe: Callable[..., None] = probe_model
) -> Check:
    from .models import is_gemini_api_model

    name = f"Model {settings.model}"
    if not is_gemini_api_model(settings.model):
        return Check(
            name,
            WARN,
            "served via LiteLLM; not probed. Make sure that vendor's API key is set.",
        )
    try:
        probe(api_key, settings.model, min(settings.model_timeout_s, 30.0))
    except Exception as exc:  # network/API errors vary widely; report the message
        return Check(name, FAIL, _short(exc) + " (try `cartguard models`)")
    return Check(name, OK, "responded")


def mcp_login_file_prefix(url: str) -> str:
    """mcp-remote names its cached files ``<md5(server url)>_*`` (best effort, 0.17.x)."""
    return hashlib.md5(url.encode()).hexdigest()  # noqa: S324 - filename compat, not security


def check_mcp_login(spec: ProviderSpec, url: str, auth_dir: Path | None = None) -> Check:
    auth_dir = MCP_AUTH_DIR if auth_dir is None else auth_dir
    name = f"{spec.display_name} login"
    prefix = mcp_login_file_prefix(url)
    if auth_dir.is_dir() and any(auth_dir.rglob(f"{prefix}_tokens.json")):
        return Check(name, OK, "cached OAuth login found")
    return Check(
        name,
        WARN,
        "no cached login yet; the first tool call opens a browser to sign in",
    )


async def list_server_tools(settings: Settings, spec: ProviderSpec) -> list[str]:
    """List every tool the MCP server offers, WITHOUT the allowlist (read-only)."""
    from google.adk.tools.mcp_tool import McpToolset
    from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
    from mcp import StdioServerParameters

    toolset = McpToolset(
        connection_params=StdioConnectionParams(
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
    )
    try:
        tools = await asyncio.wait_for(toolset.get_tools(), 90)
        return sorted(t.name for t in tools)
    finally:
        await toolset.close()


def check_mcp_tools(
    settings: Settings,
    spec: ProviderSpec,
    lister: ToolLister = list_server_tools,
) -> list[Check]:
    """Compare the live server tool list with the reviewed allowlist (drift check)."""
    try:
        server = set(asyncio.run(lister(settings, spec)))
    except Exception as exc:
        return [Check("MCP server", FAIL, _short(exc))]
    checks = [Check("MCP server", OK, f"{len(server)} tools reachable")]
    missing = sorted(set(spec.safe_tools) - server)
    if missing:
        checks.append(Check("Allowlist drift", WARN, f"allowed but not on server: {missing}"))
    unreviewed = sorted(server - spec.classified_tools)
    if unreviewed:
        checks.append(
            Check(
                "New tools",
                WARN,
                f"unreviewed (blocked by default): {unreviewed}. "
                f"Review, then classify in providers/{spec.id}.py.",
            )
        )
    else:
        checks.append(Check("New tools", OK, "every server tool is classified; none unreviewed"))
    return checks


def run_doctor(
    env: Mapping[str, str] | None = None,
    *,
    offline: bool = False,
    mcp: bool = False,
    probe: Callable[..., None] = probe_model,
    lister: ToolLister = list_server_tools,
) -> list[Check]:
    checks = [check_python(), check_node()]
    config_check, settings = check_config(env)
    checks.append(config_check)

    spec = None
    if settings is not None:
        provider_check, spec = check_provider(settings)
        checks.append(provider_check)
        if spec is not None:
            checks.append(check_allowlist(spec))

    key_check, key = check_api_key(env)
    checks.append(key_check)
    if settings is not None and key and not offline:
        checks.append(check_model(settings, key, probe))
    if settings is not None and spec is not None:
        checks.append(check_mcp_login(spec, resolve_mcp_url(settings, spec)))
        if mcp and not offline:
            checks.extend(check_mcp_tools(settings, spec, lister))
    return checks


def _short(exc: Exception) -> str:
    text = " ".join(str(exc).split())
    return f"{type(exc).__name__}: {text[:200]}"
