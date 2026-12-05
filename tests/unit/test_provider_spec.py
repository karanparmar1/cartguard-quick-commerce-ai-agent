"""ProviderSpec validation: an unsafe provider must be impossible to construct."""

import pytest

from cartguard.providers.base import ProviderSpec, ProviderSpecError


def make(**overrides):
    base = {
        "id": "demo",
        "display_name": "Demo",
        "status": "supported",
        "docs_url": "https://example.com",
        "verification": "test",
        "mcp_url": "https://mcp.example.com/mcp",
        "allowed_hosts": ("mcp.example.com",),
        "safe_tools": ("search_products", "view_cart", "update_cart"),
        "forbidden_tools": frozenset({"checkout"}),
        "playbook": "STEPS",
    }
    base.update(overrides)
    return ProviderSpec(**base)


def test_valid_spec_builds():
    spec = make()
    assert spec.is_runnable
    assert spec.classified_tools == {"search_products", "view_cart", "update_cart", "checkout"}


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"id": "Bad Id"}, "invalid provider id"),
        ({"id": ""}, "invalid provider id"),
        ({"mcp_url": "http://mcp.example.com/mcp"}, "https"),
        ({"mcp_url": ""}, "https"),
        ({"mcp_url": "https://evil.example.org/mcp"}, "allowed_hosts"),
        ({"safe_tools": ()}, "empty"),
        ({"safe_tools": ("view_cart", "view_cart")}, "duplicate"),
        ({"safe_tools": ("view_cart", "checkout")}, "forbidden"),
        ({"playbook": "  "}, "playbook"),
        ({"preconditions": {"update_cart": ("ghost_tool",)}}, "precondition"),
        ({"preconditions": {"ghost": ("view_cart",)}}, "precondition"),
    ],
)
def test_unsafe_or_malformed_specs_are_rejected(overrides, match):
    with pytest.raises(ProviderSpecError, match=match):
        make(**overrides)


@pytest.mark.parametrize(
    "risky",
    [
        "create_order",
        "place_order",
        "confirm_order",
        "checkout",
        "get_payment_options",
        "pay_now",
        "use_wallet",
        "upi_collect",
        "delete_address",
        "clear_cart",
        "add_saved_address",
        "update_user_name",
        "update_drop_zone",
    ],
)
def test_risky_names_cannot_be_allowlisted_even_if_nobody_listed_them_as_forbidden(risky):
    """Defense against a NEW dangerous tool that was never added to forbidden_tools."""
    with pytest.raises(ProviderSpecError, match="risky"):
        make(safe_tools=("view_cart", risky), forbidden_tools=frozenset())


def test_planned_provider_rules():
    ok = ProviderSpec(
        id="later",
        display_name="Later",
        status="planned",
        docs_url="https://example.com",
        verification="n/a",
        unsupported_reason="no MCP yet",
    )
    assert not ok.is_runnable
    with pytest.raises(ProviderSpecError, match="unsupported_reason"):
        ProviderSpec(id="x", display_name="X", status="planned", docs_url="u", verification="v")
    with pytest.raises(ProviderSpecError, match="must not expose"):
        ProviderSpec(
            id="x",
            display_name="X",
            status="planned",
            docs_url="u",
            verification="v",
            unsupported_reason="r",
            safe_tools=("view_cart",),
        )


@pytest.mark.parametrize(
    "writer", ["update_cart", "select_store", "set_address", "add_item", "remove_item"]
)
def test_read_only_tools_cannot_include_a_writing_tool(writer):
    with pytest.raises(ProviderSpecError, match="write-named"):
        make(
            safe_tools=("search_products", "view_cart", writer),
            read_only_tools=("search_products", writer),
        )


def test_read_only_tools_must_be_allowlisted_first():
    with pytest.raises(ProviderSpecError, match="not in safe_tools"):
        make(read_only_tools=("search_products", "get_everything"))


def test_planned_provider_cannot_declare_read_only_tools():
    with pytest.raises(ProviderSpecError, match="must not expose"):
        ProviderSpec(
            id="x",
            display_name="X",
            status="planned",
            docs_url="u",
            verification="v",
            unsupported_reason="r",
            read_only_tools=("search_products",),
        )


def test_valid_read_only_subset_builds():
    assert make(read_only_tools=("search_products", "view_cart")).read_only_tools == (
        "search_products",
        "view_cart",
    )
