import httpx
import pytest
from conftest import photo_bytes, raw_product

from dhoondo.feeds import Feed
from dhoondo.ingest import sync_brand


@pytest.fixture
def shop():
    """A fake image server that counts how many photos were downloaded."""
    asked = []

    def answer(request):
        asked.append(str(request.url))
        if "broken" in request.url.path:
            return httpx.Response(404)
        return httpx.Response(200, content=photo_bytes())

    client = httpx.Client(transport=httpx.MockTransport(answer))
    client.asked = asked
    return client


def feed_of(brand, *products, complete=True) -> Feed:
    feed = Feed(brand, complete=complete)
    feed.add(list(products), "men")
    return feed


def test_a_second_run_downloads_nothing(brand, index, embedder, shop):
    feed = feed_of(brand, raw_product(1), raw_product(2))
    assert sync_brand(feed, index, embedder, shop).added == 2
    again = sync_brand(feed, index, embedder, shop)
    assert (again.added, again.updated, again.removed) == (0, 0, 0)
    assert len(shop.asked) == 2


def test_a_new_price_is_stored_without_embedding_again(brand, index, embedder, shop):
    sync_brand(feed_of(brand, raw_product(1)), index, embedder, shop)
    cheaper = raw_product(1)["variants"][1] | {"price": "2999.00"}
    report = sync_brand(feed_of(brand, raw_product(1, variants=[cheaper])), index, embedder, shop)
    assert (report.added, report.updated) == (0, 1)
    assert index.product(1)["price"] == 2999
    assert len(shop.asked) == 1


def test_products_that_disappear_are_removed(brand, index, embedder, shop):
    products = [raw_product(n) for n in (1, 2, 3)]
    sync_brand(feed_of(brand, *products), index, embedder, shop)
    report = sync_brand(feed_of(brand, *products[:2]), index, embedder, shop)
    assert report.removed == 1
    assert index.product(3) is None


@pytest.mark.parametrize(("kept", "complete"), [(3, False), (1, True)], ids=["cut off", "shrunk"])
def test_a_broken_feed_never_empties_the_shop(brand, index, embedder, shop, kept, complete):
    products = [raw_product(n) for n in range(1, 5)]
    sync_brand(feed_of(brand, *products), index, embedder, shop)
    report = sync_brand(feed_of(brand, *products[:kept], complete=complete), index, embedder, shop)
    assert report.removed == 0
    assert "removed nothing" in report.note
    assert len(index.payloads("ndure")) == 4


def test_a_photo_that_fails_is_counted_and_skipped(brand, index, embedder, shop, monkeypatch):
    monkeypatch.setattr("dhoondo.ingest.time.sleep", lambda seconds: None)
    broken = raw_product(2, images=[{"src": "https://cdn.example/broken.jpg"}])
    report = sync_brand(feed_of(brand, raw_product(1), broken), index, embedder, shop)
    assert (report.added, report.failed_images) == (1, 1)
