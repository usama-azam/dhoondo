"""Turns a brand's raw listing into the one clean product shape the rest of the site uses."""

import html
import re
from dataclasses import asdict, dataclass

from dhoondo.feeds import Brand, Feed
from dhoondo.taxonomy import categorise

MAX_IMAGES = 4
PRICE_RANGE = (150, 200_000)

_VAGUE_TITLES = {"ready to wear", "rtw", "footwear", "unstitched", "new arrival"}
_COLOUR_OPTION = re.compile(r"^colou?rs?$", re.I)
_SIZE_OPTION = re.compile(r"size", re.I)


@dataclass(frozen=True)
class Product:
    id: int
    brand: str
    brand_name: str
    title: str
    category: str
    group: str
    gender: str
    colour: str
    price: int
    old_price: int | None
    sizes: list[str]
    url: str
    images: list[str]

    def payload(self) -> dict:
        return asdict(self) | {"product_id": self.id}


def sized(image_url: str, width: int) -> str:
    """Asks the brand's image server for a smaller copy, which saves everyone bandwidth."""
    joiner = "&" if "?" in image_url else "?"
    return f"{image_url}{joiner}width={width}"


def parse(raw: dict, brand: Brand, gender: str) -> Product | None:
    """Returns None for anything we can't sell a shopper: sold out, no photo, or off-topic."""
    category = categorise(raw.get("product_type") or "", raw["title"], raw.get("tags") or [])
    in_stock = [v for v in raw["variants"] if v.get("available")]
    images = [image["src"] for image in raw.get("images", [])][:MAX_IMAGES]
    if category is None or not in_stock or not images:
        return None

    cheapest = min(in_stock, key=lambda v: float(v["price"]))
    price = round(float(cheapest["price"]))
    if not PRICE_RANGE[0] <= price <= PRICE_RANGE[1]:
        return None
    was = round(float(cheapest.get("compare_at_price") or 0))

    return Product(
        id=raw["id"],
        brand=brand.key,
        brand_name=brand.name,
        title=_title(raw, category.label),
        category=category.key,
        group=category.group,
        gender=gender,
        colour=next(iter(_option(raw, in_stock, _COLOUR_OPTION)), "").title(),
        price=price,
        old_price=was if was > price else None,
        sizes=_option(raw, in_stock, _SIZE_OPTION),
        url=f"https://{brand.domain}/products/{raw['handle']}",
        images=images,
    )


def _title(raw: dict, fallback: str) -> str:
    title = re.sub(r"\s+", " ", html.unescape(raw["title"])).strip()
    if title.lower() in _VAGUE_TITLES:
        kind = (raw.get("product_type") or "").strip()
        title = kind if kind and kind.lower() not in _VAGUE_TITLES else fallback
    return title.title() if title.isupper() else title


def _option(raw: dict, variants: list[dict], name: re.Pattern) -> list[str]:
    """The in-stock values of the first option whose name matches, in the brand's own order."""
    for position, option in enumerate(raw.get("options", []), start=1):
        if name.search(option["name"].strip()):
            return list(dict.fromkeys(v[f"option{position}"] for v in variants))
    return []


def parse_feed(feed: Feed) -> list[Product]:
    products = (parse(raw, feed.brand, feed.genders[key]) for key, raw in feed.products.items())
    return [product for product in products if product]
