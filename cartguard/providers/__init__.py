"""Provider registry: look up a quick-commerce platform by id.

Adding a platform = one data file in this package + one line below. See docs/PROVIDERS.md.
"""

from __future__ import annotations

from .base import (
    RISKY_NAME_TOKENS,
    WRITE_NAME_TOKENS,
    ProviderSpec,
    ProviderSpecError,
    Status,
)
from .bigbasket import BIGBASKET
from .blinkit import BLINKIT
from .swiggy_instamart import SWIGGY_INSTAMART
from .zepto import ZEPTO

DEFAULT_PROVIDER = "zepto"

_PROVIDERS: tuple[ProviderSpec, ...] = (ZEPTO, SWIGGY_INSTAMART, BIGBASKET, BLINKIT)
_REGISTRY: dict[str, ProviderSpec] = {p.id: p for p in _PROVIDERS}
_ALIASES: dict[str, str] = {
    "instamart": "swiggy_instamart",
    "swiggy": "swiggy_instamart",
    "swiggy-instamart": "swiggy_instamart",
}

if len(_REGISTRY) != len(_PROVIDERS):  # pragma: no cover - import-time sanity check
    raise ProviderSpecError("duplicate provider id in registry")


class UnknownProviderError(ValueError):
    """The requested provider id is not registered."""


class ProviderUnavailableError(ValueError):
    """The provider exists but cannot run yet (status 'planned')."""


def normalize_provider_id(name: str) -> str:
    key = name.strip().lower().replace(" ", "_")
    return _ALIASES.get(key, key.replace("-", "_"))


def list_providers() -> list[ProviderSpec]:
    return list(_PROVIDERS)


def get_provider(name: str) -> ProviderSpec:
    """Return a runnable provider, or raise a clear, actionable error (fail closed)."""
    pid = normalize_provider_id(name)
    spec = _REGISTRY.get(pid)
    if spec is None:
        valid = ", ".join(sorted(p.id for p in _PROVIDERS if p.is_runnable))
        raise UnknownProviderError(f"Unknown provider {name!r}. Valid providers: {valid}")
    if not spec.is_runnable:
        raise ProviderUnavailableError(
            f"Provider '{spec.id}' is not available yet. {spec.unsupported_reason}"
        )
    return spec


__all__ = [
    "DEFAULT_PROVIDER",
    "RISKY_NAME_TOKENS",
    "ProviderSpec",
    "ProviderSpecError",
    "ProviderUnavailableError",
    "Status",
    "UnknownProviderError",
    "WRITE_NAME_TOKENS",
    "get_provider",
    "list_providers",
    "normalize_provider_id",
]
