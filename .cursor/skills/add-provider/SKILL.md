---
name: add-provider
description: Adds a new quick-commerce platform (MCP server) to CartGuard as a provider plug-in, with classification of every tool and required tests. Use when asked to support a new platform such as Blinkit, BigBasket or another MCP server, or to promote an experimental provider to supported.
disable-model-invocation: true
---

# Add a provider

Full guide: [docs/PROVIDERS.md](../../../docs/PROVIDERS.md). Follow it step by step.

## Gate: official interface only

Proceed only if the platform publishes an **official remote MCP server**. If it offers browser
tools, private APIs or nothing, add a `planned` provider that refuses to run and explains why
(see `cartguard/providers/blinkit.py`). Never use reverse-engineered or scraped APIs.

## Checklist

```
- [ ] 1. Get the real tool list (vendor reference; confirm with `cartguard doctor --mcp --provider <id>`)
- [ ] 2. Classify EVERY tool: safe (reads, cart prep) or forbidden (orders, payment, account, destructive). Unsure = forbidden
- [ ] 3. Create cartguard/providers/<id>.py (ProviderSpec: official https URL, allowed_hosts, playbook, preconditions)
- [ ] 4. Register in cartguard/providers/__init__.py
- [ ] 5. Update tests: EXPECTED_SAFE and MUST_FORBID snapshots, happy-path script, order-tool entry in integration scenarios
- [ ] 6. make check && make mutation
- [ ] 7. Set status honestly: experimental until a real login was used end to end
```

## Rules

- Does a write tool overwrite state (replace the whole cart)? Add a `preconditions` entry and say so in the playbook.
- The playbook names only this platform's tools and the real call order from the vendor docs.
- `verification` states exactly what was and was not tested.
- Do not add config keys carrying tool names.
