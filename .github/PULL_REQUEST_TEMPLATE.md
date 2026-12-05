## What and why

<!-- One or two sentences. -->

## Checklist

- [ ] `make check` passes (and `make mutation` if guardrails or providers changed)
- [ ] Provider allowlists unchanged, **or** justified below with the snapshot in `tests/unit/test_providers_registry.py` updated
- [ ] No checkout/payment/order tool (for example `create_order`, `checkout`) was added to any allowlist
- [ ] No secrets, tokens, order history or screenshots of traces included
- [ ] README / docs updated if behaviour changed

## Allowlist changes (if any)

<!-- Tool name, why it is safe, what it can mutate. -->
