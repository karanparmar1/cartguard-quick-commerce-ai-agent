#!/usr/bin/env python
"""Prove the test-suite actually protects the guardrails.

Each "mutant" deliberately breaks one safety property (for example allowlists ``checkout`` or
removes the tool filter). The suite must FAIL for every mutant. A mutant that survives means a
guardrail is not really tested. Source files are always restored.

    python scripts/mutation_check.py        (or: make mutation)
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

MUTANTS: list[tuple[str, str, str, str]] = [
    (
        "runtime callback stops blocking non-allowlisted tools",
        "cartguard/guardrails.py",
        "if name not in self.allowed:",
        "if False:",
    ),
    (
        "tool_filter removed from the MCP toolset",
        "cartguard/agent.py",
        "tool_filter=list(spec.safe_tools),",
        "tool_filter=None,",
    ),
    (
        "precondition (read cart before replacing it) disabled",
        "cartguard/guardrails.py",
        "if missing:",
        "if False:",
    ),
    (
        "create_order added to the Zepto allowlist",
        "cartguard/providers/zepto.py",
        '"update_cart",\n    ),',
        '"update_cart",\n        "create_order",\n    ),',
    ),
    (
        "checkout added to the Instamart allowlist",
        "cartguard/providers/swiggy_instamart.py",
        '"update_cart",  # mutating',
        '"checkout",\n        "update_cart",  # mutating',
    ),
    (
        "per-turn tool-call budget disabled",
        "cartguard/guardrails.py",
        "if calls > self.max_calls_per_turn:",
        "if False:",
    ),
    (
        "MCP host pinning disabled",
        "cartguard/config.py",
        "if host in spec.allowed_hosts or settings.allow_custom_mcp_host:",
        "if True:",
    ),
    (
        "per-turn 'seen tools' state never recorded",
        "cartguard/guardrails.py",
        "state[STATE_SEEN] = [*seen, name]",
        "pass",
    ),
    (
        "gateway no longer checks calls against the read-only list",
        "cartguard/compare/gateway.py",
        "if tool not in self.spec.read_only_tools:",
        "if False:",
    ),
    (
        "gateway toolset exposes the full allowlist instead of read-only tools",
        "cartguard/compare/gateway.py",
        "tool_filter=list(self.spec.read_only_tools),",
        "tool_filter=list(self.spec.safe_tools),",
    ),
    (
        "provider validation lets write-named tools into read_only_tools",
        "cartguard/providers/base.py",
        "if writers:",
        "if False:",
    ),
    (
        "update_cart added to Zepto's read-only tools",
        "cartguard/providers/zepto.py",
        '"list_saved_addresses",\n        "view_cart",\n    ),',
        '"list_saved_addresses",\n        "view_cart",\n        "update_cart",\n    ),',
    ),
    (
        "Zepto parser accepts non-integer prices",
        "cartguard/compare/zepto.py",
        "if not all(type(v) is int for v in (price, mrp, stock)):",
        "if False:",
    ),
    (
        "Instamart rupees no longer converted to paise (100x price error)",
        "cartguard/compare/instamart.py",
        "paise = Decimal(str(value)) * 100",
        "paise = Decimal(str(value)) * 1",
    ),
    (
        "Instamart default address used even when the platform needs clarification",
        "cartguard/compare/instamart.py",
        'and resolution.get("needsUserClarification") is False',
        "and True",
    ),
    (
        "Instamart treats items as in stock regardless of the platform's flags",
        "cartguard/compare/instamart.py",
        "in_stock=all(flag is True for flag in flags),",
        "in_stock=True,",
    ),
    (
        "matcher treats products with different pack sizes as the same",
        "cartguard/compare/matching.py",
        "if pack_a is None or pack_b is None or pack_a != pack_b:",
        "if pack_a is None or pack_b is None:",
    ),
    (
        "matcher treats products with different variant words as the same",
        "cartguard/compare/matching.py",
        'return "likely" if not only_a and not only_b else None',
        'return "likely"',
    ),
    (
        "matcher ignores a brand that disagrees",
        "cartguard/compare/matching.py",
        "if a.brand and b.brand and tokens(a.brand) != tokens(b.brand):",
        "if False:",
    ),
    (
        "comparison names an out-of-stock offer as cheapest",
        "cartguard/compare/comparison.py",
        "stocked = [o for o in self.best_by_provider().values() if o.in_stock]",
        "stocked = list(self.best_by_provider().values())",
    ),
    (
        "partial word matches are compared as if they were full matches",
        "cartguard/compare/matching.py",
        "if hits == len(wanted):",
        "if hits:",
    ),
    (
        "matcher ignores a clearly different MRP",
        "cartguard/compare/matching.py",
        "if verdict is None or not _mrp_disagrees(a, b):",
        "if verdict is None or True:",
    ),
    (
        "cart validator accepts an out-of-range quantity",
        "cartguard/cart/validate.py",
        "if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1 or qty > _MAX_QTY:",
        "if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:",
    ),
    (
        "agent cart writes allowed without a snapshot id",
        "cartguard/guardrails.py",
        "if not state.get(STATE_SNAPSHOT_ID):",
        "if False:",
    ),
]


def run_suite() -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-x", "--no-header", "-p", "no:cacheprovider"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )


def main() -> int:
    baseline = run_suite()
    if baseline.returncode != 0:
        print("Baseline suite is failing; fix it before running mutation checks.")
        return 2
    survived = 0
    for label, rel, old, new in MUTANTS:
        path = ROOT / rel
        original = path.read_text()
        if old not in original:
            print(f"SKIPPED   {label}: pattern not found in {rel} (update the mutant)")
            survived += 1
            continue
        with tempfile.NamedTemporaryFile(delete=False) as backup:
            shutil.copy(path, backup.name)
        try:
            path.write_text(original.replace(old, new, 1))
            caught = run_suite().returncode != 0
        finally:
            shutil.copy(backup.name, path)
            Path(backup.name).unlink(missing_ok=True)
        print(f"{'CAUGHT  ' if caught else 'SURVIVED'}  {label}")
        survived += 0 if caught else 1
    print(f"\n{len(MUTANTS) - survived}/{len(MUTANTS)} mutants caught.")
    return 1 if survived else 0


if __name__ == "__main__":
    raise SystemExit(main())
