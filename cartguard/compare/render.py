"""Plain-text table of ranked offers. Pure formatting; product ids are never shown."""

from __future__ import annotations

from .matching import relevance
from .models import SearchResult, format_rupees
from .ranking import rank_offers


def format_table(result: SearchResult, limit: int = 10, query: str | None = None) -> str:
    offers = rank_offers(result.offers, query)
    if not offers:
        return "No products found."
    show_eta = any(o.delivery_minutes for o in offers[:limit])
    header = (
        ["#", "Product", "Pack", "Price", "Per unit"] + (["ETA"] if show_eta else []) + ["Notes"]
    )
    rows = [tuple(header)]
    for i, o in enumerate(offers[:limit], 1):
        unit = o.unit_price_paise
        per_unit = f"{format_rupees(round(unit))}/{o.unit_label}" if unit is not None else "-"
        notes = []
        fit = relevance(query, o) if query else "full"
        if fit == "partial":
            notes.append("partial match")
        elif fit == "none":
            notes.append("no word match")
        if not o.in_stock:
            notes.append("OUT OF STOCK")
        if o.sponsored:
            notes.append("sponsored")
        if o.unit_price_agrees is False:
            notes.append("CHECK unit price")
        if o.discount_paise:
            notes.append(f"save {format_rupees(o.discount_paise)}")
        eta = [f"{o.delivery_minutes} min" if o.delivery_minutes else "-"] if show_eta else []
        rows.append(
            (
                str(i),
                o.name,
                o.pack_text or "-",
                format_rupees(o.price_paise),
                per_unit,
                *eta,
                ", ".join(notes),
            )
        )
    widths = [max(len(r[c]) for r in rows) for c in range(len(rows[0]))]
    lines = [
        "  ".join(cell.ljust(widths[c]) for c, cell in enumerate(row)).rstrip() for row in rows
    ]
    footer = []
    if len(offers) > limit:
        footer.append(f"({len(offers) - limit} more not shown)")
    if result.skipped:
        footer.append(f"{result.skipped} result(s) could not be read and were left out.")
    if query and any(relevance(query, o) != "full" for o in offers[:limit]):
        footer.append("Partial matches contain only some of the words you searched for.")
    footer.append("Item prices only. Fees and the final total are not included here.")
    return "\n".join([*lines, "", *footer])
