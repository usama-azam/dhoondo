import pytest
from conftest import raw_product

from dhoondo.catalog import parse, sized
from dhoondo.taxonomy import categorise


def test_price_and_sizes_come_from_what_is_in_stock(brand):
    product = parse(raw_product(), brand, "men")
    assert (product.price, product.old_price) == (3500, 5000)
    assert product.sizes == ["42"]
    assert product.colour == "Red"
    assert product.url == "https://shop.example/products/suede-loafers-1"


@pytest.mark.parametrize(
    "changes",
    [
        {"variants": [raw_product()["variants"][0]]},
        {"images": []},
        {"title": "Leather Wallet", "product_type": "Wallets"},
        {"variants": [raw_product()["variants"][1] | {"price": "1.00"}]},
    ],
    ids=["sold out", "no photo", "off topic", "placeholder price"],
)
def test_products_we_leave_out(brand, changes):
    assert parse(raw_product(**changes), brand, "men") is None


def test_a_vague_title_is_replaced_by_the_product_type(brand):
    raw = raw_product(title="READY TO WEAR", product_type="KURTA & SHALWAR")
    assert parse(raw, brand, "men").title == "Kurta & Shalwar"


def test_an_old_price_that_is_not_higher_is_not_a_discount(brand):
    same = raw_product()["variants"][1] | {"compare_at_price": "3500.00"}
    assert parse(raw_product(variants=[same]), brand, "men").old_price is None


@pytest.mark.parametrize(
    ("kind", "title", "tags", "expected"),
    [
        ("KURTA & SHALWAR", "READY TO WEAR", [], "shalwar_kameez"),
        ("Men Sweater", "Navy Zipper Sando Sweater", [], "sweater"),
        ("Salt", "Relaxed Fit Trousers", [], "trousers"),
        ("Mens Footwear", "Men's Thick Sole Sneakers", [], "sneakers"),
        ("Men-Casual", "Men Casual Shoes", ["Moccs"], "loafers"),
        ("Shoes", "Peshawari Chappal", [], "peshawari"),
        ("Salt", "Denim Shirt", [], "shirt"),
        ("Men Caps", "Suede Baseball Cap", ["Men Jackets"], None),
        ("Men Division", "White Cotton Ihram", [], None),
        ("Fabric", "Men Unstitched Kurta", [], None),
        ("Kids Shoes", "Boys Sneakers", [], None),
    ],
)
def test_categories(kind, title, tags, expected):
    found = categorise(kind, title, tags)
    assert (found.key if found else None) == expected


def test_sized_keeps_the_version_in_the_address():
    assert sized("https://x/a.jpg?v=1", 480) == "https://x/a.jpg?v=1&width=480"
    assert sized("https://x/a.jpg", 480) == "https://x/a.jpg?width=480"
