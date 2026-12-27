"""Keeps the index in step with the brands' shops. Run daily: python -m dhoondo.ingest

Only new photos are downloaded and embedded, which is the slow part. Price and size changes just
update the stored details, and products that sold out or disappeared are removed.
"""

import argparse
import io
import logging
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx
import numpy as np
from PIL import Image

from dhoondo.catalog import Product, parse_feed, sized
from dhoondo.embedder import Embedder
from dhoondo.feeds import Feed, fetch_all, load_brands, load_saved
from dhoondo.images import flatten
from dhoondo.index import ProductIndex, connect, now, point_id
from dhoondo.settings import get_settings

log = logging.getLogger(__name__)

IMAGES_PER_PRODUCT = 1
DOWNLOAD_WIDTH = 448
DOWNLOADS_AT_ONCE = 6
EMBED_BATCH = 16
# If a shop suddenly lists under half of what we hold, its feed is probably broken.
MIN_KEPT_SHARE = 0.5


@dataclass
class Report:
    brand: str
    listed: int = 0
    kept: int = 0
    added: int = 0
    updated: int = 0
    removed: int = 0
    failed_images: int = 0
    note: str = ""


def download(client: httpx.Client, url: str) -> Image.Image | None:
    for attempt in range(3):
        try:
            response = client.get(sized(url, DOWNLOAD_WIDTH))
            if response.status_code == 429 or response.status_code >= 500:
                time.sleep(2 ** (attempt + 1))
                continue
            response.raise_for_status()
            return flatten(Image.open(io.BytesIO(response.content)))
        except (httpx.HTTPError, OSError) as error:
            log.warning("photo failed: %s (%r)", url, error)
    return None


def _batches(items: list, size: int) -> Iterator[list]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _wanted(products: list[Product]) -> dict[str, tuple[str, dict]]:
    """Point id -> (photo address, details) for everything that should be in the index."""
    return {
        point_id(image): (image, product.payload())
        for product in products
        for image in product.images[:IMAGES_PER_PRODUCT]
    }


def sync_brand(feed: Feed, index: ProductIndex, embedder: Embedder, client: httpx.Client) -> Report:
    products = parse_feed(feed)
    report = Report(feed.brand.key, listed=len(feed.products), kept=len(products))
    wanted = _wanted(products)
    stored = index.payloads(feed.brand.key)
    seen_at = now()

    new = [(key, *wanted[key]) for key in wanted.keys() - stored.keys()]
    with ThreadPoolExecutor(DOWNLOADS_AT_ONCE) as pool:
        for batch in _batches(new, EMBED_BATCH):
            photos = pool.map(lambda row: download(client, row[1]), batch)
            ready = [(row, photo) for row, photo in zip(batch, photos, strict=True) if photo]
            report.failed_images += len(batch) - len(ready)
            if not ready:
                continue
            vectors = embedder.images([photo for _, photo in ready])
            index.add(
                [row[0] for row, _ in ready],
                np.asarray(vectors),
                [row[2] | {"seen_at": seen_at} for row, _ in ready],
            )
            report.added += len(ready)

    for key in wanted.keys() & stored.keys():
        payload = wanted[key][1]
        if any(stored[key].get(name) != value for name, value in payload.items()):
            index.update_payload(key, payload | {"seen_at": seen_at})
            report.updated += 1

    gone = list(stored.keys() - wanted.keys())
    if not feed.complete:
        report.note = "feed incomplete, removed nothing"
    elif stored and len(wanted) < len(stored) * MIN_KEPT_SHARE:
        report.note = f"only {len(wanted)} of {len(stored)} still listed, removed nothing"
    else:
        index.remove(gone)
        report.removed = len(gone)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brand", action="append", help="only this brand (can be repeated)")
    parser.add_argument("--saved", type=Path, help="use saved feed pages from this folder")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    settings = get_settings()
    key = settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
    index = ProductIndex(connect(settings.qdrant_url, key, str(settings.data_dir / "qdrant")))
    index.create(on_server=bool(settings.qdrant_url))
    brands = load_brands(settings.brands_file)

    active = {b.key for b in brands if b.enabled}
    for brand in {p["brand"] for p in index.payloads().values()} - active:
        index.remove(list(index.payloads(brand)))
        log.info("%s is no longer enabled, removed its products", brand)

    chosen = [b for b in brands if not args.brand or b.key in args.brand]
    embedder = Embedder(settings.model_dir, threads=settings.model_threads)
    agent = settings.crawler_user_agent
    healthy = True
    with httpx.Client(headers={"User-Agent": agent}, timeout=30) as client:
        feeds = load_saved(chosen, args.saved) if args.saved else fetch_all(chosen, agent)
        for feed in feeds:
            report = sync_brand(feed, index, embedder, client)
            log.info("%s", asdict(report))
            healthy = healthy and (bool(args.saved) or not report.note)
    index.close()
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main())
