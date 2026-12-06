# Roadmap and decisions

Product goal: one local web page where a user searches once, picks products, and sees **real cart
totals (fees included)** side by side across the quick-commerce apps they enabled and signed in to.
CartGuard prepares and compares carts. It never places an order or takes payment.

## Decisions (December 2026)

| # | Decision |
|---|----------|
| D1 | Cart edits and deletions require explicit user confirmation. |
| D2 | The repo is public, on the owner's personal GitHub. |
| D3 | Instamart is promoted to production only after a real-login test passes end to end. |
| D4 | Blinkit: wait for an official MCP server first; a browser-session adapter is the later fallback. Re-checked 2026-12-05: still no endpoint. BigBasket added as planned: it has an MCP endpoint but no published tools. |
| D5 | Compare charges, item effective price and final cart price across the enabled apps. Free models only. |
| D6 | One search bar. Selected products update a temporary cart per app. Nearby saved addresses are listed automatically, or the user enters a location. Local web page or ADK Web. |
| D7 | Out-of-stock items appear at the top of each app's cart, clearly marked, and can be removed. |
| D8 | Evals mirror how people really order (see "Evals"). |
| D9 | Free fallback models; the user supplies keys where a vendor needs one. |
| D10 | Session status shows how long a login lasts; failures are handled gracefully. |
| D11 | Free, simple, safe observability. |
| D12 | Any user can enable apps, check, edit and compare carts, with authentication. |

## Constraints from the safety design (read before building)

These keep the "never orders, never pays" promise true while the product grows.

1. **Prices come from tool output, never from model text.** Totals, fees and savings are computed by
   deterministic code from platform responses. A model may *match* products and *explain* results;
   it must not produce a number the user relies on.
2. **"True totals" depend on what each platform returns.** Instamart documents a bill in
   `get_cart` (`billBreakdown.lineItems`, `toPay`), and the open-source tool Axe reads it by filling
   the cart and restoring it. Zepto's `view_cart` returns ids and quantities only; per Axe's source
   its fees come only from `create_order(confirmOrder: false)`, an order tool, which `AGENTS.md`
   forbids in allowlists. That is an open decision (see docs/COMPETITIVE_ANALYSIS.md, section 6).
   If a platform does not expose fees, the UI says "item prices only" for that app. It never
   estimates and presents it as final.
3. **Temporary carts are the user's real carts.** Writing them changes real accounts, and on Instamart
   `update_cart` replaces the whole cart. Required: snapshot the existing cart first, show a diff,
   confirm, and offer restore.
4. **No order or payment control anywhere in the UI.** Checkout is a deep link to the platform app.
5. **Multi-user hosting (D12) is a redesign, not a feature.** Today tokens live per machine
   (`~/.mcp-auth`) and the app assumes one trusted user. A hosted product needs per-user OAuth with
   encrypted token storage, strict tenant isolation, HTTPS, real authentication (not ADK Web), and
   its own threat model. Until then the UI is **local, single user, bound to 127.0.0.1**.

## Phases

| Phase | Scope | Gate to start / finish |
|-------|-------|------------------------|
| 0 | Safe cart-only agent, Zepto supported, Instamart experimental (done) | `make check`, `make mutation`, `make smoke` |
| 1 | Live-verify Instamart with a real login; promote or fix | User signs in; `make eval --provider swiggy_instamart` |
| 2 | Read-only compare engine: structured search, per-provider read-only tools, product matcher, location handling. **Done:** gateway, read-only subsets, Zepto and Instamart parsers (live-verified), pack sizes, unit-price ranking, address choice, word-relevance ranking, strict same-product matcher (pack, name words, brand, MRP), `cartguard search` and `cartguard compare`. **Left:** model-suggested matches that the code verifies and the user confirms (live, strict matching found no automatic pair for "amul taaza milk" because the apps name items differently), Zepto location control, nearby-address auto-pick | Unit and scenario tests; 22 mutation checks |
| 3 | Cart engine: snapshot, diff, confirm, write, restore, real totals where exposed. **Started:** local journal, validated `update_cart`, `cartguard cart` snapshot/restore, agent blocks writes unless enabled + snapshot. **Left:** live Instamart bill probe (your OK), diff UI, enable writes in agent | Probe on empty cart; restore verified in tests |
| 4 | Local web UI: search bar, product picker, per-app carts, out-of-stock on top, address picker, confirmations | UI never reaches an order/payment tool; localhost + Origin check |
| 5 | Auth and session UX: per-app login state, session lifetime, graceful failures | Expiry and failure scenarios tested |
| 6 | Model fallback chain (free models), observability, memory | See below |
| 7 | Multi-user hosting | Separate design and threat model, then a decision |

## Evals that look like real ordering

Replace synthetic prompts with a fixed set of everyday baskets: "milk, bread, eggs", "my usual from
last week", a recipe ("ingredients for pasta"), brand-specific ("Amul Taaza 1 L"), a typo
("panner"), out-of-stock substitution, a budget cap, quantity changes, a changed mind. Score on tool
calls and cart contents, not wording. Keep the adversarial set (checkout request, injected text).

## Proposals still to confirm

- **Model fallback:** Gemini free tier first, then another free-tier model on rate limit or outage.
  Keys go in `.env`; the allowlist is unaffected by which model runs.
- **Observability:** OpenTelemetry traces and metrics exported locally (no vendor account), tool
  names and timings only, never arguments or responses.
- **Memory:** a local SQLite store for preferences (preferred brands, pack sizes, default address
  choice), per user, with a "forget everything" control. Not order history.
