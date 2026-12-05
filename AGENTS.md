# Instructions for AI coding agents

CartGuard is a safe-by-design shopping agent for quick-commerce apps (Google ADK + MCP). Its safety
depends on per-provider tool allowlists. Read this before editing.

## Hard rules

- Never add a checkout, payment, order, wallet, UPI or address/account-editing tool (for example
  `create_order`, `checkout`, `confirm_order`) to any provider's `safe_tools`. Do not "temporarily"
  add them for testing.
- `read_only_tools` may only contain tools that read. Never add cart-write or selection tools there.
- Prices shown to users come from platform data via `cartguard/compare/`, never from model text.
- Never print, log or commit values from `.env`, or order history / addresses from traces.
- Keep the `UNTRUSTED TOOL OUTPUT` section in `cartguard/prompts.py`.
- Allowlists live in `cartguard/providers/`, never in config files. Do not add config keys that
  widen what the agent may call.
- Do not use unofficial or reverse-engineered APIs. Only official MCP endpoints.
- Run `make check` after every change, `make mutation` after touching guardrails or providers, and
  `make smoke` after touching `pyproject.toml` or adding a package. Tests need no network or API key.
  `make eval` is live and read-only; run it only when asked (it uses the user's login).

## Layout

`cartguard/providers/` (one data file per platform) · `cartguard/compare/` (model-free read path) ·
`cartguard/guardrails.py` (ToolPolicy) ·
`cartguard/agent.py` (wiring) · `cartguard/prompts.py` · `cartguard/config.py` · `cartguard/models.py`
· `tests/unit` · `tests/integration` · `docs/ARCHITECTURE.md` · `docs/THREAT_MODEL.md`.

## Skills in `.cursor/skills/`

| Skill | Use it to |
|-------|-----------|
| `review-agent-guardrails` | Review any change touching providers, policy, prompts, config or MCP settings |
| `review-codebase` | Full production-readiness review (code, tests, CI, docs, secrets) |
| `add-provider` | Add a new quick-commerce platform safely |
| `test-prompt-injection` | Run and interpret manual prompt-injection tests in ADK Web |
