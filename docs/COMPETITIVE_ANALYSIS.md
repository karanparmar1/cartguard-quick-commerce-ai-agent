# Competitive analysis

Researched 2026-12-05 from public pages, public docs and public open-source code. We did not run
any of these tools, and we did not reverse-engineer any app, APK or private API. Every statement is
tagged:

- **[source]** read in the tool's own code or docs
- **[claim]** the author's own statement, not independently checked
- **[inference]** our reading of the evidence

## 1. The field

| Tool | Type | Platforms | Fees / true total | How it gets data |
|------|------|-----------|-------------------|------------------|
| [Axe](https://github.com/abhishekashokchauhan/axe) (Apache 2.0, Python, macOS) | Local CLI | Zepto, Instamart | **Yes**, live bills [source] | Official MCP, user's own login [source] |
| [Bachat Bhai](https://github.com/amishah1998/bachat-bhai) (MIT) | Prompt/skill pack for Claude, Cursor, etc. (repo is markdown and shell, no program) | Zepto, Instamart (+ Blinkit, Flipkart Minutes via a browser tool) | Yes, by instruction to the model [source] | Official MCP + Playwright browser tool |
| [ek-daam](https://github.com/Prajwalsrinvas/ek-daam) (MIT, hackathon) | Web app | Zepto, Blinkit, Instamart | Shelf prices | Bright Data scraper collectors (third-party scraping) |
| [krabhi4/compare-quick-commerce-prices](https://github.com/krabhi4/compare-quick-commerce-prices) | Web app, Docker | Blinkit, Zepto, Instamart, Flipkart Minutes, BB Now | Shelf prices, price history, alerts | "Public web APIs" and headless Chromium for Zepto/Instamart [source] |
| [Hardik500/quick-commerce-mcp](https://github.com/Hardik500/quick-commerce-mcp) (MIT) | MCP server | Blinkit, Zepto, Instamart | Itemised bill | Browser automation; includes checkout tools [source]. Its own README says Instamart was not re-verified. |
| [Savr](https://github.com/loco0011/savr) | Mobile app | Many | Estimates | Hidden WebView reading each platform's page JSON [source] |
| [Cartel](https://github.com/neural-agi/Cartel-Smart-Cart-Optimizer) | Research / plan | Many | Models fees, offers, coupons | Not built from what we read |
| [DotBuy](https://dotbuy.app/), [Smartprix tool](https://www.smartprix.com/bytes/smartprixs-new-tool-finally-lets-you-price-compare-blinkit-zepto-and-instamart-before-you-order/), [QuickCompare](https://quickcompare.in/), [Comparify](https://play.google.com/store/apps/details?id=com.akshat.comparify&hl=en_IN) | Hosted sites and apps | 6 to 9 platforms | Say they include fees and coupons [claim] | Not disclosed |
| [Mindcase](https://mindcase.co/skills.md) | Paid data API ($0.001 per product) | Blinkit, Zepto, Instamart | Shelf price, MRP, stock, rating | Not disclosed |

**The closest competitor is Axe.** It has the same idea as CartGuard (official MCP, own login, local,
never orders). It is ahead of us on true totals and list splitting. The hosted aggregators and the
scrapers are a different category: they use unofficial access, which our rules forbid.

## 2. Axe, analysed from its source

What it does [source: `grocer/` modules and README]:

1. **List in, split out.** A text list of up to 50 lines. It finds the cheapest *split* across apps,
   not only the cheapest single cart. The optimiser tries every split (2^n, exact) up to 2^15, then
   local search.
2. **Pack handling in code.** Exact size, else identical packs that add up (2 x 500 g for 1 kg),
   else best value between 0.75x and 2x of the size asked.
3. **A model chooses which listing is the item** (Claude through the user's Claude Code login);
   code chooses the pack.
4. **True totals by fill, read, restore.** It snapshots the cart, writes the basket, reads the bill,
   and restores the cart in a `finally` block. It quotes the full basket per app first, then only
   the baskets in the winning plan, and repeats until the winner is made of live bills.
5. **Guarded MCP session.** A tool is allowed only if its name starts with a read verb and has no write
   verb, and the server's `readOnlyHint` does not say otherwise. Cart tools are allowed by an
   explicit list. Everything else is refused.
6. **Rate limits.** At most 4 requests in flight per app; retries on "too many requests".

How it reads bills, which answers questions we could not settle without touching your cart:

| Platform | Mechanism [source] | Shape |
|----------|--------------------|-------|
| Instamart | `update_cart` (replaces the whole cart), then `get_cart` | `billBreakdown.lineItems[{label, value}]` and `toPay.value`. **Swiggy's own docs list this shape** ([get_cart](https://mcp.swiggy.com/builders/docs/reference/instamart/get_cart.md)); `update_cart` returns the same cart. |
| Zepto | `update_cart` with `replaceCart`, then **`create_order` with `confirmOrder: false`** as an order *preview* | `{isPreview, toPay, toPayAmount, deliveryFee, packagingFee, ...}` in paise. Item prices are often null, so fees are computed as to-pay minus items. |

Zepto details worth keeping [source]: `select_saved_address(addressId)` pins the session to that
address's dark store (this is the location control we lacked); `search_products(query)` has no brand
field; there is no clear-cart tool (set quantity to 0); `view_cart` lists `productVariantId`,
`storeProductId`, `quantity`.

Claims we cannot verify: the author's audit (28 Sep 2026, Ahmedabad) that Smartprix, QuickCompare and
Comparify were 67% to 83% accurate, missed Zepto or Instamart listings, and showed wrong stock
[claim; evidence file `price-audit.html` not reviewed]. The author also says the MCP carts are not
the carts shown in the phone apps [claim; needs our own check].

Weaknesses we can see in the code [inference]:

- **`update_cart` accepts any arguments** (`lambda a: True`). A bad payload goes straight to a real cart.
- **Restore runs in `finally`.** A hard kill mid-quote leaves a replaced cart with no recovery path.
- **Money is float rupees**, summed in Python floats.
- **Zepto fees depend on an order tool.** The guard hard-checks `confirmOrder is False`, but the same
  tool places a real cash-on-delivery order when it is true. One code mistake is a real order.
- Two platforms only, macOS only, no UI, no confirmation step before cart writes, no provenance
  on results. We saw no mutation tests in the repository tree.

## 3. Other things learned

- **ek-daam** has the model-assist design we planned: a *separate, labelled* layer of
  model-suggested matches, where the model returns only product ids and every suggestion is
  re-checked by deterministic rules (same brand and pack, different shops, no id used twice);
  rule-based groups are labelled "close", never "exact".
- **Bachat Bhai** keeps its safety in prose ("never orders without your yes"). That is an
  instruction to a model, not a block in code, and it includes ordering flows. Useful ideas: a
  not-found rule (a result counts only if it contains the main item word and the brand named),
  ask for brand choice once for vague items, flag time-based fees, add a timestamp to every
  comparison, never replace a cart that is mid-checkout, Zepto `search_multiple_products` takes at
  most 5 queries.
- **Swiggy's access terms** ([page](https://mcp.swiggy.com/builders/access/)). Local building on
  `localhost` needs no approval; serving other users needs an application and review. Listed as
  not allowed: aggregation layers that hide Swiggy's brand or confuse users, misrepresenting prices
  or availability, scraping beyond the APIs, "competitive intelligence or benchmarking", bypassing
  rate limits. Zero tolerance: deceptive UX or misattributing where data comes from, reverse
  engineering MCP internals. Axe's author says the Zepto and Swiggy terms do not let him run a
  hosted service [claim]. **Treat hosted multi-user use (D12) as blocked until the terms are
  checked.** Whether a personal local comparison counts as "benchmarking" is a legal question we
  cannot answer; we read it as targeting competitors, not a user checking their own prices.

## 4. Where CartGuard stands

| Capability | CartGuard today | Axe | Bachat Bhai | Hosted / scrapers |
|------------|-----------------|-----|-------------|-------------------|
| Official MCP only | Yes | Yes | Partly (browser for 2 apps) | No |
| No-order guarantee enforced in code | **Yes**: per-app allowlists, tool policy, 22 mutation checks | Yes (name rules + explicit list, one order tool as preview) | No (prompt only) | n/a |
| Exact money (integer paise) | **Yes** | Float rupees | n/a | Unknown |
| Per-unit price + pack honesty | Yes, with cross-check against the platform's own unit price | Yes (pack combining) | Yes | Some |
| Same-product matching | Strict rules only (low recall) | Model picks | Rules in prompt | Name matching |
| Location control | Instamart yes; Zepto no | Both | Both | By pincode |
| **True totals with fees** | **No** | **Yes** | Yes | Claimed |
| List input and split across apps | No | **Yes** | Yes | Rare |
| UI | CLI, ADK Web | CLI | Chat | Web, app |
| Provenance (app, time, address) on numbers | Planned | Timestamp in report | Timestamp | Rare |

## 5. What the evolved CartGuard should be

Adopt what is proven, keep our safety edge, and do not copy what breaks our rules.

**Adopt**
1. True totals through fill, read, restore (Instamart first, where the bill shape is documented).
2. List input, pack combining, and an exact split optimiser over live bills.
3. Zepto `select_saved_address` as a session-context step with a visible address label.
4. Bachat Bhai's not-found rule, brand questions asked once, time-based fee flags, timestamps.
5. ek-daam's model layer: model proposes ids only; code verifies; shown separately.

**Do better**
1. **Validate every cart write**: only ids from the latest search, quantity within the platform's
   limit, size capped, address id from the verified list.
2. **Crash-safe restore**: save the snapshot to a local journal before writing; `cartguard restore`
   recovers after a kill; verify the cart matches the snapshot afterwards.
3. **Confirm before writing** a real cart (D1), show the diff, and restore on request.
4. **Provenance on every number**: platform, tool, time, address label.
5. **Integer paise end to end**; refuse to total a bill we cannot fully read (say "incomplete").
6. **Free-model chain** (Gemini first, then another free model) behind the same deterministic checks.
7. Keep mutation tests and add real-basket evals (D8).

**Do not**
- Use scraping, browser automation of the apps, or any unofficial endpoint.
- Put an order tool in any allowlist without an explicit decision (see the open decision below).
- Let a model produce a number the user relies on.
- Run hosted for other people before the terms are cleared.

## 6. Open decisions

1. **Zepto fees need an order tool.** Per Axe's source, the only fee source is
   `create_order(confirmOrder: false)`. `AGENTS.md` forbids order tools in `safe_tools`. Options:
   (a) a separate preview-only component that accepts only `confirmOrder` literally `false` plus an
   address id, with its own mutation checks, and an amended `AGENTS.md`; (b) keep Zepto at "item
   prices only" and give true totals for Instamart only.
2. **Approve cart writes against your real carts** (snapshot, confirm, restore), starting with an
   Instamart probe on an empty cart to confirm that MCP carts are separate from the phone app.
