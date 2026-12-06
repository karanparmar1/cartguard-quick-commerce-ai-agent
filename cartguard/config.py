"""Layered configuration.

Precedence (highest wins)::

    environment variables (incl. .env)  >  cartguard.toml  >  built-in defaults

Secrets (``GOOGLE_API_KEY``) live in ``.env`` only. Everything else is a
non-secret setting that can be changed in ``cartguard.toml`` or overridden with a
``CARTGUARD_*`` environment variable. Run ``cartguard config`` to see the
effective value and source of every setting.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

DEFAULT_PROVIDER = "zepto"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_MODEL_RETRIES = 4
DEFAULT_MODEL_TIMEOUT_S = 60.0
DEFAULT_MODEL_TEMPERATURE = 0.2
DEFAULT_MAX_TOOL_CALLS = 20
# Pinned on purpose: ``npx -y <unpinned>`` would run whatever is latest.
DEFAULT_MCP_REMOTE_VERSION = "0.17.4"
DEFAULT_MCP_TIMEOUT_S = 30.0

CONFIG_FILENAME = "cartguard.toml"
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class ConfigError(ValueError):
    """Raised for an invalid or unreadable configuration."""


@dataclass(frozen=True)
class Settings:
    """Immutable settings for one agent build."""

    provider: str = DEFAULT_PROVIDER
    max_tool_calls_per_turn: int = DEFAULT_MAX_TOOL_CALLS
    model: str = DEFAULT_MODEL
    model_retries: int = DEFAULT_MODEL_RETRIES
    model_timeout_s: float = DEFAULT_MODEL_TIMEOUT_S
    model_temperature: float = DEFAULT_MODEL_TEMPERATURE
    mcp_url: str = ""  # empty = use the provider's official URL
    allow_custom_mcp_host: bool = False
    mcp_remote_version: str = DEFAULT_MCP_REMOTE_VERSION
    mcp_timeout_s: float = DEFAULT_MCP_TIMEOUT_S
    # When false, the agent may not call update_cart (use cartguard cart restore instead).
    cart_writes_enabled: bool = False

    def __post_init__(self) -> None:
        if not self.provider.strip():
            raise ConfigError("agent.provider / CARTGUARD_PROVIDER must not be empty")
        if self.max_tool_calls_per_turn < 1:
            raise ConfigError("agent.max_tool_calls_per_turn must be >= 1")
        if not self.model.strip():
            raise ConfigError("model name must not be empty")
        if not 0 <= self.model_temperature <= 2:
            raise ConfigError("model.temperature must be between 0 and 2")
        if self.mcp_url and not self.mcp_url.startswith("https://"):
            raise ConfigError("mcp.url / CARTGUARD_MCP_URL must use https://")
        if self.model_retries < 1:
            raise ConfigError("model.retries / CARTGUARD_MODEL_RETRIES must be >= 1")
        if self.model_timeout_s <= 0 or self.mcp_timeout_s <= 0:
            raise ConfigError("timeouts must be > 0 seconds")
        if not self.mcp_remote_version.strip():
            raise ConfigError("mcp.remote_version must not be empty (pinning is required)")

    @classmethod
    def load(cls, *, load_env_file: bool = True) -> Settings:
        """Load settings: defaults < ``cartguard.toml`` < env (``.env`` is read first)."""
        if load_env_file:
            read_dotenv()
        return resolve()[0]


# attribute -> (toml section, toml key, env var, type)
FIELD_SPECS: dict[str, tuple[str, str, str, type]] = {
    "provider": ("agent", "provider", "CARTGUARD_PROVIDER", str),
    "max_tool_calls_per_turn": (
        "agent",
        "max_tool_calls_per_turn",
        "CARTGUARD_MAX_TOOL_CALLS",
        int,
    ),
    "model": ("model", "name", "CARTGUARD_MODEL", str),
    "model_retries": ("model", "retries", "CARTGUARD_MODEL_RETRIES", int),
    "model_timeout_s": ("model", "timeout_s", "CARTGUARD_MODEL_TIMEOUT_S", float),
    "model_temperature": ("model", "temperature", "CARTGUARD_MODEL_TEMPERATURE", float),
    "mcp_url": ("mcp", "url", "CARTGUARD_MCP_URL", str),
    "allow_custom_mcp_host": (
        "mcp",
        "allow_custom_host",
        "CARTGUARD_ALLOW_CUSTOM_MCP_HOST",
        bool,
    ),
    "mcp_remote_version": ("mcp", "remote_version", "CARTGUARD_MCP_REMOTE_VERSION", str),
    "mcp_timeout_s": ("mcp", "timeout_s", "CARTGUARD_MCP_TIMEOUT_S", float),
    "cart_writes_enabled": (
        "agent",
        "cart_writes_enabled",
        "CARTGUARD_CART_WRITES_ENABLED",
        bool,
    ),
}


def read_dotenv() -> None:
    from dotenv import find_dotenv, load_dotenv

    load_dotenv(find_dotenv(usecwd=True), override=False)


def find_config_file(env: Mapping[str, str] | None = None) -> Path | None:
    """Locate ``cartguard.toml``: ``CARTGUARD_CONFIG``, then cwd, then project root."""
    env = os.environ if env is None else env
    explicit = env.get("CARTGUARD_CONFIG")
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ConfigError(f"CARTGUARD_CONFIG points to a missing file: {path}")
        return path
    for candidate in (Path.cwd() / CONFIG_FILENAME, PROJECT_ROOT / CONFIG_FILENAME):
        if candidate.is_file():
            return candidate
    return None


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from exc
    known = {(s, k) for s, k, _, _ in FIELD_SPECS.values()}
    for section, body in data.items():
        if not isinstance(body, dict):
            raise ConfigError(f"{path}: '{section}' must be a table like [{section}]")
        for key in body:
            if (section, key) not in known:
                raise ConfigError(f"{path}: unknown setting [{section}] {key}")
    return data


_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


def _coerce(value: Any, typ: type, where: str) -> Any:
    try:
        if typ is bool:
            if isinstance(value, bool):
                return value
            text = str(value).strip().lower()
            if text in _TRUE:
                return True
            if text in _FALSE:
                return False
            raise ValueError
        if typ is int:
            if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
                raise ValueError
            return int(value)
        if typ is float:
            if isinstance(value, bool):
                raise ValueError
            return float(value)
        return str(value)
    except (TypeError, ValueError):
        raise ConfigError(f"{where}: expected {typ.__name__}, got {value!r}") from None


def resolve(
    env: Mapping[str, str] | None = None, config_path: Path | None = None
) -> tuple[Settings, dict[str, str]]:
    """Resolve settings and report where each value came from."""
    env = os.environ if env is None else env
    path = config_path if config_path is not None else find_config_file(env)
    file_data = _read_toml(path) if path else {}
    defaults = {f.name: f.default for f in fields(Settings)}

    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    for attr, (section, key, env_var, typ) in FIELD_SPECS.items():
        if env.get(env_var):
            values[attr] = _coerce(env[env_var], typ, f"env {env_var}")
            sources[attr] = f"env {env_var}"
        elif path and key in file_data.get(section, {}):
            values[attr] = _coerce(file_data[section][key], typ, f"{path} [{section}] {key}")
            sources[attr] = f"{path.name} [{section}] {key}"
        else:
            values[attr] = defaults[attr]
            sources[attr] = "default"
    return Settings(**values), sources


def resolve_mcp_url(settings: Settings, spec: Any) -> str:
    """Effective MCP URL: the provider's official one unless overridden on an allowed host."""
    if not settings.mcp_url:
        return spec.mcp_url
    from urllib.parse import urlparse

    host = urlparse(settings.mcp_url).hostname or ""
    if host in spec.allowed_hosts or settings.allow_custom_mcp_host:
        return settings.mcp_url
    raise ConfigError(
        f"mcp.url host '{host}' is not an official host for provider '{spec.id}' "
        f"(allowed: {', '.join(spec.allowed_hosts)}). Set mcp.allow_custom_host = true "
        "only if you fully trust that server."
    )
