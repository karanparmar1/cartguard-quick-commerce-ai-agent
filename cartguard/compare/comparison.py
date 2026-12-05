"""Side-by-side comparison of the same product across apps. Pure, deterministic, no model.

Only offers that fit the search words are compared. Offers are grouped only when
``same_product`` proves it (same readable pack, same name words). Everything else stays visible
in its own row or in "other results"; nothing is dropped and no price is estimated.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .matching import Confidence, relevance, same_product
from .models import Offer, SearchResult, format_rupees


@dataclass(frozen=True)
class MatchGroup:
    offers: tuple[Offer, ...]
    confidence: Confidence | None  # None: nothing else matched this offer

    @property
    def providers(self) -> tuple[str, ...]:
        return tuple(sorted({o.provider for o in self.offers}))

    def best_by_provider(self) -> dict[str, Offer]:
        """Per app: the in-stock offer with the lowest shelf price, else any out-of-stock one."""
        best: dict[str, Offer] = {}
        for offer in self.offers:
            current = best.get(offer.provider)
            if current is None or _cheaper(offer, current):
                best[offer.provider] = offer
        return best

    def cheapest_in_stock(self) -> Offer | None:
        stocked = [o for o in self.best_by_provider().values() if o.in_stock]
        return min(stocked, key=lambda o: (o.price_paise, o.provider), default=None)

    def spread_paise(self) -> int | None:
        """Dearest minus cheapest in-stock price. Only for matched products in 2+ apps."""
        if self.confidence is None:
            return None
        prices = [o.price_paise for o in self.best_by_provider().values() if o.in_stock]
        return max(prices) - min(prices) if len(prices) >= 2 else None


def _cheaper(a: Offer, b: Offer) -> bool:
    return (not a.in_stock, a.price_paise, a.product_id) < (
        not b.in_stock,
        b.price_paise,
        b.product_id,
    )


@dataclass(frozen=True)
class Comparison:
    providers: tuple[str, ...]
    groups: tuple[MatchGroup, ...]
    others: tuple[Offer, ...]  # partial or no word match: shown, never compared
    skipped: int = 0


def group_offers(offers: Iterable[Offer]) -> list[MatchGroup]:
    members: list[list[Offer]] = []
    levels: list[Confidence | None] = []
    for offer in sorted(offers, key=lambda o: (o.provider, o.name.lower(), o.product_id)):
        for i, group in enumerate(members):
            verdict = same_product(group[0], offer)
            if verdict is not None:
                group.append(offer)
                levels[i] = "likely" if "likely" in (levels[i], verdict) else "exact"
                break
        else:
            members.append([offer])
            levels.append(None)
    return [MatchGroup(tuple(g), c) for g, c in zip(members, levels, strict=True)]


def build_comparison(results: Iterable[SearchResult], query: str) -> Comparison:
    results = list(results)
    relevant: list[Offer] = []
    others: list[Offer] = []
    for result in results:
        for offer in result.offers:
            (relevant if relevance(query, offer) == "full" else others).append(offer)
    groups = group_offers(relevant)
    groups.sort(key=_group_order)
    return Comparison(
        providers=tuple(r.provider for r in results),
        groups=tuple(groups),
        others=tuple(sorted(others, key=lambda o: (o.provider, o.name.lower()))),
        skipped=sum(r.skipped for r in results),
    )


def _group_order(group: MatchGroup) -> tuple[int, str, object, str]:
    cheapest = group.cheapest_in_stock() or group.offers[0]
    unit = cheapest.unit_price_paise
    kind = cheapest.pack.kind if cheapest.pack else "~"
    return (-len(group.providers), kind, unit if unit is not None else 0, cheapest.name.lower())


def format_comparison(
    comparison: Comparison,
    names: Mapping[str, str] | None = None,
    limit: int = 10,
) -> str:
    names = names or {}
    label = {p: names.get(p, p) for p in comparison.providers}
    if not comparison.groups:
        body = ["No product matched all the words you searched for."]
    else:
        header = ["#", "Product", "Pack", *label.values(), "Cheaper at", "Same product?"]
        rows = [tuple(header)]
        for i, group in enumerate(comparison.groups[:limit], 1):
            best = group.best_by_provider()
            shown = min((o for o in group.offers), key=lambda o: (len(o.name), o.name))
            cells = [_cell(best.get(p)) for p in comparison.providers]
            rows.append(
                (
                    str(i),
                    shown.name,
                    shown.pack_text or "-",
                    *cells,
                    _cheaper_at(group, label),
                    _match_text(group),
                )
            )
        widths = [max(len(r[c]) for r in rows) for c in range(len(rows[0]))]
        body = ["  ".join(cell.ljust(widths[c]) for c, cell in enumerate(r)).rstrip() for r in rows]
        if len(comparison.groups) > limit:
            body += ["", f"({len(comparison.groups) - limit} more not shown)"]
    footer = []
    if comparison.others:
        footer.append(
            f"{len(comparison.others)} other result(s) matched only some of your words and were "
            "not compared."
        )
    if comparison.skipped:
        footer.append(f"{comparison.skipped} result(s) could not be read and were left out.")
    footer += [
        "Item prices only. Fees and the final total are not included here.",
        "Each app is priced for the delivery location set for it. Zepto uses the location "
        "currently selected on your Zepto account, which CartGuard cannot change. Check that "
        "both apps point at the same place before trusting a difference.",
    ]
    return "\n".join([*body, "", *footer])


def _cell(offer: Offer | None) -> str:
    if offer is None:
        return "-"
    price = format_rupees(offer.price_paise)
    return price if offer.in_stock else f"{price} (out)"


def _cheaper_at(group: MatchGroup, label: Mapping[str, str]) -> str:
    if group.confidence is None:
        only = group.providers[0]
        return f"only on {label.get(only, only)}"
    cheapest = group.cheapest_in_stock()
    spread = group.spread_paise()
    if cheapest is None:
        return "out of stock everywhere"
    name = label.get(cheapest.provider, cheapest.provider)
    if spread is None:
        return f"only {name} in stock"
    return f"{name}, {format_rupees(spread)} less" if spread else "same price"


def _match_text(group: MatchGroup) -> str:
    return {None: "-", "exact": "same product", "likely": "likely same - check"}[group.confidence]
