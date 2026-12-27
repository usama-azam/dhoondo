import json

import httpx
import pytest
from conftest import raw_product

from dhoondo import feeds
from dhoondo.feeds import Brand, Collection, fetch_all, fetch_brand, load_brands, load_saved
from dhoondo.settings import ROOT


@pytest.fixture
def waits(monkeypatch):
    taken = []
    monkeypatch.setattr(feeds.time, "sleep", taken.append)
    return taken


def client(answer) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(answer))


def test_reads_every_page_until_a_short_one(brand, waits, monkeypatch):
    monkeypatch.setattr(feeds, "PAGE_SIZE", 2)
    pages = {"1": [raw_product(1), raw_product(2)], "2": [raw_product(3)]}

    def answer(request):
        return httpx.Response(200, json={"products": pages[request.url.params["page"]]})

    feed = fetch_brand(client(answer), brand)
    assert sorted(feed.products) == [1, 2, 3]
    assert feed.genders[3] == "men"
    assert feed.complete


def test_waits_as_long_as_the_shop_asks_then_carries_on(brand, waits):
    answers = iter(
        [
            httpx.Response(429, headers={"retry-after": "60"}),
            httpx.Response(200, json={"products": [raw_product()]}),
        ]
    )
    feed = fetch_brand(client(lambda request: next(answers)), brand)
    assert waits[0] == 60
    assert feed.complete and len(feed.products) == 1


def test_a_shop_that_keeps_refusing_stops_the_whole_run(waits, monkeypatch):
    asked = []

    def refuse(request):
        asked.append(request.url.host)
        return httpx.Response(429, headers={"retry-after": "60"})

    real = httpx.Client
    monkeypatch.setattr(
        feeds.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(refuse))
    )
    two = [Collection("men", "men"), Collection("women", "women")]
    brands = [Brand("a", "A", "a.example", two), Brand("b", "B", "b.example", two)]
    found = list(fetch_all(brands, "test"))
    assert [f.brand.key for f in found] == ["a"]
    assert not found[0].complete
    assert asked == ["a.example"] * feeds.TRIES


def test_one_broken_collection_marks_the_feed_incomplete(waits):
    brand = Brand("a", "A", "a.example", [Collection("gone", "men"), Collection("men", "men")])

    def answer(request):
        if "gone" in request.url.path:
            return httpx.Response(404)
        return httpx.Response(200, json={"products": [raw_product()]})

    feed = fetch_brand(client(answer), brand)
    assert len(feed.products) == 1
    assert not feed.complete


def test_saved_pages_count_as_incomplete(brand, tmp_path):
    page = tmp_path / "ndure.men-all-shoes.json"
    page.write_text(json.dumps({"products": [raw_product()]}), encoding="utf-8")
    [feed] = load_saved([brand], tmp_path)
    assert len(feed.products) == 1
    assert not feed.complete


def test_the_real_brand_list_loads():
    brands = load_brands(ROOT / "config" / "brands.yaml")
    assert len(brands) == 8
    assert all(b.collections and b.domain for b in brands)
