"""Zepto: official remote MCP server."""

from .base import ProviderSpec

PLAYBOOK = """\
IMPORTANT - HOW TO PREPARE A CART:
1. Call get_past_order_items FIRST to learn preferred product names.
2. Resolve the user's location: use get_location_serviceability and/or
   list_saved_addresses, then select_saved_address or select_store so the
   cart is created at the right store. If the user says "my current location",
   prefer their saved address; if none exists, ask for a precise address or
   use the serviceability tool to find nearby stores.
3. Search the concrete products (use exact names from past orders when they
   match). For "1 litre of milk", pick a 1 L variant if available.
4. Call update_cart with the chosen product's IDs and quantity to add it.
5. Call view_cart to confirm, then tell the user what is in the cart.
"""

ZEPTO = ProviderSpec(
    id="zepto",
    display_name="Zepto",
    status="supported",
    docs_url="https://mcp.zepto.co.in/mcp",
    verification=(
        "Checked live on 2026-12-05 with `cartguard doctor --mcp`: 23 server tools, all 11 "
        "allowlisted tools present, 12 blocked. Lookups and refusals verified end to end."
    ),
    mcp_url="https://mcp.zepto.co.in/mcp",
    allowed_hosts=("mcp.zepto.co.in",),
    safe_tools=(
        # lookups / preference discovery
        "get_past_order_items",  # call FIRST: gives preferred product names
        "search_products",
        "search_multiple_products",
        "get_product_details",
        "get_location_serviceability",
        "list_saved_addresses",
        "list_order_history",
        # location / store selection (needed before cart ops)
        "select_store",
        "select_saved_address",
        # cart preparation (allowed; NOT an order)
        "view_cart",
        "update_cart",
    ),
    # Used by the comparison path (no LLM): lookups only, never selection or cart writes.
    read_only_tools=(
        "search_products",
        "search_multiple_products",
        "get_product_details",
        "get_location_serviceability",
        "list_saved_addresses",
        "view_cart",
    ),
    forbidden_tools=frozenset(
        {
            "create_order",
            "create_online_payment_order",
            "create_wallet_order",
            "create_upi_reserve_pay_order",
            "get_payment_methods",
            "check_payment_status",
            "update_drop_zone",
            "add_saved_address",
            "update_user_name",
            "zepto_shop",
            # Read-only but expose personal data; blocked until explicitly reviewed.
            "get_order_detail",
            "get_user_details",
        }
    ),
    preconditions={"update_cart": ("view_cart",)},
    playbook=PLAYBOOK,
)
