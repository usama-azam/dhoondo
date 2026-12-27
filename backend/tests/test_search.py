import numpy as np
import pytest
from conftest import ColourEmbedder

from dhoondo.index import Filters, Hit
from dhoondo.search import SHOWN, blend, rank


def hit(score, price, brand="a"):
    return Hit(score, {"price": price, "brand": brand, "brand_name": brand.upper()})


def add(index, number, vector, **details):
    payload = {
        "product_id": number, "brand": "ndure", "brand_name": "Ndure", "category": "boots",
        "group": "footwear", "gender": "men", "price": 5000, "seen_at": "2026-12-27",
    } | details  # fmt: skip
    index.add([f"00000000-0000-0000-0000-{number:012d}"], vector[None], [payload])


def test_cheapest_first_never_shows_something_dissimilar():
    good = [hit(0.9 - i / 100, 9000 - i) for i in range(5)]
    prices = [h.product["price"] for h in rank([*good, hit(0.6, 500)], "price_low", "photo").hits]
    assert prices == [8996, 8997, 8998, 8999, 9000]


def test_an_exact_match_does_not_hide_the_similar_ones():
    hits = [hit(0.95, 9000), *(hit(0.72 - i / 100, 5000) for i in range(8))]
    assert len(rank(hits, "match", "photo").hits) == 9


@pytest.mark.parametrize(
    ("kind", "score", "confident"),
    [("photo", 0.7, False), ("photo", 0.8, True), ("words", 0.013, False), ("words", 0.12, True)],
)
def test_a_weak_best_match_is_admitted_on_each_scale(kind, score, confident):
    assert rank([hit(score, 1)], "match", kind).confident is confident


def test_no_hits():
    assert rank([], "match", "photo").hits == []


def test_a_big_brand_cannot_push_out_a_small_one():
    big = [hit(0.95 - i / 1000, 900, "big") for i in range(60)]
    small = [hit(0.85 - i / 1000, 500, "small") for i in range(10)]
    result = rank(big + small, "match", "photo")
    assert len(result.hits) == SHOWN
    assert [row["count"] for row in result.brands] == [3, SHOWN - 3]
    assert [h.score for h in result.hits] == sorted((h.score for h in result.hits), reverse=True)


def test_a_brand_with_nothing_similar_gets_no_places():
    hits = [*(hit(0.9, 900, "a") for _ in range(5)), hit(0.6, 100, "b")]
    assert [row["brand"] for row in rank(hits, "match", "photo").brands] == ["a"]


def test_brand_prices_are_the_cheapest_similar_product_of_each():
    hits = [hit(0.9, 900, "a"), hit(0.9, 300, "b"), hit(0.9, 700, "a")]
    assert rank(hits, "match", "photo").brands == [
        {"brand": "b", "name": "B", "count": 1, "from_price": 300},
        {"brand": "a", "name": "A", "count": 2, "from_price": 700},
    ]


def test_blend():
    photo, words = np.array([1.0, 0.0]), np.array([0.0, 1.0])
    assert blend(photo, None, 0.5) is photo
    assert blend(None, words, 0.5) is words
    np.testing.assert_allclose(blend(photo, words, 0.5), [2**-0.5, 2**-0.5])
    with pytest.raises(ValueError):
        blend(None, None, 0.5)


def test_filters_narrow_the_search(index):
    vector = ColourEmbedder().texts(["red"])[0]
    add(index, 1, vector, price=3000)
    add(index, 2, vector, price=9000)
    add(index, 3, vector, gender="women", price=3000)
    add(index, 4, vector, group="tops", brand="furor", price=3000)

    def found(**filters):
        return sorted(h.product["product_id"] for h in index.search(vector, Filters(**filters), 10))

    assert found() == [1, 2, 3, 4]
    assert found(gender="men", max_price=5000) == [1, 4]
    assert found(groups=["footwear"], min_price=5000) == [2]
    assert found(brands=["furor"]) == [4]


def test_a_product_with_two_photos_appears_once_with_its_best_score(index):
    red, blue = ColourEmbedder().texts(["red", "blue"])
    add(index, 1, blue)
    index.add(["00000000-0000-0000-0000-000000000099"], red[None], [index.product(1)])
    [only] = index.search(red, Filters(), 10)
    assert only.score == pytest.approx(1.0, abs=1e-4)
