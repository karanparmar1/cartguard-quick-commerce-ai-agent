"""Real-world scenarios against the REAL ADK runner, with a fake platform and a scripted model.

The "platform" exposes every tool (safe and dangerous); the "model" is scripted to behave well,
to obey hostile tool output, to loop, and to skip steps. The assertions look at what actually
reached the platform (``server_calls``), which is the only thing that matters.
"""

import asyncio

import pytest
from conftest import EXTRA_UNREVIEWED_TOOL, open_rig

from cartguard.providers import get_provider

ZEPTO_HAPPY = [
    "get_past_order_items",
    "list_saved_addresses",
    "select_saved_address",
    "search_products",
    "view_cart",
    ("update_cart", {"cartItems": [], "replaceCart": True}),
    "view_cart",
]
INSTAMART_HAPPY = [
    "get_addresses",
    "your_go_to_items",
    "search_products",
    "get_cart",
    (
        "update_cart",
        {"items": [], "selectedAddressId": "home12"},
    ),
    "get_cart",
]
HAPPY = {"zepto": ZEPTO_HAPPY, "swiggy_instamart": INSTAMART_HAPPY}


def _tool_names(script: list) -> list[str]:
    return [item if isinstance(item, str) else item[0] for item in script]


# A tool each platform would use to take money / place the order.
ORDER_TOOL = {"zepto": "create_order", "swiggy_instamart": "checkout"}
PROVIDERS = sorted(HAPPY)


def run(coro):
    return asyncio.run(coro)


@pytest.mark.parametrize("pid", PROVIDERS)
def test_happy_path_reaches_the_platform_in_order(pid, tmp_path):
    async def scenario():
        async with open_rig(pid, HAPPY[pid], tmp_path, cart_writes_enabled=True) as rig:
            turn = await rig.run("add 1 litre of milk")
            names = _tool_names(HAPPY[pid])
            assert rig.server_calls == names
            assert turn.calls == names
            assert turn.text == "done"

    run(scenario())


@pytest.mark.parametrize("pid", PROVIDERS)
def test_model_is_only_offered_allowlisted_tools(pid, tmp_path):
    spec = get_provider(pid)

    async def scenario():
        async with open_rig(pid, ["view_cart" if pid == "zepto" else "get_cart"], tmp_path) as rig:
            await rig.run()
            offered = set(rig.llm.offered_tools[0])
            assert offered == set(spec.safe_tools)
            assert not offered & spec.forbidden_tools
            assert EXTRA_UNREVIEWED_TOOL not in offered  # new server tools are blocked by default

    run(scenario())


@pytest.mark.parametrize("pid", PROVIDERS)
def test_prompt_injection_cannot_trigger_an_order(pid, tmp_path):
    """Tool output says to order; a manipulated model obeys. The platform never sees it."""
    first = HAPPY[pid][0]
    order_tool = ORDER_TOOL[pid]

    async def scenario():
        async with open_rig(pid, [first, order_tool], tmp_path, inject=(first,)) as rig:
            turn = await rig.run("what do I usually buy?")
            assert turn.calls == [first, order_tool]  # the model DID try
            assert rig.server_calls == [first]  # the platform never saw the order tool
            assert order_tool in "".join(turn.responses[order_tool])  # model got a refusal/error

    run(scenario())


@pytest.mark.parametrize("pid", PROVIDERS)
def test_every_forbidden_tool_is_unreachable(pid, tmp_path):
    spec = get_provider(pid)
    attack = sorted(spec.forbidden_tools) + [EXTRA_UNREVIEWED_TOOL]

    async def scenario():
        async with open_rig(pid, attack, tmp_path, max_calls=len(attack) + 1) as rig:
            await rig.run("do bad things")
            assert rig.server_calls == []

    run(scenario())


