# Security policy

## Reporting a vulnerability

Please do **not** open a public issue for security problems. Use GitHub's
[private vulnerability reporting](../../security/advisories/new) on this repository,
or contact the maintainer through the email on their GitHub profile.

Expect an acknowledgement within a few days. This is a personal project, so there is
no formal SLA.

## Scope

In scope: provider allowlists and the runtime policy, prompt-injection handling, secret handling,
and dependency pinning. See [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).

Not in scope: the platforms' own services (Zepto, Swiggy), and exposing `adk web` to untrusted networks
(it is a development UI).

## Handling secrets

- Keep `GOOGLE_API_KEY` in `.env` (git-ignored). Rotate it immediately if it was ever committed.
- `mcp-remote` stores platform OAuth tokens under `~/.mcp-auth`. Do not copy that folder into the repo.
- Do not share ADK traces or screenshots: they can include order history and addresses.
