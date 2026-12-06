"""ToolPolicy callback: allow/forbid, preconditions, budget. No network."""

from types import SimpleNamespace

import pytest

from cartguard.guardrails import (
    STATE_CALLS,
    STATE_SEEN,
    STATE_SNAPSHOT_ID,
    ToolPolicy,
)
from cartguard.providers import get_provider, list_providers

RUNNABLE = [p for p in list_providers() if p.is_runnable]


def tool(name: str) -> SimpleNamespace:
    return SimpleNamespace(name=name)


def ctx() -> SimpleNamespace:
    return SimpleNamespace(state={})


def policy(spec_id="zepto", **kw) -> ToolPolicy:
    return ToolPolicy.from_spec(get_provider(spec_id), **kw)


def test_zepto_update_cart_requires_view_cart_first():
    cb = policy("zepto").callback()
    c = ctx()
    assert cb(tool("update_cart"), {"cartItems": []}, c) is not None
    assert cb(tool("view_cart"), {}, c) is None


@pytest.mark.parametrize("spec", RUNNABLE, ids=lambda s: s.id)
def test_callback_allows_every_safe_tool_when_preconditions_met(spec):
    cb = ToolPolicy.from_spec(spec, max_calls_per_turn=100).callback()
    c = ctx()
    for name in spec.safe_tools:
        if name in spec.preconditions or name == "update_cart":
            continue
        assert cb(tool(name), {}, c) is None
    for name in spec.preconditions:
        if name == "update_cart":
            continue
        assert cb(tool(name), {}, c) is None


@pytest.mark.parametrize("spec", RUNNABLE, ids=lambda s: s.id)
def test_callback_blocks_every_forbidden_tool(spec):
    cb = ToolPolicy.from_spec(spec, max_calls_per_turn=1000).callback()
    for name in sorted(spec.forbidden_tools):
        result = cb(tool(name), {"x": 1}, ctx())
        assert result is not None
        assert name in result["error"]


def test_callback_blocks_unknown_tools_and_nameless_objects():
    cb = policy().callback()
    assert cb(tool("brand_new_tool"), {}, ctx()) is not None
    assert cb(SimpleNamespace(), {}, ctx()) is not None


def test_precondition_must_be_met_in_the_same_turn():
    cb = policy("swiggy_instamart").callback()
    c = ctx()
    blocked = cb(tool("update_cart"), {}, c)
    assert blocked is not None and "get_cart" in blocked["error"]
    assert cb(tool("get_cart"), {}, c) is None
    blocked = cb(tool("update_cart"), {"items": []}, c)
    assert blocked is not None and "snapshot" in blocked["error"].lower()
    # a fresh turn (new temp state) must read the cart again
    assert cb(tool("update_cart"), {"items": []}, ctx()) is not None


def test_update_cart_requires_enabled_flag_and_valid_args():
    cb = policy("swiggy_instamart", cart_writes_enabled=True).callback()
    c = ctx()
    assert cb(tool("get_cart"), {}, c) is None
    c.state[STATE_SNAPSHOT_ID] = "20260101T000000Z-deadbeef"
    blocked = cb(tool("update_cart"), {"items": [{"spinId": "x", "skuId": "y", "quantity": 1}]}, c)
    assert blocked is not None and "refusing" in blocked["error"].lower()
    good = {
        "items": [{"spinId": "spin_ab12", "skuId": "sku_cd34", "quantity": 1}],
        "selectedAddressId": "home12",
    }
    assert cb(tool("update_cart"), good, c) is None


def test_update_cart_without_snapshot_id_is_blocked_even_after_get_cart():
    cb = policy("swiggy_instamart", cart_writes_enabled=True).callback()
    c = ctx()
    assert cb(tool("get_cart"), {}, c) is None
    blocked = cb(tool("update_cart"), {"items": []}, c)
    assert blocked is not None and "snapshot" in blocked["error"].lower()


def test_cart_writes_disabled_by_default():
    cb = policy("swiggy_instamart").callback()
    c = ctx()
    c.state[STATE_SNAPSHOT_ID] = "snap"
    c.state[STATE_SEEN] = ["get_cart"]
    blocked = cb(tool("update_cart"), {"items": []}, c)
    assert blocked is not None and "disabled" in blocked["error"].lower()


def test_blocked_calls_are_not_recorded_as_seen():
    cb = policy().callback()
    c = ctx()
    cb(tool("create_order"), {}, c)
    assert "create_order" not in c.state.get(STATE_SEEN, [])


def test_budget_cuts_off_loops_and_counts_blocked_attempts():
    cb = policy(max_calls_per_turn=3).callback()
    c = ctx()
    assert cb(tool("view_cart"), {}, c) is None
    assert cb(tool("create_order"), {}, c) is not None  # blocked but counted
    assert cb(tool("view_cart"), {}, c) is None
    over = cb(tool("view_cart"), {}, c)
    assert over is not None and "budget" in over["error"]
    assert c.state[STATE_CALLS] == 4


def test_state_is_not_shared_between_contexts():
    cb = policy(max_calls_per_turn=1).callback()
    assert cb(tool("view_cart"), {}, ctx()) is None
    assert cb(tool("view_cart"), {}, ctx()) is None


def test_arguments_are_never_logged(caplog):
    caplog.set_level("INFO")
    cb = policy().callback()
    cb(tool("update_cart"), {"address": "221B Baker Street"}, ctx())
    cb(tool("create_order"), {"address": "221B Baker Street"}, ctx())
    assert "221B" not in caplog.text


def test_policy_construction_rejects_unsafe_input():
    with pytest.raises(ValueError, match="Forbidden"):
        ToolPolicy("p", allowed=frozenset({"checkout"}), forbidden=frozenset({"checkout"}))
    with pytest.raises(ValueError, match="empty"):
        ToolPolicy("p", allowed=frozenset())
    with pytest.raises(ValueError, match="max_calls"):
        ToolPolicy("p", allowed=frozenset({"view_cart"}), max_calls_per_turn=0)
