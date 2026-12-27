"""Decides what to show: blends the photo with any words, sets a cut-off, and orders the results."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Literal

import numpy as np

from dhoondo.embedder import Embedder, normalize
from dhoondo.index import Filters, Hit, ProductIndex

SHOWN = 36
PLACES_PER_BRAND = 3
# The best match may be the very product in the photo, which scores far above anything that is only
# similar. If it set the bar, it could be the only result. So the fifth best sets it.
BAR_POSITION = 5
# How much the words count when someone adds both a photo and words. From evals/run.py --compare.
TEXT_WEIGHT = 0.5

Sort = Literal["match", "price_low", "price_high"]
Kind = Literal["photo", "words", "both"]


@dataclass(frozen=True)
class Cutoff:
    """`strong`: a best score below this means we have nothing close, and the site says so.
    `share`: products scoring under this share of the fifth-best score are left out."""

    strong: float
    share: float


# Each kind of search scores on its own scale: a good photo match is about 0.8, a good word match
# only about 0.1. The photo's `strong` comes from evals/run.py --compare, the rest from looking at
# where the wrong type of product starts to appear.
CUTOFFS: dict[Kind, Cutoff] = {
    "photo": Cutoff(strong=0.75, share=0.85),
    "words": Cutoff(strong=0.05, share=0.7),
    "both": Cutoff(strong=0.5, share=0.85),
}


@dataclass
class Results:
    hits: list[Hit]
    confident: bool
    brands: list[dict]


def blend(photo: np.ndarray | None, text: np.ndarray | None, weight: float) -> np.ndarray:
    """ "Like this photo, but brown": a point between the photo and the words."""
    if photo is None and text is None:
        raise ValueError("a search needs a photo, some words, or both")
    if photo is None:
        return text
    if text is None:
        return photo
    return normalize((1 - weight) * photo + weight * text)


def rank(hits: list[Hit], sort: Sort, kind: Kind) -> Results:
    """Sorting by price only ever reorders good matches, so the cheapest result is still similar."""
    if not hits:
        return Results([], False, [])
    cutoff, best = CUTOFFS[kind], hits[0].score
    bar = hits[min(BAR_POSITION, len(hits)) - 1].score * cutoff.share
    shown = _fair_places([hit for hit in hits if hit.score >= bar])
    if sort != "match":
        shown.sort(key=lambda h: h.product["price"], reverse=sort == "price_high")
    return Results(shown, best >= cutoff.strong, _brand_summary(shown))


def _fair_places(hits: list[Hit]) -> list[Hit]:
    """Fills the page with the best matches, but every brand that has good ones gets a few places.

    Without this, a brand with 250 shoes pushes out one with 30, and there is nothing to compare.
    """
    seen, reserved, others = Counter(), [], []
    for hit in hits:
        seen[hit.product["brand"]] += 1
        mine = reserved if seen[hit.product["brand"]] <= PLACES_PER_BRAND else others
        mine.append(hit)
    return sorted((reserved + others)[:SHOWN], key=lambda hit: -hit.score)


def _brand_summary(hits: list[Hit]) -> list[dict]:
    """Per brand: how many similar products and the lowest price. This is the price comparison."""
    prices = defaultdict(list)
    names = {}
    for hit in hits:
        prices[hit.product["brand"]].append(hit.product["price"])
        names[hit.product["brand"]] = hit.product["brand_name"]
    rows = [
        {"brand": key, "name": names[key], "count": len(values), "from_price": min(values)}
        for key, values in prices.items()
    ]
    return sorted(rows, key=lambda row: row["from_price"])


class Searcher:
    def __init__(self, index: ProductIndex, embedder: Embedder) -> None:
        self._index = index
        self._embedder = embedder

    def run(self, photo, text: str, filters: Filters, sort: Sort) -> Results:
        photo_vector = self._embedder.images([photo])[0] if photo is not None else None
        text_vector = self._embedder.texts([text])[0] if text else None
        query = blend(photo_vector, text_vector, TEXT_WEIGHT)
        kind = "words" if photo is None else "both" if text else "photo"
        return rank(self._index.search(query, filters, per_brand=SHOWN), sort, kind)
