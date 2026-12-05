# Adding a provider

A provider is **data**: one file in `cartguard/providers/`. No change to the agent core.

## Before you write code: is there an official interface?

Use a platform's **official** remote MCP server. If it only offers browser tools, private APIs or
scraping, do not add it as an MCP provider. Mark it `planned` with the reason (see
`providers/blinkit.py`). Unofficial or reverse-engineered APIs are out of scope by design.

## Steps

1. **Get the real tool list.** Prefer the vendor's reference docs; confirm with a signed-in
   `cartguard doctor --mcp --provider <id>` (it lists tools the allowlist has not classified).
2. **Classify every tool** as *safe* or *forbidden*:
   - Safe = reads (search, addresses, cart) and cart preparation only.
   - Forbidden = anything that orders, pays, confirms, or edits the account or addresses; anything
     destructive (clear, delete); personal-data reads we do not need.
   - If unsure: forbid.
3. **Create `cartguard/providers/<id>.py`:**

   ```python
   from .base import ProviderSpec

   PLAYBOOK = """\
   IMPORTANT - HOW TO PREPARE A CART (<Platform>):
   1. ...
   """

   MYPLATFORM = ProviderSpec(
       id="myplatform",
       display_name="My Platform",
       status="experimental",  # "supported" only after live verification
       docs_url="https://...",
       verification="How you verified it, honestly, incl. what is NOT verified.",
       mcp_url="https://mcp.example.com/mcp",
       allowed_hosts=("mcp.example.com",),
       safe_tools=("search_products", "get_cart", "update_cart"),
       forbidden_tools=frozenset({"checkout", "confirm_order", "create_address"}),
       preconditions={"update_cart": ("get_cart",)},  # if a write overwrites state
       playbook=PLAYBOOK,
   )
   ```
4. **Register it** in `cartguard/providers/__init__.py` (the tuple, plus aliases if useful).
5. **Add it to the tests:** the snapshot sets in `tests/unit/test_providers_registry.py`
   (`EXPECTED_SAFE`, `MUST_FORBID`), a happy-path script and an "order tool" entry in
   `tests/integration/test_scenarios.py`.
6. `make check && make mutation`. All must pass.

## What validation gives you for free

`ProviderSpec` refuses to construct (so the app cannot start) if:

- the URL is not `https` or its host is not in `allowed_hosts`
- the allowlist is empty, has duplicates, or overlaps the forbidden list
- an allowlisted name contains a risky token: `create_`, `place_`, `confirm_`, `checkout`,
  `payment`, `pay_`, `wallet`, `upi`, `delete_`, `clear_`, `add_saved`, `update_user`, `update_drop`
- a precondition references a tool that is not allowlisted
- the playbook is empty

## Status labels

| Status | Requirement |
|---|---|
| `supported` | Tool list checked against the real server **and** the cart flow tested with a real login |
| `experimental` | Implemented from official documentation; say exactly what was not tested |
| `planned` | Refuses to run; must explain why and link the source |

## Read-only tools (comparison path)

`read_only_tools` is the subset of `safe_tools` that only *reads*: search, product details,
serviceability, cart view. The model-free comparison gateway can call nothing else. Rules, enforced
by `ProviderSpec` and tests: it must be a subset of `safe_tools`, and no name may contain `update_`,
`select_`, `set_`, `add_` or `remove_`. Search results are only parsed once the provider's real
responses have been inspected (see `cartguard/compare/zepto.py`); until then
`cartguard search` reports that the format is not verified instead of guessing.

## When the platform publishes no tool list (BigBasket)

Sign in, list the real tools, and classify every one. Do not infer names from other platforms.
A provider with unclassified tools stays `planned`.
