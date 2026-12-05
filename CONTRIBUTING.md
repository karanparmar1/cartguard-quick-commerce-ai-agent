# Contributing

Thanks for taking a look. This is a small project; the bar is "safe, tested, readable".

## Setup

```bash
./scripts/setup.sh        # or: python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
make check                # lint + format + tests, offline
make mutation             # guardrail sabotage check (about 40s)
make smoke                # clean-room install of the built package
```

Tests need no network and no API key.

## Rules that are not negotiable

1. **Never add checkout, payment, order, wallet, UPI, address or profile tools to any provider's
   `safe_tools`.** `ProviderSpec` validation and the tests fail if you do.
2. A new platform tool stays blocked until reviewed. To allow it, classify it in
   `cartguard/providers/<id>.py` and update the snapshot in
   `tests/unit/test_providers_registry.py` in the same PR, explaining what it can mutate.
3. Tool output is untrusted data. Do not weaken the `UNTRUSTED TOOL OUTPUT` section in
   `cartguard/prompts.py`.
4. Only official MCP endpoints. No scraping or reverse-engineered APIs.
5. Never commit `.env`, tokens, order history or trace screenshots.

## Adding a platform

See [docs/PROVIDERS.md](docs/PROVIDERS.md). It is one data file plus tests.

## Workflow

- Branch from `main`, keep PRs small, use clear commit messages (`feat:`, `fix:`, `docs:`).
- Run `make check` before pushing; run `make mutation` if you touched guardrails or providers.
- If you use Cursor, the skills in `.cursor/skills/` can review your change
  (see [AGENTS.md](AGENTS.md)).
