"""Provider specification: the single source of truth for what the agent may do on a platform.

A ``ProviderSpec`` is frozen and validates itself at import time. An invalid spec raises
``ProviderSpecError`` immediately, so a bad provider can never load (fail closed).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlparse

Status = Literal["supported", "experimental", "planned"]

# Tool names containing any of these must never be on an allowlist.
# (Reads like ``get_past_order_items`` are fine; verbs that mutate money or accounts are not.)
RISKY_NAME_TOKENS: tuple[str, ...] = (
    "create_",
    "place_",
    "confirm_",
    "checkout",
    "payment",
    "pay_",
    "wallet",
    "upi",
    "delete_",
    "clear_",
    "add_saved",
    "update_user",
    "update_drop",
)


# A tool that reads data may not carry any of these verbs: they change the cart, the selected
# address or the selected store. ``read_only_tools`` feeds the LLM-free comparison path.
WRITE_NAME_TOKENS: tuple[str, ...] = ("update_", "select_", "set_", "add_", "remove_")


class ProviderSpecError(ValueError):
    """Raised when a provider specification is unsafe or malformed."""


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    display_name: str
    status: Status
    docs_url: str
    verification: str  # honest note on how this provider was verified
    mcp_url: str = ""
    allowed_hosts: tuple[str, ...] = ()
    safe_tools: tuple[str, ...] = ()
    forbidden_tools: frozenset[str] = frozenset()
    # Subset of safe_tools that only READ (search, product, serviceability, cart view). The
    # comparison path may call nothing else. Never includes cart writes or selection.
    read_only_tools: tuple[str, ...] = ()
    # tool -> tools that must have been called earlier in the SAME turn
    preconditions: dict[str, tuple[str, ...]] = field(default_factory=dict)
    playbook: str = ""  # provider-specific "how to prepare a cart" instructions
    unsupported_reason: str = ""  # required when status == "planned"

    def __post_init__(self) -> None:
        if not self.id or self.id != self.id.lower() or " " in self.id:
            raise ProviderSpecError(f"invalid provider id: {self.id!r}")
        if self.status == "planned":
            if not self.unsupported_reason:
                raise ProviderSpecError(f"{self.id}: planned providers need unsupported_reason")
            if self.safe_tools or self.read_only_tools or self.mcp_url:
                raise ProviderSpecError(
                    f"{self.id}: planned providers must not expose tools or a URL"
                )
            return
        self._validate_runnable()

    def _validate_runnable(self) -> None:
        pid = self.id
        parsed = urlparse(self.mcp_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ProviderSpecError(f"{pid}: mcp_url must be an https URL")
        if parsed.hostname not in self.allowed_hosts:
            raise ProviderSpecError(f"{pid}: mcp_url host {parsed.hostname!r} not in allowed_hosts")
        if not self.safe_tools:
            raise ProviderSpecError(f"{pid}: safe_tools is empty")
        if len(set(self.safe_tools)) != len(self.safe_tools):
            raise ProviderSpecError(f"{pid}: duplicate entries in safe_tools")
        overlap = set(self.safe_tools) & self.forbidden_tools
        if overlap:
            raise ProviderSpecError(f"{pid}: forbidden tools in allowlist: {sorted(overlap)}")
        risky = sorted(t for t in self.safe_tools if any(tok in t for tok in RISKY_NAME_TOKENS))
        if risky:
            raise ProviderSpecError(f"{pid}: risky-named tools in allowlist: {risky}")
        not_allowed = sorted(set(self.read_only_tools) - set(self.safe_tools))
        if not_allowed:
            raise ProviderSpecError(f"{pid}: read_only_tools not in safe_tools: {not_allowed}")
        writers = sorted(
            t for t in self.read_only_tools if any(tok in t for tok in WRITE_NAME_TOKENS)
        )
        if writers:
            raise ProviderSpecError(f"{pid}: write-named tools in read_only_tools: {writers}")
        for tool, needs in self.preconditions.items():
            if tool not in self.safe_tools or any(n not in self.safe_tools for n in needs):
                raise ProviderSpecError(f"{pid}: precondition references unknown tool: {tool}")
        if not self.playbook.strip():
            raise ProviderSpecError(f"{pid}: playbook is empty")

    @property
    def is_runnable(self) -> bool:
        return self.status != "planned"

    @property
    def classified_tools(self) -> frozenset[str]:
        """Every tool name we have consciously decided on (allowed or forbidden)."""
        return frozenset(self.safe_tools) | self.forbidden_tools
