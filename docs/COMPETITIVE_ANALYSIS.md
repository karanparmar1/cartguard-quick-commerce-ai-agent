# Competitive analysis

Checked on 2026-12-05 from the public pages only. We did not install or test these products. Where a
page does not say something (for example how the data is collected), this document says "not
disclosed" and does not guess. Marketing numbers are quoted as claims, not facts.

## What exists

| Product | What its own page says | How it gets data |
|---------|------------------------|------------------|
| [QuickCompare](https://quickcompare.in/) | Price, delivery time and stock of the same product on Blinkit, Zepto, Instamart, BigBasket, JioMart, DMart, Flipkart Minutes, Amazon Now and more, side by side "for your location". | Not disclosed on the page. |
| [Comparify](https://play.google.com/store/apps/details?id=com.akshat.comparify&hl=en_IN) (Android and web) | Compares Blinkit, Instamart, Zepto, BigBasket, Flipkart Minutes, JioMart and DMart. Per-gram/ml prices, "coupons applied, fees included", "using YOUR actual account prices". Also cabs and food. Claims users save "15-30% on grocery bills". | Not disclosed. Play Store data safety says it may collect location and app activity, and that data can't be deleted. |
| [Mindcase](https://mindcase.co/blog/best-quick-commerce-data-apis-for-ai-agents-in-2026) | Paid data API (the page says $0.001 per product) for Blinkit, Zepto and Instamart. Returns price, MRP, discount, stock, rating and rank per dark store. | Not disclosed. |
| Axe (described to us, not independently checked) | An AI list optimiser that checks live prices, pack sizes and fees to find the lowest total. | Unknown. Its accuracy claims are the author's own and unverified. |

## Facts worth keeping from Mindcase's page

These are useful because they describe the problem we also have:

- Each platform has its own product, variant and store IDs. There is no shared SKU or GTIN, so
  "the same product" must be matched on name and brand.
- Prices are set per dark store, so a price needs a location to mean anything.
- Endpoints return the current price only, with no history.
- Coverage differs by platform (their count: Blinkit 253 cities, Instamart 145, Zepto 82). Their
  numbers, not ours.

## What we cannot tell about the others

- Whether their numbers are the user's own logged-in prices or generic prices. Only Comparify says
  "your actual account prices".
- How accurate any of them are. No page publishes an error rate or an independent test.
- Whether they use official APIs or terms-compliant access. Not stated anywhere we read.
- Whether any of them have a safety model. None of the pages mention one.

## Where CartGuard differs (and what we must keep true)

| Our position | Why it matters | Where it is enforced |
|--------------|----------------|----------------------|
| Official MCP endpoints only, using the user's own login | No scraping or reverse-engineered APIs. Prices are the user's real ones for their address. | `AGENTS.md` rule; `cartguard/providers/` |
| Cannot place orders or pay, by construction | A comparison tool that can't spend money can't be tricked into spending it. | Per-provider allowlists, `ToolPolicy`, 16 mutation checks |
| Numbers come from platform data and deterministic code, never from model text | Removes the main source of hallucinated prices. | `cartguard/compare/` (integer paise, exact parsing) |
| Unreadable or surprising data is refused, not guessed | `UnexpectedResponse`; pack sizes that can't be read are ranked last and shown as such. | parsers, `parse_pack` |
| Independent cross-check of unit price against the platform's own unit text | Catches pack-size mistakes (this found Instamart sending rupees where Zepto sends paise). | `Offer.unit_price_agrees` |
| Asks which address to use instead of guessing | Wrong address means wrong price and wrong stock. | `NeedsAddressChoice` |
| Local first, nothing sent to a third party except the model call | Matches the "safe, private" goal. Comparify declares it collects location. | design |

## Not yet better than the others (be honest)

- **Coverage.** Zepto and Instamart read-only search work. Blinkit and BigBasket do not yet
  (no usable official remote endpoint found). The others list 6 to 9 platforms.
- **True totals.** We show item prices only. Fees, coupons and the final total are not shown until
  we verify what each platform's cart tools return. Comparify and Axe claim this; we have not
  verified their claims.
- **Cross-platform matching.** Built conservatively (`cartguard compare`): it pairs offers only
  when pack, name words, brand and MRP agree, so it misses pairs the others may show. A live test
  found that looser matching produced a false saving. Next: let a model suggest pairs that the code
  verifies and the user confirms.
- **UI.** There is none yet beyond the CLI and ADK Web.

## Rules to avoid drifting

1. A feature ships only if it keeps the "no orders, no payments" guarantee and has a test that fails
   if the guarantee breaks.
2. A number is shown only if it came from a platform response through deterministic code, with its
   platform, tool and time. Otherwise it is omitted or labelled unknown.
3. No platform is added from guesswork. It needs an official endpoint, a classified tool list
   and a live read-only check first.
4. The model may match products and explain results. It does not compute or invent prices.
5. We do not copy the others' breadth at the cost of these rules. Fewer platforms, correct
   numbers.

## Open question for hosted use

Zepto's and Swiggy's MCP terms may restrict use by a hosted service acting for many users. Until
checked, CartGuard stays local and single-user.
