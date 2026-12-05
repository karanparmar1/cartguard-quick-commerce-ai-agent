"""Runtime guardrails built from a provider spec.

Defense in depth, outermost first:

1. ``McpToolset(tool_filter=allowlist)``: the model is only *shown* allowlisted tools.
2. ``ToolPolicy.callback``: a ``before_tool_callback`` that re-checks every call. It blocks
   anything outside the allowlist, enforces preconditions (for example "read the cart before
   replacing it"), and cuts off runaway loops with a per-turn call budget.
3. ``ProviderSpec`` validation (providers/base.py): refuses to load an unsafe provider.

Never add checkout, payment, order or account-editing tools to any provider allowlist.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .providers.base import ProviderSpec

logger = logging.getLogger(__name__)

DEFAULT_MAX_CALLS_PER_TURN = 20
# ``temp:`` keys live only for the current invocation (one user turn) and are isolated per session.
STATE_SEEN = "temp:cartguard_seen"
STATE_CALLS = "temp:cartguard_calls"


@dataclass(frozen=True)
class ToolPolicy:
    """What the agent may call on one provider, and under which conditions."""

    provider_id: str
    allowed: frozenset[str]
    forbidden: frozenset[str] = frozenset()
    preconditions: dict[str, tuple[str, ...]] = field(default_factory=dict)
    max_calls_per_turn: int = DEFAULT_MAX_CALLS_PER_TURN

    def __post_init__(self) -> None:
        overlap = self.allowed & self.forbidden
        if overlap:
            raise ValueError(f"Forbidden tools present in allowlist: {sorted(overlap)}")
        if not self.allowed:
            raise ValueError("Allowlist is empty")
        if self.max_calls_per_turn < 1:
            raise ValueError("max_calls_per_turn must be >= 1")

    @classmethod
    def from_spec(
        cls, spec: ProviderSpec, max_calls_per_turn: int = DEFAULT_MAX_CALLS_PER_TURN
    ) -> ToolPolicy:
        return cls(
            provider_id=spec.id,
            allowed=frozenset(spec.safe_tools),
            forbidden=spec.forbidden_tools,
            preconditions=dict(spec.preconditions),
            max_calls_per_turn=max_calls_per_turn,
        )

    def callback(self) -> Callable[[Any, dict[str, Any], Any], dict | None]:
        """Return an ADK ``before_tool_callback`` enforcing this policy.

        Returning a dict short-circuits the call (it becomes the tool result the model sees);
        returning ``None`` lets it proceed. Only tool names are logged, never arguments
        (they can contain addresses).
        """

        def before_tool_callback(tool: Any, args: dict[str, Any], tool_context: Any) -> dict | None:
            name = getattr(tool, "name", "")
            state = tool_context.state if tool_context is not None else {}

            calls = int(state.get(STATE_CALLS, 0)) + 1
            state[STATE_CALLS] = calls
            if calls > self.max_calls_per_turn:
                logger.warning("tool_call BLOCKED budget name=%s", name)
                return {
                    "error": (
                        f"Tool-call budget for this turn ({self.max_calls_per_turn}) is used up. "
                        "Stop calling tools and summarise what you did for the user."
                    )
                }

            if name not in self.allowed:
                logger.warning("tool_call BLOCKED not_allowed name=%s", name)
                return {
                    "error": (
                        f"Tool '{name}' is not permitted. This agent can only prepare a "
                        "cart; it can never place orders or handle payment."
                    )
                }

            seen = list(state.get(STATE_SEEN, []))
            missing = [r for r in self.preconditions.get(name, ()) if r not in seen]
            if missing:
                logger.warning("tool_call BLOCKED precondition name=%s", name)
                return {
                    "error": (
                        f"Call {', '.join(missing)} first in this turn before '{name}'. "
                        "This keeps the cart from being overwritten with stale data."
                    )
                }

            state[STATE_SEEN] = [*seen, name]
            logger.info("tool_call allowed name=%s", name)
            return None

        return before_tool_callback
