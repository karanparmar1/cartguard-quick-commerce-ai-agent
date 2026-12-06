"""Human-readable cart diffs (no ids unless needed)."""

from __future__ import annotations

from .models import CartLine, CartSnapshot


def format_snapshot_summary(snap: CartSnapshot) -> str:
    if not snap.lines:
        return "(empty cart)"
    lines = []
    for ln in sorted(snap.lines, key=lambda line: line.label.lower() or line.product_id):
        label = ln.label or "item"
        lines.append(f"  {ln.quantity} x {label}")
    return "\n".join(lines)


def format_line_diff(before: CartSnapshot, after: CartSnapshot) -> list[str]:
    """Describe quantity changes between two snapshots."""

    def index(snap: CartSnapshot) -> dict[tuple[str, str], CartLine]:
        return {(ln.product_id, ln.secondary_id): ln for ln in snap.lines}

    a, b = index(before), index(after)
    keys = sorted(set(a) | set(b))
    out: list[str] = []
    for key in keys:
        left, right = a.get(key), b.get(key)
        if left and right and left.quantity == right.quantity:
            continue
        label = (left or right).label or "item"
        if left and not right:
            out.append(f"  removed {left.quantity} x {label}")
        elif right and not left:
            out.append(f"  added {right.quantity} x {label}")
        else:
            out.append(f"  {label}: {left.quantity} -> {right.quantity}")
    return out or ["  (no line changes)"]
