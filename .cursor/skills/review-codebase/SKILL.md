---
name: review-codebase
description: Performs a production-readiness review of the CartGuard repository covering code quality, tests, CI, secrets, dependencies, and documentation. Use when asked to review the codebase, prepare a release, or check the repo before pushing or publishing.
disable-model-invocation: true
---

# Review the codebase

## Workflow

```
- [ ] 1. Run `make check` and record results
- [ ] 2. Secrets scan
- [ ] 3. Code review
- [ ] 4. Tests and CI review
- [ ] 5. Docs and repo hygiene
- [ ] 6. Guardrail review (apply the `review-agent-guardrails` skill)
```

## 1. Checks
`make check` and `make mutation` must pass. Note test count and any skips.

## 2. Secrets scan
- `git ls-files` must not include `.env`, `.mcp-auth`, `*.db`, `.adk/`, or `.venv/`.
- Search tracked files for key-like strings: `rg -n "AIza|GOOGLE_API_KEY=.{8,}|Bearer |gho_|sk-" $(git ls-files)`.
- `.env.example` must hold placeholders only.

## 3. Code
- Type hints on public functions; no bare `except`; no `print` (use `logging`).
- Config comes from `cartguard/config.py`; no hard-coded model or URL outside provider specs and defaults.
- Nothing logs tool args or responses.
- Dependencies in `pyproject.toml` are minimal and bounded sensibly.

## 4. Tests and CI
- Tests need no network or API key.
- Every forbidden tool of every provider has a negative test (unit and scenario).
- `make mutation` catches all mutants.
- `.github/workflows/ci.yml` runs lint, format check, tests (all supported Python versions) and the mutation check.

## 5. Docs and hygiene
- README quick start works as written (try it in a clean venv if time allows).
- README claims match reality: no feature described that does not exist; limits are in `docs/THREAT_MODEL.md`.
- `LICENSE`, `SECURITY.md`, `CONTRIBUTING.md`, `AGENTS.md`, `docs/` present and accurate. Provider status labels (supported / experimental / planned) match how each was really verified.
- No stray files (`.DS_Store`, caches, nested `.git` folders).

## Output

```markdown
## Codebase review
**Verdict:** READY | NOT READY
**Checks:** <pass/fail, test count>
### 🔴 Must fix
### 🟡 Should fix
### 🟢 Nice to have
```
Cite `file:line` for every finding. Do not fix without being asked; list fixes instead.
