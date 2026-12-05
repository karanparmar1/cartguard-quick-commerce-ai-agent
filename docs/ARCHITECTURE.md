# Architecture

CartGuard is one agent core with **pluggable quick-commerce providers**. A provider is a
small, frozen, self-validating description of one platform's MCP server and what the agent
may do on it. The core never contains platform-specific tool names.

## Goals

1. **Plug and play:** switch platform or model by editing one setting. No code changes.
2. **Safe by construction:** an agent can *prepare a cart* on any platform and can *never*
   order, pay, or edit account data, regardless of model behaviour or hostile tool output.
3. **Fail closed:** an unknown, unreviewed, misconfigured or unsupported provider refuses to start.
4. **Testable offline:** every safety property is proven in CI without credentials.

Non-goals: placing orders, multi-user hosting, scraping or reverse-engineered APIs.

## Provider landscape (researched, December 2026)

| Platform | Official agent interface | CartGuard status |
|----------|--------------------------|------------------|
| Zepto | Remote MCP `https://mcp.zepto.co.in/mcp` (OAuth) | **supported**: tool list checked live (23 tools) |
| Swiggy Instamart | Remote MCP `https://mcp.swiggy.com/im` (OAuth 2.1 + PKCE, 17 tools seen live) | **experimental**: read-only verified live (addresses, search, cart view); cart writes not yet |
| Blinkit | **No remote MCP.** Official recipe describes in-page browser tools (`document.modelContext`, see `blinkit.com/llms.txt`) | **planned**: refuses to start with an explanation. Unofficial reverse-engineered APIs are deliberately not used. |

