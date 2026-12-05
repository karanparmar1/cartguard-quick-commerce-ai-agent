"""The model-free read path, against a fake platform that exposes EVERY tool it could.

What matters is what reaches the platform: only read-only tools, and nothing else, ever.
"""

import asyncio

import pytest
from conftest import EXTRA_UNREVIEWED_TOOL, open_gateway

from cartguard.compare import AdapterUnavailable, GatewayError, ReadOnlyViolation
from cartguard.config import Settings
from cartguard.providers import ProviderUnavailableError, get_provider

PRODUCTS = [
    {
        "productVariantId": "v-big",
        "storeProductId": "s-big",
        "name": "Amul Taaza Toned Milk Tetra Pack",
        "price": 8000,
        "mrp": 8000,
        "packSize": "1 pack (1 L)",
        "availableQuantity": 9,
        "isAd": False,
    },
    {
        "productVariantId": "v-small",
        "storeProductId": "s-small",
        "name": "Amul Taaza Toned Milk Tetra Pack",
        "price": 1800,
        "mrp": 1800,
        "packSize": "1 pack (200 ml)",
        "availableQuantity": 4,
        "isAd": True,
    },
]


def run(coro):
    return asyncio.run(coro)


def every_non_read_only_tool(pid):
    spec = get_provider(pid)
    names = set(spec.safe_tools) | set(spec.forbidden_tools) | {EXTRA_UNREVIEWED_TOOL}
    return sorted(names - set(spec.read_only_tools))


def test_search_goes_through_the_platform_and_returns_exact_offers(tmp_path):
    async def scenario():
        async with open_gateway("zepto", tmp_path, products=PRODUCTS) as (gateway, server_calls):
            result = await gateway.search("amul taaza milk")
            assert server_calls() == ["search_products"]
            assert [o.product_id for o in result.offers] == ["v-big", "v-small"]
            assert result.offers[0].price_paise == 8000 and result.offers[1].sponsored
            assert result.skipped == 0

    run(scenario())


@pytest.mark.parametrize("pid", ["zepto", "swiggy_instamart"])
def test_only_read_only_tools_are_even_offered(pid, tmp_path):
    async def scenario():
        async with open_gateway(pid, tmp_path) as (gateway, _):
            offered = {t.name for t in await gateway._toolset.get_tools()}
            assert offered == set(get_provider(pid).read_only_tools)

    run(scenario())


@pytest.mark.parametrize("pid", ["zepto", "swiggy_instamart"])
def test_no_write_forbidden_or_new_tool_can_be_called_and_none_reach_the_platform(pid, tmp_path):
    attempts = every_non_read_only_tool(pid)
    assert "update_cart" in attempts and EXTRA_UNREVIEWED_TOOL in attempts

    async def scenario():
        async with open_gateway(pid, tmp_path, max_calls=500) as (gateway, server_calls):
            for tool in attempts:
                with pytest.raises(ReadOnlyViolation):
                    await gateway.call(tool, {"anything": 1})
            assert server_calls() == []

    run(scenario())


def test_a_read_only_tool_the_server_does_not_offer_is_a_clear_error(tmp_path):
    async def scenario():
        async with open_gateway("zepto", tmp_path) as (gateway, _):
            gateway._tools = {}  # as if the server dropped it
            with pytest.raises(GatewayError, match="not offered"):
                await gateway.call("view_cart")

    run(scenario())


def test_call_budget_stops_runaway_use(tmp_path):
    async def scenario():
        async with open_gateway("zepto", tmp_path, max_calls=2) as (gateway, server_calls):
            await gateway.call("view_cart")
            await gateway.call("view_cart")
            with pytest.raises(GatewayError, match="budget"):
                await gateway.call("view_cart")
            assert server_calls() == ["view_cart", "view_cart"]

    run(scenario())


def test_instamart_search_refuses_until_its_response_format_is_verified(tmp_path):
    async def scenario():
        async with open_gateway("swiggy_instamart", tmp_path) as (gateway, server_calls):
            with pytest.raises(AdapterUnavailable, match="not verified"):
                await gateway.search("milk")
            assert server_calls() == []  # it did not even try to guess

    run(scenario())


@pytest.mark.parametrize("pid", ["blinkit", "bigbasket"])
def test_planned_providers_cannot_open_a_gateway(pid):
    from cartguard.compare import ReadOnlyGateway

    with pytest.raises(ProviderUnavailableError):
        ReadOnlyGateway(Settings(provider=pid))
