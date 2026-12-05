"""Swiggy Instamart: official remote MCP server (https://mcp.swiggy.com/builders/docs).

Tool classification follows Swiggy's own reference ("Behaviour: read-only / mutating").
Instamart's ``update_cart`` REPLACES THE ENTIRE CART, so it needs a fresh ``get_cart`` first.
"""

from .base import ProviderSpec

PLAYBOOK = """\
IMPORTANT - HOW TO PREPARE A CART (Swiggy Instamart):
1. Call get_addresses. If exactly one saved address exists, use it and tell the
   user which one. If several exist, show them and ask which to use BEFORE any
   other call. Never invent an addressId.
2. Call your_go_to_items with that addressId to learn what the user usually buys.
3. Call search_products with the query and the addressId. Results include
   variants (pack sizes). If several brands or sizes match and the user did not
   say which, ask. Use exactly the spinId and skuId of the chosen variant.
4. update_cart REPLACES THE ENTIRE CART. Always call get_cart first, then call
   update_cart with the COMPLETE list of items (existing items plus the new or
   changed ones) and selectedAddressId. Never send only the new item.
5. Call get_cart to confirm, then tell the user the items, quantities and the
   amount to pay. You cannot check out; do not offer to.
"""

SWIGGY_INSTAMART = ProviderSpec(
    id="swiggy_instamart",
    display_name="Swiggy Instamart",
    status="experimental",
    docs_url="https://mcp.swiggy.com/builders/docs/reference/instamart/",
    verification=(
        "Classified from Swiggy's official reference (16 documented tools) plus 1 tool found "
        "live on 2026-12-05 (add_gift_pack_to_cart, blocked). Verified live with a real login, "
        "READ-ONLY: addresses, search and cart view. NOT yet verified: cart writes and the bill "
        "of a non-empty cart, so the agent's cart editing stays experimental."
    ),
    mcp_url="https://mcp.swiggy.com/im",
    allowed_hosts=("mcp.swiggy.com",),
    safe_tools=(
        "get_addresses",  # read-only
        "your_go_to_items",  # read-only: frequently ordered items
        "search_products",  # read-only
        "get_cart",  # read-only
        "update_cart",  # mutating, cart only; replaces the entire cart
    ),
    # Used by the comparison path (no LLM): lookups only, never cart writes.
    read_only_tools=("get_addresses", "search_products", "get_cart"),
    forbidden_tools=frozenset(
        {
            "checkout",  # places and confirms an order
            "confirm_order",
            "get_payment_options",
            "check_payment_status",
            "create_address",
            "delete_address",
            "clear_cart",  # destructive; update_cart can already edit the cart
            "get_orders",  # order history (personal data, out of scope)
            "track_order",
            "get_delivery_status",
            "report_error",
            # Found on the live server 2026-12-05 (not in Swiggy's docs). The server chooses the
            # items, which a shopper cannot review first; not needed for comparison.
            "add_gift_pack_to_cart",
        }
    ),
    preconditions={"update_cart": ("get_cart",)},
    playbook=PLAYBOOK,
)
