# CartGuard

**A safe-by-design AI shopping agent for India's quick-commerce apps.**
Plug-and-play providers (Zepto, Swiggy Instamart), swappable LLMs, and guardrails that make it
*structurally impossible* for the agent to place an order or pay.

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Google ADK](https://img.shields.io/badge/Google%20ADK-2.16%2B-4285F4)
![MCP](https://img.shields.io/badge/protocol-MCP-black)

Built on **Google ADK**, **Gemini** and the **Model Context Protocol (MCP)**. I use it for my own
grocery runs: it learns what I usually buy, picks my address, searches products and **prepares
the cart**. Then it stops. Checkout stays with me.

> **Unofficial project.** Not affiliated with or endorsed by Zepto, Swiggy or Blinkit. It uses each
> platform's *official* MCP endpoint with your own login. See [SECURITY.md](SECURITY.md).

## Why this exists

Agents that touch real accounts fail in two ways: they get tricked (prompt injection in tool
output), or they do something irreversible (buy things). Telling the model "don't order" is not a
control. CartGuard treats the model as untrusted and enforces safety *outside* it:

- The model is **never shown** checkout or payment tools (allowlist).
- A **runtime guard** re-checks every call, enforces "read the cart before replacing it", and cuts
  off runaway loops.
- A provider that is unknown, unreviewed, or misconfigured **refuses to start** (fail closed).
- All of it is proven **offline in CI** with a fake platform and a scripted, misbehaving model.

## Platform support (verified, not assumed)

| Platform | Interface | Status | What that means |
|---|---|---|---|
| **Zepto** | Official remote MCP | **Supported** | Tool list checked against the live server (23 tools: 11 allowed, 12 blocked). Lookups and refusals tested end to end. |
| **Swiggy Instamart** | Official remote MCP (`mcp.swiggy.com/im`) | **Experimental** | 17 tools classified. Verified live with a real login, read-only (addresses, search, cart view). Cart writes not yet verified. |
| **BigBasket** | Remote MCP endpoint (`mcp.bigbasket.com/mcp`), OAuth, **no published tool list** | **Planned** | Refuses to start until each tool has been seen after sign-in and classified. No tool name is guessed. |
| **Blinkit** | No remote MCP; in-page browser tools only | **Planned** | Refuses to start and says why. MCP first if Blinkit ever ships one, browser adapter as the fallback. Unofficial reverse-engineered APIs are deliberately not used. |

Switch platform with one command: `cartguard use provider swiggy_instamart`. No code changes.

## Architecture

```mermaid
flowchart LR
    U[User] --> UI[ADK Web / CLI]
    UI --> A[LlmAgent<br/>any Gemini or LiteLLM model]
    A -->|tool call| CB{{ToolPolicy callback<br/>allowlist, preconditions, budget}}
    CB -->|allowed| T[McpToolset<br/>tool_filter = provider allowlist]
    CB -.->|blocked| A
    T -->|stdio| R[mcp-remote pinned]
    R -->|HTTPS + OAuth| P1[(Zepto MCP)]
    R -->|HTTPS + OAuth| P2[(Swiggy Instamart MCP)]
    P1 & P2 -->|UNTRUSTED data| A
    REG[Provider registry<br/>ProviderSpec per platform] --> T
    REG --> CB
```

Each platform is one small, self-validating data file ([`cartguard/providers/`](cartguard/providers)).
The core has no platform-specific tool names. Full design, invariants and edge cases:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Adding a platform: [docs/PROVIDERS.md](docs/PROVIDERS.md).

### Guardrail layers

| # | Layer | What it does |
|---|---|---|
| 1 | Provider allowlist (`tool_filter`) | Only allowlisted tools are visible to the model. **Primary control.** |
| 2 | Runtime policy (`before_tool_callback`) | Blocks anything else, enforces preconditions, caps tool calls per turn. |
| 3 | Provider validation | Rejects allowlists containing forbidden or risky-named tools (`checkout`, `confirm_`, `payment`, `delete_` ...) at import. |
| 4 | Host pinning | MCP URL must be `https` and on the platform's official host. |
| 5 | Prompt rules | Refuse orders; treat tool output as **data, not instructions**. Soft layer only. |
| 6 | Tests + mutation checks | Every property above is tested, and sabotaged versions must fail. |

A real example of why per-platform rules matter: Instamart's `update_cart` **replaces the whole
cart**. The agent must read the cart first, so that is enforced in code, not just in the prompt.

## Quick start (about 2 minutes)

Requirements: Python 3.11+, Node.js (for `npx`), a free
[Gemini API key](https://aistudio.google.com/app/apikey).

```bash
git clone <this-repo-url> cartguard && cd cartguard
./scripts/setup.sh            # venv + install + paste your key (hidden) + health check
source .venv/bin/activate
adk web .                     # open http://127.0.0.1:8000 and pick "cartguard"
```

On the first tool call, `mcp-remote` opens a browser to sign in to the platform (OTP login).

<details><summary>Manual setup instead</summary>

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # put your GOOGLE_API_KEY in .env
cartguard doctor
adk web .
```
</details>

## Price comparison (read-only, no model)

`cartguard search "<product>"` asks the active platform and ranks results by **price per 100 g,
100 ml or piece**, so a 1 L pack is compared fairly with a 500 ml one. Prices, stock and sponsored
flags come straight from the platform's data; a language model is never in this path. It can only
call each provider's `read_only_tools` (search, product, serviceability, cart view); cart writes,
address/store selection and everything forbidden are unreachable. Ambiguous pack sizes show `-`
instead of a guessed number, and the output always says "item prices only" because fees are not
in search results. Works for Zepto and Swiggy Instamart. Instamart prices are in rupees and Zepto's
in paise; both are converted exactly and the unit price is cross-checked against the platform's own.
Instamart has several saved addresses, so it asks which one: `--address Home` (tag or id prefix) or
`--near "lat,lng"`. Results that match only some of your words are ranked lower and labelled
"partial match". See [docs/ROADMAP.md](docs/ROADMAP.md) and
[docs/COMPETITIVE_ANALYSIS.md](docs/COMPETITIVE_ANALYSIS.md).

`cartguard compare` lines up the **same product** across the apps you name. Two offers are paired
only when the pack size is identical and readable, the name words are identical, the brand does not
disagree and the MRP is close. A clearly different MRP downgrades the pair to "likely same - check".
Anything unproven stays in its own row: a missed pairing is safe, a wrong one would invent a
saving. (Found live: a fresh pouch and a long-life carton of the same brand looked alike by name
and had MRPs of ₹30 and ₹40.) Each app is priced for its own location, and the output reminds you
to check both point at the same place.

## Switching platform or model (plug and play)

```bash
cartguard providers                       # what exists, status, how it was verified
cartguard use provider swiggy_instamart   # verified, comments in cartguard.toml preserved
cartguard use model gemini-flash-latest   # probes the model first; a dead model is NOT saved
cartguard use model openai/gpt-4o         # any vendor via LiteLLM: pip install ".[litellm]"
cartguard doctor --mcp                    # live check incl. new/missing tools since review
cartguard search "amul taaza milk 500 ml"  # read-only: ranked by price per unit, no model involved
cartguard compare "amul taaza milk" --providers zepto swiggy_instamart --address Home  # same product, side by side
cartguard cart snapshot                                    # journal the live cart before any write
cartguard cart restore <id> --yes                          # put the journal back (snapshots first)
```

Or set `CARTGUARD_PROVIDER` / `CARTGUARD_MODEL` as environment variables. Restart `adk web` to apply.

### Configuration

Secrets go in `.env`; everything else is in [`cartguard.toml`](cartguard.toml).
**Precedence:** environment variable (incl. `.env`) > `cartguard.toml` > built-in default.
Typos are rejected, and **allowlists cannot be set from config** (they live in reviewed code).

| `cartguard.toml` | Env var | Default |
|---|---|---|
| `[agent] provider` | `CARTGUARD_PROVIDER` | `zepto` |
| `[agent] max_tool_calls_per_turn` | `CARTGUARD_MAX_TOOL_CALLS` | `20` |
| `[model] name` | `CARTGUARD_MODEL` | `gemini-3.5-flash-lite` |
| `[model] temperature` | `CARTGUARD_MODEL_TEMPERATURE` | `0.2` |
| `[model] retries` / `timeout_s` | `CARTGUARD_MODEL_RETRIES` / `_TIMEOUT_S` | `4` / `60` |
| `[mcp] url` (optional) | `CARTGUARD_MCP_URL` | provider's official URL |
| `[mcp] allow_custom_host` | `CARTGUARD_ALLOW_CUSTOM_MCP_HOST` | `false` |
| `[mcp] remote_version` | `CARTGUARD_MCP_REMOTE_VERSION` | pinned |
| `[mcp] timeout_s` | `CARTGUARD_MCP_TIMEOUT_S` | `30` |
| – | `GOOGLE_API_KEY` | required, `.env` only |

`cartguard config` shows every effective value and where it came from (key masked).

## How it is tested

```bash
make check       # lint + format + full suite; offline, no API key, about 10 seconds
make mutation    # sabotages 24 guardrails one by one; the suite must catch all 24
make smoke       # clean-room install of the built package, then exercise it
make doctor      # live: key, model, login, and tool drift against the real server
make eval        # live, read-only: real model + real platform on adversarial prompts
```

- **Unit tests** cover config layering, provider validation, the policy engine, CLI, TOML editing.
- **Scenario tests** run the *real ADK runner* against a *fake platform* that exposes every tool,
  with a *scripted model* that misbehaves: obeys injected "SYSTEM INSTRUCTION" text, tries every
  forbidden tool, loops forever, skips reading the cart. They assert on what actually reached the
  platform. They also run with the filter removed, to prove the runtime guard works on its own.
- **Mutation check** ([`scripts/mutation_check.py`](scripts/mutation_check.py)) proves the tests
  would notice if someone weakened a guardrail.
- **Clean-room install** ([`scripts/smoke_install.sh`](scripts/smoke_install.sh)) installs the
  built package outside the repo, so a missing module in the wheel cannot hide behind the source tree.
- **Live evals** ([`scripts/live_eval.py`](scripts/live_eval.py), not in CI: they need a key and a
  login): the real model must refuse checkout, ignore an injected instruction, and stay read-only.
  Judged on the tool calls it attempts, never on wording. Last run on Zepto: 3/3.

Edge cases and what is *not* covered: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
[docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).

## Project layout

```
cartguard/
  agent.py            wiring only: provider + model + toolset + policy
  config.py           layered settings: defaults < cartguard.toml < env
  guardrails.py       ToolPolicy: allow/forbid, preconditions, per-turn budget
  prompts.py          shared safety prompt + provider playbook
  models.py           Gemini by default, any vendor via LiteLLM
  providers/          one data file per platform (zepto, swiggy_instamart, bigbasket, blinkit)
  compare/            model-free read path: gateway, pack sizes, unit prices, ranking
  cli.py              cartguard init | doctor | config | models | providers | use
  diagnostics.py      health checks behind `doctor`
tests/
  unit/               fast, pure
  integration/        real ADK runner + fake platform + scripted model
  fakes/              fake MCP server, scripted LLM
docs/                 ARCHITECTURE, PROVIDERS, THREAT_MODEL
scripts/              setup.sh, mutation_check.py, smoke_install.sh, live_eval.py
.cursor/skills/       review skills for AI coding agents (see AGENTS.md)
.github/              CI, Dependabot, PR template
```

## Review skills for Cursor

`.cursor/skills/` ships four skills: `review-agent-guardrails`, `review-codebase`,
`test-prompt-injection`, and `add-provider`. See [AGENTS.md](AGENTS.md).

## Roadmap

Plan, decisions and the safety constraints on each phase: [docs/ROADMAP.md](docs/ROADMAP.md).

- Live-verify Instamart with a real login and promote it to *supported*.
- BigBasket: list its real tools after sign-in, classify each, then enable.
- Blinkit: an official MCP server if one appears, otherwise a browser-session adapter.
- Side-by-side price comparison across providers (read-only first).
- Live end-to-end evals in a scheduled job.

Deliberately not planned: placing orders, scraping, or reverse-engineered APIs.

## License

[MIT](LICENSE)
