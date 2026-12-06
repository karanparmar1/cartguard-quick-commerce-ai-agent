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

from .cart.journal import Journal
from .cart.models import CartWriteError
from .cart.parse import parse_cart_response
from .cart.validate import validate_update_cart_args
from .providers.base import ProviderSpec

logger = logging.getLogger(__name__)

DEFAULT_MAX_CALLS_PER_TURN = 20
# ``temp:`` keys live only for the current invocation (one user turn) and are isolated per session.
STATE_SEEN = "temp:cartguard_seen"
STATE_CALLS = "temp:cartguard_calls"
STATE_SNAPSHOT_ID = "temp:cartguard_snapshot_id"
_CART_READ_TOOLS = frozenset({"get_cart", "view_cart"})
_UPDATE_CART = "update_cart"


@dataclass(frozen=True)
class ToolPolicy:
    """What the agent may call on one provider, and under which conditions."""

    provider_id: str
    allowed: frozenset[str]
    forbidden: frozenset[str] = frozenset()
    preconditions: dict[str, tuple[str, ...]] = field(default_factory=dict)
    max_calls_per_turn: int = DEFAULT_MAX_CALLS_PER_TURN
    cart_writes_enabled: bool = False
    journal: Journal | None = None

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
        cls,
        spec: ProviderSpec,
        max_calls_per_turn: int = DEFAULT_MAX_CALLS_PER_TURN,
        *,
        cart_writes_enabled: bool = False,
        journal: Journal | None = None,
    ) -> ToolPolicy:
        return cls(
            provider_id=spec.id,
            allowed=frozenset(spec.safe_tools),
            forbidden=spec.forbidden_tools,
            preconditions=dict(spec.preconditions),
            max_calls_per_turn=max_calls_per_turn,
            cart_writes_enabled=cart_writes_enabled,
            journal=journal,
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

            if name == _UPDATE_CART:
                blocked = self._guard_cart_write(args, state)
                if blocked is not None:
                    logger.warning("tool_call BLOCKED cart_write name=%s", name)
                    return blocked

            state[STATE_SEEN] = [*seen, name]
            logger.info("tool_call allowed name=%s", name)
            return None

        return before_tool_callback

    def _guard_cart_write(
        self, args: dict[str, Any], state: dict[str, Any]
    ) -> dict[str, Any] | None:
        if not self.cart_writes_enabled:
            return {
                "error": (
                    "Cart writes are disabled for this agent (agent.cart_writes_enabled = false). "
                    "Use `cartguard cart snapshot` and `cartguard cart restore` for controlled "
                    "restore, or enable cart writes in cartguard.toml after reviewing the diff."
                )
            }
        if not state.get(STATE_SNAPSHOT_ID):
            return {
                "error": (
                    "No crash-safe snapshot exists for this turn. Call get_cart (or view_cart on "
                    "Zepto) first so the cart can be restored if something goes wrong."
                )
            }
        try:
            validate_update_cart_args(self.provider_id, args)
        except CartWriteError as exc:
            return {"error": f"Refusing unsafe cart write: {exc}"}
        return None

    def after_callback(self) -> Callable[[Any, dict[str, Any], Any, dict[str, Any]], dict | None]:
        """Journal cart reads; never logs arguments or response bodies."""

        journal = self.journal or Journal()

        def after_tool_callback(
            tool: Any,
            args: dict[str, Any],
            tool_context: Any,
            tool_response: dict[str, Any],
        ) -> dict | None:
            name = getattr(tool, "name", "")
            if name not in _CART_READ_TOOLS or tool_response.get("isError"):
                return None
            state = tool_context.state if tool_context is not None else {}
            try:
                body = tool_response.get("structuredContent")
                if not isinstance(body, dict):
                    body = tool_response
                snap = parse_cart_response(self.provider_id, body)
                record = journal.save(snap, source_tool=name)
            except CartWriteError:
                logger.warning("cart_snapshot skipped name=%s", name)
                return None
            state[STATE_SNAPSHOT_ID] = record.id
            logger.info("cart_snapshot saved id=%s", record.id)
            return None

        return after_tool_callback
