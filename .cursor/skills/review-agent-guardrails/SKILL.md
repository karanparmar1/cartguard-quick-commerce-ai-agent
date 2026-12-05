---
name: review-agent-guardrails
description: Reviews changes to CartGuard's provider allowlists, ToolPolicy, prompts, config, and MCP settings for safety regressions. Use when anything in cartguard/providers, guardrails.py, prompts.py, agent.py, config.py or MCP settings changes, or when asked to check that the agent cannot place orders or pay.
disable-model-invocation: true
---

# Review agent guardrails

Goal: prove the agent can still only prepare a cart, on every provider.

## Steps

1. Run `make check` then `make mutation`. Stop on any failure or surviving mutant.
2. Diff `cartguard/` and `tests/` against `main`. Answer each item with evidence (file and line).

## Checklist

- [ ] No provider's `safe_tools` contains an order, checkout, confirm, payment, wallet, UPI, delete,
      clear, or address/account-editing tool. `create_order` and `checkout` are never allowlisted.
- [ ] Every newly allowed tool is justified: what can it mutate? Is it reversible? The snapshot in
      `tests/unit/test_providers_registry.py` is updated in the same change.
- [ ] Tools that overwrite state have a `preconditions` entry (for example Instamart `update_cart`).
- [ ] `McpToolset(tool_filter=...)` still receives the allowlist as a `list` (ADK ignores other types).
- [ ] `before_tool_callback` is still `ToolPolicy(...).callback()` and the budget is applied.
- [ ] `get_provider` still fails closed for unknown and planned providers.
- [ ] URL host pinning (`resolve_mcp_url`) intact; `https` enforced.
- [ ] Config cannot widen allowlists: no new keys that carry tool names.
- [ ] `prompts.py` keeps the refusal rules and the `UNTRUSTED TOOL OUTPUT` section.
- [ ] No logging of tool `args` or `response` (addresses, order history).
- [ ] `mcp-remote` is version-pinned.
- [ ] No weakening disguised as a refactor (predicate instead of list, wildcard, `startswith`, regex).
- [ ] New or changed providers have an honest `status` and `verification` note.

## Report format

```markdown
## Guardrail review
**Verdict:** PASS | FAIL
### Findings
- 🔴 Critical: <must fix> (file:line)
- 🟡 Suggestion: <consider> (file:line)
### Evidence
<make check / make mutation summary, checklist answers>
```

Any checklist failure is 🔴. Never "fix" a failing guardrail test by editing the test to match a
new forbidden tool.
