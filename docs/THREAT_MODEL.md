# Threat model

CartGuard is a single-user, local agent. It holds a live login to a real shopping account through
an MCP server, so the question is: *what can go wrong if the model is tricked or tool output is
hostile?* The model is treated as **untrusted**; safety is enforced outside it.

## Assets

- The user's quick-commerce account (orders, saved addresses, order history, wallet/UPI).
- The Gemini (or other vendor) API key in `.env`.
- OAuth tokens cached by `mcp-remote` under `~/.mcp-auth`, one login per platform.

## Trust boundaries

| Source | Trust |
|--------|-------|
| User messages | Trusted instructions |
| System instruction (`prompts.py` + provider playbook) | Trusted instructions |
| **Tool responses (platform MCP)** | **Untrusted data.** Observed to contain instruction-like text (for example `[SYSTEM INSTRUCTION: ...]`). |
| Product names, descriptions, addresses | Untrusted data |
| Config files / env vars | Trusted, but cannot widen the allowlist |

## Threats and mitigations

| Threat | Mitigation | Residual risk |
|--------|-----------|---------------|
| Injected text tells the agent to order or pay | Order/payment tools are not in the provider allowlist, so the model is never shown them (layer 1). The runtime policy blocks any other name (layer 2). Proven by scenario tests where a scripted model *obeys* the injection. | Low: the capability is absent, not just discouraged. |
| Someone adds a payment tool to an allowlist | `ProviderSpec` refuses to build if a forbidden or risky-named tool (`create_`, `checkout`, `confirm_`, `payment`, `delete_`, `clear_` ...) is allowlisted. Snapshot tests and a mutation check also catch it. | A reviewer could edit the code *and* the tests. Needs human review. |
| Comparison path changes carts or selects addresses | `ReadOnlyGateway` exposes and accepts only `read_only_tools`; validation rejects write-named tools there; mutation checks cover both. No model is involved, so injected text cannot steer it. | Product names from the platform are displayed as-is; they are shown as text, never executed. |
| Platform adds a new tool later | Blocked by default. `cartguard doctor --mcp` lists unreviewed tools. | Someone must run the check and review. |
| Injection changes the cart (wrong items, quantities, removals) | Prompt rules; `update_cart` args are visible in the trace. | **Medium.** `update_cart` is allowed, so a tricked model can alter the cart. Review the cart in the platform app before ordering. |
| Instamart `update_cart` wipes the cart (it replaces the whole cart) | Precondition: `get_cart` must run earlier in the same turn; the playbook says to send the full list. | Model can still send a wrong full list; see row above. |
| Injection switches store or address | Address/store selection tools are allowed where needed. | **Medium.** Verify the address in the app. |
| Runaway tool loop (cost, rate limits, repeated writes) | Per-turn tool-call budget; blocked attempts count too. | Budget is per turn; a user can start another turn. |
| Leaking order history into logs or chat | The runtime guard logs tool names only, never arguments. | Order-history output is shown in ADK Web. Do not share traces or screenshots. |
| Server-supplied tool *descriptions* steer the model (observed: long behavioural instructions such as "never ask clarification questions") | The allowlist and runtime policy bound what any instruction can make the agent do, regardless of wording. `doctor --mcp` flags new tools. | A compromised server could still nudge *which allowed* tools are used and how. Same cart-review advice applies. |
| Supply-chain attack via `npx -y mcp-remote` | Version pinned in config; Dependabot watches Python deps. | The npm package runs with your user permissions. Review upgrades. |
| Wrong or malicious MCP endpoint | URL must be `https` **and** on the provider's official host list; overriding needs `allow_custom_host = true`. | A user who sets that flag takes the risk. |
| API key committed to git | `.env` is git-ignored; `.env.example` has no secrets; `cartguard init` writes `.env` with mode 600. | Rotate the key if it leaks. |
| Model API overload or hang (429/500/503/timeouts) | Per-request timeout plus bounded retries. | Still fails after the configured attempts. |
| Non-Gemini model via LiteLLM behaves differently | The guardrails do not depend on the model. | Prompt adherence varies by model; the allowlist does not. |

## Out of scope

- Multi-tenant hosting, authentication in front of ADK Web, or exposing `adk web` to a network.
  ADK Web is a development UI; do not expose it publicly.
- Defending against a compromised machine, or a malicious platform server beyond the allowlist.
- Guarantees about model behaviour. The prompt is a soft layer; the allowlist is the control.
- Platforms without an official MCP server (Blinkit). Reverse-engineered APIs are not used.

## Rule for contributors

Never add a checkout, payment, order, wallet, UPI or account/address-editing tool to **any**
provider allowlist. A new platform tool stays blocked until it is reviewed and classified in
`cartguard/providers/<id>.py` **and** the snapshot in `tests/unit/test_providers_registry.py`
changes in the same pull request. Run `make check && make mutation`.
