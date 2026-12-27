"""Collects raw products from each brand's public Shopify feed.

It asks for one page at a time, says honestly who it is, and waits when told to. Shopify limits
unsigned bots across all its stores together, so if one brand keeps refusing, the rest are left
alone too. docs/OPERATIONS.md explains the signed requests that lift this limit.
"""

import json
import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import yaml

log = logging.getLogger(__name__)

PAGE_SIZE = 250
MAX_PAGES = 20
DELAY_SECONDS = 2.5
TRIES = 3
MAX_WAIT_SECONDS = 90


@dataclass(frozen=True)
class Collection:
    handle: str
    gender: str


@dataclass(frozen=True)
class Brand:
    key: str
    name: str
    domain: str
    collections: list[Collection]
    enabled: bool = True


@dataclass
class Feed:
    """Everything one brand returned. `complete` is False if any page failed."""

    brand: Brand
    products: dict[int, dict] = field(default_factory=dict)
    genders: dict[int, str] = field(default_factory=dict)
    complete: bool = True
    refused: bool = False

    def add(self, products: list[dict], gender: str) -> None:
        for product in products:
            self.products.setdefault(product["id"], product)
            self.genders.setdefault(product["id"], gender)


def load_brands(path: Path) -> list[Brand]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))["brands"]
    return [
        Brand(
            key=key,
            name=item["name"],
            domain=item["domain"],
            collections=[Collection(**c) for c in item["collections"]],
            enabled=item.get("enabled", True),
        )
        for key, item in raw.items()
    ]


class Refused(Exception):
    """The shop's host told us to slow down and kept saying so after we waited."""


def _wait_time(response: httpx.Response, attempt: int) -> float:
    asked = response.headers.get("retry-after", "")
    return min(float(asked) if asked.isdigit() else 2.0**attempt, MAX_WAIT_SECONDS)


def _get_page(client: httpx.Client, url: str, page: int) -> list[dict]:
    for attempt in range(1, TRIES + 1):
        last_try = attempt == TRIES
        try:
            response = client.get(url, params={"limit": PAGE_SIZE, "page": page})
        except httpx.TransportError:
            if last_try:
                raise
            time.sleep(2.0**attempt)
            continue
        if response.status_code == 429 and last_try:
            raise Refused(url)
        if (response.status_code == 429 or response.status_code >= 500) and not last_try:
            wait = _wait_time(response, attempt)
            log.info("%s for %s page %s, waiting %.0fs", response.status_code, url, page, wait)
            time.sleep(wait)
            continue
        response.raise_for_status()
        return response.json()["products"]
    raise AssertionError("the last try always returns or raises")


def fetch_brand(client: httpx.Client, brand: Brand, delay: float = DELAY_SECONDS) -> Feed:
    feed = Feed(brand)
    for collection in brand.collections:
        url = f"https://{brand.domain}/collections/{collection.handle}/products.json"
        try:
            for page in range(1, MAX_PAGES + 1):
                products = _get_page(client, url, page)
                feed.add(products, collection.gender)
                time.sleep(delay)
                if len(products) < PAGE_SIZE:
                    break
        except Refused:
            feed.complete = False
            feed.refused = True
            break
        except (httpx.HTTPError, KeyError, ValueError) as error:
            log.error("%s/%s failed: %r", brand.key, collection.handle, error)
            feed.complete = False
    log.info("%s: %s products, complete=%s", brand.key, len(feed.products), feed.complete)
    return feed


def fetch_all(brands: list[Brand], user_agent: str) -> Iterator[Feed]:
    """Yields each brand as it finishes, so one slow brand doesn't hold up the rest."""
    with httpx.Client(
        headers={"User-Agent": user_agent}, timeout=45, follow_redirects=True
    ) as client:
        for brand in brands:
            if not brand.enabled:
                continue
            feed = fetch_brand(client, brand)
            yield feed
            if feed.refused:
                log.error("the shops' host is refusing us, stopping until the next run")
                return


def load_saved(brands: list[Brand], folder: Path) -> Iterator[Feed]:
    """Reads feed pages saved earlier as <brand>.<collection>.json, without visiting any shop."""
    for brand in brands:
        # A saved page is only part of what the shop sells, so it must never cause removals.
        feed = Feed(brand, complete=False)
        for collection in brand.collections:
            path = folder / f"{brand.key}.{collection.handle}.json"
            if path.exists():
                feed.add(
                    json.loads(path.read_text(encoding="utf-8"))["products"], collection.gender
                )
        if brand.enabled and feed.products:
            yield feed