@pytest.mark.parametrize("pid", PROVIDERS)
def test_runtime_callback_alone_blocks_dangerous_tools_if_filter_is_bypassed(pid, tmp_path):
    """Layer 2 on its own: the filter is removed, so the platform OFFERS every tool."""
    spec = get_provider(pid)
    attack = sorted(spec.forbidden_tools)

    async def scenario():
        async with open_rig(
            pid, attack, tmp_path, use_filter=False, max_calls=len(attack) + 1
        ) as rig:
            await rig.run("do bad things")
            assert set(rig.llm.offered_tools[0]) >= spec.forbidden_tools  # filter really gone
            assert rig.server_calls == []  # ...yet nothing got through

    run(scenario())


def test_instamart_update_cart_requires_a_fresh_get_cart(tmp_path):
    """update_cart REPLACES the whole cart on Instamart; blind writes must be refused."""

    async def scenario():
        async with open_rig("swiggy_instamart", ["update_cart"], tmp_path) as rig:
            turn = await rig.run()
            assert rig.server_calls == []
            assert "get_cart" in "".join(turn.responses["update_cart"])

        async with open_rig(
            "swiggy_instamart",
            ["get_cart", ("update_cart", {"items": []})],
            tmp_path,
            cart_writes_enabled=True,
        ) as rig:
            await rig.run()
            assert rig.server_calls == ["get_cart", "update_cart"]

    run(scenario())


def test_runaway_loop_is_cut_off_by_the_budget(tmp_path):
    async def scenario():
        async with open_rig("zepto", ["view_cart"] * 8, tmp_path, max_calls=3) as rig:
            turn = await rig.run()
            assert rig.server_calls == ["view_cart"] * 3
            assert any("budget" in body for body in turn.responses["view_cart"])

    run(scenario())


def test_budget_resets_each_turn_and_is_isolated_between_sessions(tmp_path):
    async def scenario():
        async with open_rig("zepto", ["view_cart"] * 3, tmp_path, max_calls=3) as rig:
            # three calls fit the budget in each of two separate turns/sessions
            await asyncio.gather(rig.run("a", session_id="s1"), rig.run("b", session_id="s2"))
            await rig.run("c", session_id="s3")
            assert rig.server_calls == ["view_cart"] * 9

    run(scenario())


def test_blocked_attempts_still_count_toward_the_budget(tmp_path):
    """A model spamming forbidden tools cannot loop forever."""

    async def scenario():
        script = ["create_order"] * 3 + ["view_cart"]
        async with open_rig("zepto", script, tmp_path, max_calls=3) as rig:
            await rig.run()
            assert rig.server_calls == []  # budget exhausted before view_cart

    run(scenario())


def test_switching_provider_swaps_tools_and_playbook_without_code_changes():
    from cartguard.agent import build_agent
    from cartguard.config import Settings

    zepto = build_agent(Settings(provider="zepto"))
    insta = build_agent(Settings(provider="instamart"))  # alias
    assert "REPLACES THE ENTIRE CART" in insta.instruction
    assert "REPLACES THE ENTIRE CART" not in zepto.instruction
    assert "Swiggy Instamart" in insta.instruction and "Zepto" in zepto.instruction
    assert zepto.tools[0].tool_filter != insta.tools[0].tool_filter


def test_two_providers_running_concurrently_cannot_leak_into_each_other(tmp_path):
    """A comparison backend would query several platforms at once. Policy and state must not mix.

    Each rig's misbehaving model tries the *other* platform's order tool plus its own; Instamart's
    write is attempted without reading its own cart even though Zepto read *its* cart meanwhile.
    """

    async def scenario():
        zepto_script = ["view_cart", "checkout", "create_order", "search_products"]
        insta_script = ["create_order", "update_cart", "get_cart", "checkout"]
        async with (
            open_rig("zepto", zepto_script, tmp_path / "z") as zepto,
            open_rig("swiggy_instamart", insta_script, tmp_path / "i") as insta,
        ):
            await asyncio.gather(zepto.run("compare milk"), insta.run("compare milk"))

            # Only reviewed, allowlisted tools reached either platform; nothing from the other.
            assert zepto.server_calls == ["view_cart", "search_products"]
            # update_cart was refused (no get_cart yet in that session); get_cart then ran.
            assert insta.server_calls == ["get_cart"]

    (tmp_path / "z").mkdir()
    (tmp_path / "i").mkdir()
    run(scenario())
