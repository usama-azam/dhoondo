"""Measures how well the site finds products from photos it has never seen.

The shops give us free answer keys:
- They photograph each product several times. We index the first photo, search with another one,
  and see whether the same product comes back.
- Some sell one design in several colours. We search with one colour's photo plus another colour's
  name, and see whether that other colour comes back.
- They also sell things we leave out, such as caps. Those should score low.

    python evals/run.py            measure the settings in use
    python evals/run.py --compare  also compare the options we chose between
    python evals/run.py --check    fail if quality is below the floors
"""

import argparse
import io
import json
import re
import sqlite3
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

from dhoondo.embedder import Embedder
from dhoondo.feeds import load_brands, load_saved
from dhoondo.index import Hit, ProductIndex, connect
from dhoondo.ingest import download
from dhoondo.search import CUTOFFS, TEXT_WEIGHT, blend, rank
from dhoondo.settings import get_settings
from dhoondo.taxonomy import categorise

RESULTS = Path(__file__).parent / "results.json"
QUERIES_PER_BRAND = 30
OFF_TOPIC = 40
SEED = 7
FLOORS = {"same_product_at_10": 0.80, "group_at_10": 0.90}


class Photos:
    """Photo address -> vector, kept in a file so a second run takes seconds."""

    def __init__(self, path: Path, embedder: Embedder, client: httpx.Client) -> None:
        self._db = sqlite3.connect(path)
        self._db.execute("create table if not exists v(url text primary key, vec blob)")
        self._embedder = embedder
        self._client = client

    def vectors(self, urls: list[str], change=None, tag: str = "") -> np.ndarray:
        """`change` alters each photo before embedding; `tag` names the change in the cache."""
        missing = [url for url in dict.fromkeys(urls) if self._read(url + tag) is None]
        with ThreadPoolExecutor(6) as pool:
            for start in range(0, len(missing), 16):
                batch = missing[start : start + 16]
                photos = list(pool.map(lambda url: download(self._client, url), batch))
                if any(photo is None for photo in photos):
                    raise SystemExit("a photo didn't download; run again to carry on")
                if change:
                    photos = [change(photo, start + i) for i, photo in enumerate(photos)]
                for url, vector in zip(batch, self._embedder.images(photos), strict=True):
                    blob = vector.astype(np.float32).tobytes()
                    self._db.execute("insert or replace into v values (?, ?)", (url + tag, blob))
                self._db.commit()
        return np.array([self._read(url + tag) for url in urls])

    def _read(self, key: str) -> np.ndarray | None:
        row = self._db.execute("select vec from v where url = ?", (key,)).fetchone()
        return np.frombuffer(row[0], dtype=np.float32) if row else None


def like_a_phone(photo: Image.Image, seed: int) -> Image.Image:
    """Roughly what a shopper's own photo looks like: tilted, off-centre, dim, soft, squeezed."""
    rng = np.random.default_rng([SEED, seed])
    photo = photo.rotate(rng.uniform(-10, 10), expand=True, fillcolor=(120, 110, 100))
    width, height = photo.size
    left, top, right, bottom = rng.uniform(0, 0.12, 4)
    photo = photo.crop(
        (int(left * width), int(top * height), int((1 - right) * width), int((1 - bottom) * height))
    )
    photo = ImageEnhance.Brightness(photo).enhance(rng.uniform(0.6, 1.25))
    photo = ImageEnhance.Color(photo).enhance(rng.uniform(0.7, 1.2))
    photo = photo.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 1.4)))
    buffer = io.BytesIO()
    photo.save(buffer, "JPEG", quality=int(rng.integers(35, 70)))
    return Image.open(buffer).convert("RGB")


class Gallery:
    """A copy of the index in memory, so several options can be compared quickly."""

    def __init__(self, products: list[dict], vectors: np.ndarray) -> None:
        self.products = products
        self.vectors = vectors
        self.ids = np.array([p["product_id"] for p in products])
        self.groups = {p["product_id"]: p["group"] for p in products}

    def ranking(self, query: np.ndarray, group: str | None = None) -> list[int]:
        order = np.argsort(-(self.vectors @ query))
        ranked = dict.fromkeys(self.ids[order].tolist())
        return [p for p in ranked if group is None or self.groups[p] == group]

    def measure(self, queries: np.ndarray, wanted: list[dict], same_type: bool = False) -> dict:
        """`same_type` keeps only the wanted type of product, as the VLM's answer does."""
        ranks, same_group = [], []
        for query, product in zip(queries, wanted, strict=True):
            ranking = self.ranking(query, product["group"] if same_type else None)
            ranks.append(ranking.index(product["product_id"]) + 1)
            same_group.append(np.mean([self.groups[p] == product["group"] for p in ranking[:10]]))
        ranks = np.array(ranks)
        return {
            "same_product_at_1": _round(np.mean(ranks <= 1)),
            "same_product_at_5": _round(np.mean(ranks <= 5)),
            "same_product_at_10": _round(np.mean(ranks <= 10)),
            "mrr": _round(np.mean(1 / ranks)),
            "group_at_10": _round(np.mean(same_group)),
        }

    def brands_shown(self, query: np.ndarray, wanted: dict) -> int:
        """How many brands a visitor gets to compare, once the VLM has set the type and gender."""
        scores = self.vectors @ query
        hits = [
            Hit(float(scores[i]), self.products[i])
            for i in np.argsort(-scores)
            if all(self.products[i][name] == wanted[name] for name in ("group", "gender"))
        ]
        return len(rank(hits, "match", "photo").brands)


def _round(value: float) -> float:
    return round(float(value), 3)


