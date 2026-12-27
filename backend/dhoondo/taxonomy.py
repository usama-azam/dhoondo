"""The product categories the site understands, and the rules that sort brand products into them.

Brands name things their own way ("CLOSED SHOES", "Men-Casual", "MOCCS"), so each product's type,
title and tags are matched against the keywords below. A product that matches nothing is left out:
a gap in the catalogue is better than a wallet among the loafers.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    group: str
    keywords: str


# Order matters: the first category whose keywords match wins, so specific names come first.
CATEGORIES = [
    Category(
        "peshawari",
        "Peshawari chappal",
        "footwear",
        r"peshawari|kaptaan|charsadda|norozi|chawat",
    ),
    Category(
        "sneakers",
        "Sneakers",
        "footwear",
        r"sneakers?|joggers? shoes?|trainers?|running shoes?|sports? shoes?|athleisure",
    ),
    Category("boots", "Boots", "footwear", r"boots?|chelsea|chukka"),
    Category(
        "loafers",
        "Loafers and moccasins",
        "footwear",
        r"loafers?|moc+s?|moccasins?|slip[- ]?ons?|driving shoes?",
    ),
    Category(
        "khussa",
        "Khussa",
        "footwear",
        r"khus+as?|kolhapuris?|juttis?",
    ),
    Category(
        "heels",
        "Heels",
        "footwear",
        r"heels?|stilettos?|pumps?|wedges?|court shoes?",
    ),
    Category("sandals", "Sandals", "footwear", r"sandals?|sandles?"),
    Category(
        "slippers",
        "Slippers and slides",
        "footwear",
        r"slippers?|slides?|chapp?als?|flip[- ]?flops?|crocs|clogs?",
    ),
    Category(
        "flats",
        "Flats and pumps",
        "footwear",
        r"flats?|ballerinas?|ballet|mules?|mary janes?",
    ),
    Category(
        "formal_shoes",
        "Formal shoes",
        "footwear",
        r"oxfords?|derby|brogues?|monk|formal shoes?|dress shoes?|lace[- ]?ups?",
    ),
    Category("waistcoat", "Waistcoats", "eastern", r"waist ?-?coats?|vest coat|sadri"),
    Category(
        "shalwar_kameez",
        "Shalwar kameez",
        "eastern",
        r"(kameez|kurta|suit)\W+(shalwar|trouser|pajama|pyjama)|shalwar|k&s|2 ?-?(pc|piece)",
    ),
    Category("kurta", "Kurtas", "eastern", r"kurtas?|kameez"),
    Category(
        "jacket",
        "Jackets and coats",
        "outerwear",
        r"jackets?|coats?|blazers?|puffers?|parkas?|bombers?|gilets?|windbreakers?",
    ),
    Category(
        "hoodie",
        "Hoodies and sweatshirts",
        "outerwear",
        r"hoodies?|sweat ?shirts?|zip[- ]?ups?|mock ?neck",
    ),
    Category(
        "sweater",
        "Sweaters",
        "outerwear",
        r"sweaters?|cardigans?|pullovers?|jumpers?|sando",
    ),
    Category("polo", "Polo shirts", "tops", r"polos?"),
    Category("tshirt", "T-shirts", "tops", r"t[- ]?shirts?|tees?|henleys?"),
    Category("jeans", "Jeans", "bottoms", r"jeans?|denim (pants?|trousers?)"),
    Category(
        "trousers",
        "Trousers",
        "bottoms",
        r"trousers?|pants?|chinos?|joggers?|bottoms?|cargos?|shorts?|pajamas?|pyjamas?",
    ),
    Category("shirt", "Shirts", "tops", r"shirts?|shackets?"),
]

BY_KEY = {category.key: category for category in CATEGORIES}
GROUPS = {
    "footwear": "Shoes",
    "outerwear": "Jackets, sweaters",
    "tops": "Shirts, T-shirts",
    "bottoms": "Trousers, jeans",
    "eastern": "Eastern wear",
}

_PATTERNS = [(c, re.compile(rf"\b(?:{c.keywords})\b", re.I)) for c in CATEGORIES]

_SKIP = re.compile(
    r"\b(socks?|belts?|wallets?|bags?|clutch(es)?|perfumes?|fragrances?|body sprays?|deodorants?"
    r"|caps?|hats?|kufi|topi|beanies?|mufflers?|scarf|scarves|shawls?|stoles?|ties?|cufflinks?"
    r"|polish|insoles?|shoe ?care|shoe laces|sunglasses|watch(es)?|jewel\w*|underwear|boxers?"
    r"|briefs?|trunks?|un-?stitched|fabrics?|gift ?(cards?|box(es)?)|key ?chains?|towels?"
    r"|kids?|boys?|girls?|infants?|toddlers?|juniors?)\b",
    re.I,
)


def _match(text: str) -> Category | None:
    return next((category for category, pattern in _PATTERNS if pattern.search(text)), None)


def categorise(product_type: str, title: str, tags: list[str]) -> Category | None:
    """The brand's own type is the most reliable hint, then the title, then the tags."""
    if _SKIP.search(f"{product_type} | {title}"):
        return None
    return _match(product_type) or _match(title) or _match(" | ".join(tags))
