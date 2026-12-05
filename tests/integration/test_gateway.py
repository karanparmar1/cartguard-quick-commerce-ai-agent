"""The model-free read path, against a fake platform that exposes EVERY tool it could.

What matters is what reaches the platform: only read-only tools, and nothing else, ever.
"""

import asyncio

import pytest
from conftest import EXTRA_UNREVIEWED_TOOL, open_gateway

from cartguard.compare import (
    AdapterUnavailable,
    GatewayError,
    NeedsAddressChoice,
    ReadOnlyViolation,
)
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


def test_zepto_has_no_address_to_choose(tmp_path):
    async def scenario():
        async with open_gateway("zepto", tmp_path) as (gateway, server_calls):
            with pytest.raises(AdapterUnavailable, match="delivery location"):
                await gateway.addresses()
            assert server_calls() == []

    run(scenario())


IM_PRODUCTS = {
    "products": [
        {
            "displayName": "Amul Taaza Milk 1 Ltr",
            "brand": "Amul",
            "inStock": True,
            "isAvail": True,
            "isPromoted": False,
            "variations": [
                {
                    "spinId": "spin-1",
                    "skuId": "sku-1",
                    "quantityDescription": "1 ltr",
                    "displayName": "Amul Taaza Milk 1 Ltr",
                    "price": {"mrp": 59, "offerPrice": 58, "unitLevelPrice": "5.8/100 ml"},
                    "isInStockAndAvailable": True,
                    "variantInStock": True,
                    "maxQuantity": 6,
                    "sla": {"value": "7", "unit": "MINS"},
                }
            ],
        }
    ]
}


def im_addresses(*tags, default=None, clarify=False):
    return {
        "addresses": [
            {
                "id": f"id-{tag.lower()}-0000",
                "addressLine": f"{tag} street",
                "phoneNumber": "9876543210",
                "addressCategory": "HOME",
                "addressTag": tag,
            }
            for tag in tags
        ],
        "pagination": {"hasMore": False},
        "resolution": {"defaultAddressId": default, "needsUserClarification": clarify},
    }


def im_structured(addresses):
    return {"get_addresses": addresses, "search_products": IM_PRODUCTS}


def test_instamart_search_uses_the_default_address_when_the_platform_is_sure(tmp_path):
    book = im_addresses("Home", "Work", default="id-work-0000")

    async def scenario():
        async with open_gateway("swiggy_instamart", tmp_path, structured=im_structured(book)) as (
            gateway,
            server_calls,
        ):
            result = await gateway.search("milk")
            assert server_calls() == ["get_addresses", "search_products"]
            sent = server_calls.entries()[1]
            assert sent["addressId"] == "id-work-0000" and sent["query"] == "milk"
            (offer,) = result.offers
            assert offer.price_paise == 5800 and offer.unit_price_agrees is True

    run(scenario())


def test_instamart_never_guesses_between_addresses(tmp_path):
    book = im_addresses("Home", "Work", default="id-home-0000", clarify=True)

    async def scenario():
        async with open_gateway("swiggy_instamart", tmp_path, structured=im_structured(book)) as (
            gateway,
            server_calls,
        ):
            with pytest.raises(NeedsAddressChoice) as exc:
                await gateway.search("milk")
            assert [a.tag for a in exc.value.candidates] == ["Home", "Work"]
            assert "9876543210" not in repr(exc.value.candidates)  # phone never leaves the parser
            assert server_calls() == ["get_addresses"]  # it did not search anywhere

    run(scenario())


@pytest.mark.parametrize(
    ("wanted", "expected"),
    [("work", "id-work-0000"), ("id-home", "id-home-0000"), ("ID-HOME-0000", "id-home-0000")],
)
def test_instamart_address_can_be_chosen_by_tag_or_id_prefix(tmp_path, wanted, expected):
    book = im_addresses("Home", "Work", clarify=True)

    async def scenario():
        async with open_gateway("swiggy_instamart", tmp_path, structured=im_structured(book)) as (
            gateway,
            server_calls,
        ):
            await gateway.search("milk", address=wanted)
            assert server_calls.entries()[1]["addressId"] == expected

    run(scenario())


@pytest.mark.parametrize("wanted", ["Other", "id", "id-"])
def test_an_unmatched_or_ambiguous_address_choice_asks_again(tmp_path, wanted):
    book = im_addresses("Home", "Work", clarify=True)

    async def scenario():
        async with open_gateway("swiggy_instamart", tmp_path, structured=im_structured(book)) as (
            gateway,
            server_calls,
        ):
            with pytest.raises(NeedsAddressChoice, match="exactly one"):
                await gateway.search("milk", address=wanted)
            assert "search_products" not in server_calls()

    run(scenario())


def test_instamart_with_a_single_address_uses_it_and_passes_location_hints(tmp_path):
    book = im_addresses("Home", clarify=True)

    async def scenario():
        async with open_gateway("swiggy_instamart", tmp_path, structured=im_structured(book)) as (
            gateway,
            server_calls,
        ):
            await gateway.search("milk", near=(12.97, 77.59))
            first, second = server_calls.entries()
            assert (first["latitude"], first["longitude"]) == (12.97, 77.59)
            assert second["addressId"] == "id-home-0000"

    run(scenario())


def test_instamart_with_no_saved_addresses_says_so(tmp_path):
    async def scenario():
        async with open_gateway(
            "swiggy_instamart", tmp_path, structured=im_structured(im_addresses())
        ) as (gateway, _):
            with pytest.raises(GatewayError, match="no saved addresses"):
                await gateway.search("milk")

    run(scenario())


@pytest.mark.parametrize("pid", ["blinkit", "bigbasket"])
def test_planned_providers_cannot_open_a_gateway(pid):
    from cartguard.compare import ReadOnlyGateway

    with pytest.raises(ProviderUnavailableError):
        ReadOnlyGateway(Settings(provider=pid))


def test_tools_with_ui_widgets_work_headless(tmp_path):
    """Regression: Instamart tools make ADK call tool_context.render_ui_widget; None crashed it."""
    seen = {}

    class WidgetTool:
        async def run_async(self, *, args, tool_context):
            tool_context.render_ui_widget(object())  # what ADK does for widget-enabled tools
            seen["context"] = tool_context
            return {"content": [], "isError": False}

    async def scenario():
        async with open_gateway("swiggy_instamart", tmp_path) as (gateway, _):
            gateway._tools = {"get_cart": WidgetTool()}
            assert (await gateway.call("get_cart"))["isError"] is False
            assert seen["context"].function_call_id

    run(scenario())