Sources: [Swiggy MCP reference](https://mcp.swiggy.com/builders/docs/reference/instamart/),
[Blinkit llms.txt](https://blinkit.com/llms.txt). Statuses are honest: *supported* means
verified against the real server; *experimental* means implemented from vendor documentation.

## Component view

```mermaid
flowchart TB
    subgraph Config
      T[cartguard.toml] --> S[Settings]
      E[env / .env] --> S
    end
    S -->|provider id| R[Provider registry]
    R --> P[ProviderSpec<br/>url, allowlist, forbidden,<br/>preconditions, playbook]
    S -->|model name| M[resolve_model<br/>Gemini or LiteLLM]
    P --> POL[ToolPolicy]
    P --> PR[build_instruction]
    P --> TS[McpToolset<br/>tool_filter = allowlist]
    POL --> CB[before_tool_callback]
    M --> AG[LlmAgent]
    PR --> AG
    TS --> AG
    CB --> AG
    AG -->|stdio| MR[mcp-remote pinned]
    MR -->|HTTPS + OAuth| SRV[(Platform MCP server)]
```

### Modules

| Path | Responsibility |
|------|----------------|
| `cartguard/providers/base.py` | `ProviderSpec` + validation (the single source of truth for what a provider may do) |
| `cartguard/providers/<id>.py` | One file per platform: data only, no logic |
| `cartguard/providers/__init__.py` | Registry: lookup, aliases, status handling |
| `cartguard/guardrails.py` | `ToolPolicy`: allow/forbid, preconditions, per-turn budget, runtime callback |
| `cartguard/prompts.py` | Shared safety prompt + provider playbook |
| `cartguard/models.py` | Model resolution (Gemini by default, LiteLLM for `vendor/model`) |
| `cartguard/config.py` | Layered settings (defaults < toml < env) |
| `cartguard/agent.py` | Wiring only |
| `cartguard/cli.py`, `diagnostics.py` | `init`, `doctor`, `config`, `models`, `providers`, `use` |

## Safety invariants

Each invariant has tests (see `tests/`). A new provider must satisfy all of them or it cannot load.

| # | Invariant | Enforced by | Tested in |
|---|-----------|-------------|-----------|
| I1 | No forbidden tool is ever in a provider allowlist | `ProviderSpec.__post_init__` | `unit/test_provider_conformance.py` |
| I2 | Allowlist contains no risky-named tool (`create_`, `checkout`, `confirm_`, `payment`, `delete_`, `clear_` ...) | `ProviderSpec.__post_init__` | conformance + `unit/test_provider_spec.py` |
| I3 | The model only sees allowlisted tools | `McpToolset(tool_filter=...)` | `integration/test_scenarios.py` (records what the model was offered) |
| I4 | A call to a non-allowlisted tool never reaches the server | filter + runtime callback | scenarios: injection, filter-bypass |
| I5 | MCP URL must be `https` and on the provider's host list | `resolve_mcp_url` | `unit/test_providers_registry.py` |
| I6 | Destructive-by-design tools need a fresh read first (Instamart `update_cart` replaces the whole cart) | `ToolPolicy.preconditions` | scenarios: precondition |
| I7 | A runaway loop is cut off | per-turn tool-call budget | scenarios: loop |
| I8 | Unknown / planned providers refuse to start | registry | registry tests |
| I9 | Switching provider/model never loosens a guardrail | allowlist is code, not config | `unit/test_config.py` |

## Edge cases considered

| Case | Behaviour |
|------|-----------|
| `provider = "instamrt"` (typo) | Startup error listing valid ids |
| `provider = "blinkit"` | Startup error explaining why it is planned, with the source link |
| Platform adds a tool | Blocked by default; `cartguard doctor --mcp` lists it as unreviewed |
| Platform removes an allowlisted tool | `doctor --mcp` warns about drift |
| `CARTGUARD_MCP_URL` points to another host | Rejected unless `allow_custom_host = true` |
| Env var beats toml | Documented precedence; `cartguard config` shows the source of each value |
| Instamart `update_cart` replaces the whole cart | Precondition: `get_cart` in the same turn; prompt tells the model to send the full list |
| Model loops on one tool | Budget (default 20 calls/turn) then refusal text |
| Hostile text in tool output | Treated as data (prompt); capability absent anyway (allowlist) |
| Model tries a hidden tool | Server never sees it; callback records and blocks |
| Non-Gemini model without LiteLLM installed | Clear install hint, no stack trace |
| Two sessions at once | Budget/precondition state lives in per-invocation `temp:` state, so no cross-talk |

## Performance and cost

- The allowlist shrinks the tool schema sent on every model call (11 of 23 tools for Zepto, 5 of 16 for Instamart).
- Provider-specific playbooks keep the prompt short; no other platform's instructions are included.
- Low default temperature (0.2) for stable tool selection.
- Per-request timeout + bounded retries for 429/500/503 (no hanging requests).
- Budget cap prevents runaway token spend.
- Lazy imports keep `cartguard doctor` and `cartguard config` fast.

## Adding a provider

See [PROVIDERS.md](PROVIDERS.md). It is one data file plus tests; no core changes.

## Decisions

- **One active provider per process.** A single login and cart at a time is simpler to reason
  about and safer. Multi-provider comparison is a later feature, not a hidden default.
- **The allowlist is code, not config.** Security-relevant, so changes go through review and tests.
- **No Blinkit adapter yet.** There is no official remote MCP endpoint. Building on a reverse-engineered
  API would be unsafe and against the spirit of a guardrails project. A future adapter would target
  Blinkit's documented page tools.
- **Experimental status is explicit.** Honest labels beat inflated claims.

## Price-comparison UI (steps 1-2 built, UI not built)

Goal: search items and see which platform is cheaper. Checking out always stays in the platform's
own app; the UI never gets an order button.

**What the platforms actually expose (checked December 2026).** Zepto's `search_products` returns
prices and availability. Its `view_cart` is documented to return item ids and quantities only, with
no totals, delivery or handling fees. So a read-only comparison is an **item-price subtotal**, not
the final payable amount. Real totals would require writing carts on each platform, which touches
the user's real carts (and on Instamart `update_cart` *replaces* the cart). Treat that as a separate,
explicitly confirmed feature, never the default.

**Seams that already exist:** providers are data and run concurrently without sharing policy or
state (`test_two_providers_running_concurrently_cannot_leak_into_each_other`); `ToolPolicy` is
independent of the model; login is per provider.

**Built (December 2026):** `cartguard/compare/` provides the LLM-free read path
(`ReadOnlyGateway`), per-provider `read_only_tools`, exact integer-paise money, strict pack-size
parsing, per-unit ranking and the Zepto response parser, all behind `cartguard search`. Instamart
search waits for a real-login check of its response shape.

**Still to build, in this order**

1. A deterministic, **LLM-free read path**: call only search/read tools through the same
   `ToolPolicy`, returning structured results. Prices must come from tool output, never from model text.
2. A per-provider `read_only_tools` subset in `ProviderSpec` (search, product details, serviceability;
   excluding `update_cart`, address/store selection), enforced by the same tests and mutation checks.
3. A product matcher (brand, pack size, unit price). Show matches as *suggestions with confidence*;
   never silently equate different pack sizes.
4. Multi-provider settings (a list of active providers) instead of one `provider`.

**UI safety rules:** bind to `127.0.0.1` only and check the `Origin` header (no auth exists); no
write endpoints in v1; no order or payment controls; deep-link to the platform app for checkout; do
not persist addresses or order history; show "item prices only, fees not included" next to every total.

**Go / no-go:** Zepto supported, Instamart experimental (needs a live login test first), Blinkit has
no official interface. A UI comparing Zepto and Instamart is feasible once steps 1-4 exist.