def pick_queries(products: list[dict], photo: int) -> list[dict]:
    """The same number from every brand, so a big brand can't hide a weak one."""
    rng = np.random.default_rng(SEED)
    chosen = []
    for brand in sorted({p["brand"] for p in products}):
        own = [p for p in products if p["brand"] == brand and len(p["images"]) > photo]
        own.sort(key=lambda p: p["product_id"])
        chosen += [own[i] for i in rng.permutation(len(own))[:QUERIES_PER_BRAND]]
    return chosen


def colour_pairs(products: list[dict]) -> list[tuple[dict, dict]]:
    """Two colours of one design. Ndure ends each product's address with the colour name."""
    designs = defaultdict(list)
    for product in products:
        colour = re.sub(r"[^a-z0-9]+", "-", product["colour"].lower())
        if product["brand"] == "ndure" and colour and product["url"].endswith("-" + colour):
            designs[product["url"].removesuffix(colour)].append(product)
    return [(d[0], d[1]) for d in designs.values() if len(d) > 1]


def off_topic_photos() -> list[str]:
    settings = get_settings()
    found = []
    for feed in load_saved(load_brands(settings.brands_file), settings.data_dir / "feeds"):
        for raw in feed.products.values():
            skipped = categorise(raw["product_type"], raw["title"], raw["tags"]) is None
            named = re.search(
                r"\b(cap|sock|belt|wallet|bag|ihram|muffler|shawl)s?\b", raw["title"], re.I
            )
            if skipped and named and raw["images"]:
                found.append(raw["images"][0]["src"])
    return found[:OFF_TOPIC]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    key = settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
    index = ProductIndex(connect(settings.qdrant_url, key, str(settings.data_dir / "qdrant")))
    embedder = Embedder(settings.model_dir, threads=settings.model_threads)
    client = httpx.Client(headers={"User-Agent": settings.crawler_user_agent}, timeout=30)
    photos = Photos(settings.data_dir / "eval.db", embedder, client)

    gallery = Gallery(*index.vectors())
    index.close()
    asked = pick_queries(gallery.products, photo=1)
    urls = [p["images"][1] for p in asked]
    clean, phone = photos.vectors(urls), photos.vectors(urls, like_a_phone, "#phone")
    results = {
        "products": len(set(gallery.ids.tolist())),
        "queries": len(asked),
        "another_photo": gallery.measure(clean, asked),
        "phone_photo": gallery.measure(phone, asked),
        "brands_per_search": _round(
            np.mean([gallery.brands_shown(q, p) for q, p in zip(phone, asked, strict=True)])
        ),
    }

    best = (phone @ gallery.vectors.T).max(1)
    cutoff = CUTOFFS["photo"].strong
    results["confidence"] = {"cutoff": cutoff, "real_items_above": _round(np.mean(best >= cutoff))}
    strange = off_topic_photos()
    if strange:
        best_strange = (photos.vectors(strange) @ gallery.vectors.T).max(1)
        results["confidence"] |= {
            "off_topic": len(strange),
            "off_topic_above": _round(np.mean(best_strange >= cutoff)),
        }

    pairs = colour_pairs(gallery.products)
    first = photos.vectors([a["images"][0] for a, _ in pairs])
    words = embedder.texts([b["colour"] for _, b in pairs])

    def change_colour(weight: float) -> dict:
        blended = [blend(v, w, weight) for v, w in zip(first, words, strict=True)]
        ranks = []
        for query, (shown, wanted) in zip(blended, pairs, strict=True):
            # The photo belongs to an indexed product here. A shopper's own photo never does.
            ranking = [p for p in gallery.ranking(query) if p != shown["product_id"]]
            ranks.append(ranking.index(wanted["product_id"]) + 1)
        ranks = np.array(ranks)
        return {"at_1": _round(np.mean(ranks <= 1)), "at_5": _round(np.mean(ranks <= 5))}

    results["change_colour"] = {"pairs": len(pairs)} | change_colour(TEXT_WEIGHT)

    if args.compare:
        results["options"] = compare(gallery, photos, change_colour, phone, asked, strange)

    print(json.dumps(results, indent=2))
    if args.check:
        failed = [n for n, floor in FLOORS.items() if results["phone_photo"][n] < floor]
        print("below the floor:", failed or "nothing")
        return 1 if failed else 0
    RESULTS.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0


def compare(gallery: Gallery, photos: Photos, change_colour, phone, phone_asked, strange) -> dict:
    """The choices behind the current settings."""
    # One or two indexed photos per product, asked with a third photo that neither has seen.
    several = [p for p in gallery.products if len(p["images"]) > 2]
    asked = pick_queries(several, photo=2)
    queries = photos.vectors([p["images"][2] for p in asked])
    seconds = photos.vectors([p["images"][1] for p in several])
    double = Gallery(gallery.products + several, np.vstack([gallery.vectors, seconds]))

    options = {
        "phone_photo_with_right_type": gallery.measure(phone, phone_asked, same_type=True),
        "one_photo_indexed": gallery.measure(queries, asked),
        "two_photos_indexed": double.measure(queries, asked),
        "text_weight": {str(w): change_colour(w) for w in (0.0, 0.2, 0.35, 0.5, 0.65, 0.8)},
    }
    if strange:
        best = (phone @ gallery.vectors.T).max(1)
        odd = (photos.vectors(strange) @ gallery.vectors.T).max(1)
        options["cutoff"] = {
            str(c): {
                "real_above": _round(np.mean(best >= c)),
                "off_topic_above": _round(np.mean(odd >= c)),
            }
            for c in (0.6, 0.65, 0.7, 0.75, 0.8, 0.85)
        }
    return options


if __name__ == "__main__":
    sys.exit(main())
