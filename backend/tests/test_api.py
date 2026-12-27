import json
from types import SimpleNamespace

import httpx
import pytest
from conftest import photo_bytes, raw_product
from fastapi.testclient import TestClient

from dhoondo import api
from dhoondo.api import RateLimiter, app, visitor
from dhoondo.feeds import Feed
from dhoondo.ingest import sync_brand
from dhoondo.search import Searcher
from dhoondo.vlm import Comparison, Item, Unavailable


class FakeVLM:
    """Answers from a list. An exception in the list is raised instead."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.seen = []

    async def _next(self, *images):
        self.seen.append(images)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    detect = compare = _next


@pytest.fixture
def shop_photos():
    colours = {"1": "red", "2": "green", "3": "blue"}

    def answer(request):
        return httpx.Response(200, content=photo_bytes(colours[request.url.path[1]]))

    return httpx.Client(transport=httpx.MockTransport(answer))


@pytest.fixture
def services(brand, index, embedder, shop_photos):
    feed = Feed(brand)
    feed.add([raw_product(n) for n in (1, 2, 3)], "men")
    sync_brand(feed, index, embedder, shop_photos)
    return SimpleNamespace(
        index=index,
        embedder=embedder,
        searcher=Searcher(index, embedder),
        limiter=RateLimiter(100),
        proxy_hops=0,
        photos=shop_photos,
        vlm=None,
        summary=index.summary,
    )


@pytest.fixture
def site(services):
    app.state.services = services
    with TestClient(app) as client:
        yield client
    del app.state.services


def search(site, photo=None, **options):
    files = {"photo": ("me.jpg", photo, "image/jpeg")} if photo else None
    return site.post("/api/search", files=files, data={"options": json.dumps(options)})


def test_a_red_photo_finds_the_red_product_first(site):
    body = search(site, photo_bytes("red")).json()
    first = body["products"][0]
    assert first["product_id"] == 1
    assert first["price"] == 3500
    assert first["image"] == "https://cdn.example/1-a.jpg?v=1&width=480"
    assert body["confident"]
    assert body["brands"][0]["from_price"] == 3500


def test_words_alone_can_search(site):
    assert search(site, text="something green").json()["products"][0]["product_id"] == 2


def test_only_the_chosen_box_is_searched(site):
    import io

    from PIL import Image

    image = Image.new("RGB", (400, 400), (200, 30, 30))
    image.paste((30, 60, 200), (200, 0, 400, 400))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    found = search(site, buffer.getvalue(), box=[0.55, 0, 1, 1]).json()
    assert found["products"][0]["product_id"] == 3


@pytest.mark.parametrize(
    ("photo", "options"),
    [
        (None, {}),
        (None, {"text": "   "}),
        (b"not a photo", {}),
        (None, {"text": "x" * 121}),
        (None, {"text": "boots", "sort": "random"}),
        (None, {"text": "boots", "category": "spaceship"}),
        (None, {"text": "boots", "max_price": -5}),
    ],
)
def test_bad_searches_are_refused_politely(site, photo, options):
    response = search(site, photo, **options)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_detect_uses_the_vlm_when_there_is_one(site, services):
    boots = Item(label="brown boots", category="boots", gender="unknown", bbox_2d=[0, 0, 375, 500])
    services.vlm = FakeVLM([boots])
    body = site.post("/api/detect", files={"photo": photo_bytes()}).json()
    assert body == {
        "source": "vlm",
        "items": [
            {
                "label": "brown boots",
                "category": "boots",
                "group": "footwear",
                "gender": None,
                "box": [0, 0, 0.5, 0.5],
            }
        ],
    }


@pytest.mark.parametrize("vlm", [None, FakeVLM(Unavailable("down"))], ids=["no key", "down"])
def test_without_the_vlm_detect_finds_nothing_but_does_not_fail(site, services, vlm):
    services.vlm = vlm
    body = site.post("/api/detect", files={"photo": photo_bytes()}).json()
    assert body == {"source": "none", "items": []}


def test_compare(site, services):
    services.vlm = FakeVLM(Comparison(same=["colour"], verdict="similar"))
    response = site.post("/api/compare", files={"photo": photo_bytes()}, data={"product_id": 1})
    assert response.json()["same"] == ["colour"]
    assert len(services.vlm.seen[0]) == 2


@pytest.mark.parametrize(
    ("vlm", "product", "status"),
    [(None, 1, 503), (FakeVLM(), 999, 404), (FakeVLM(Unavailable("down")), 1, 503)],
    ids=["no key", "unknown product", "down"],
)
def test_compare_failures(site, services, vlm, product, status):
    services.vlm = vlm
    files = {"photo": photo_bytes()}
    response = site.post("/api/compare", files=files, data={"product_id": product})
    assert response.status_code == status


def test_catalogue_describes_the_shop(site):
    body = site.get("/api/catalogue").json()
    assert body["products"] == 3
    assert body["brands"]["ndure"] == {"products": 3, "name": "Ndure"}
    assert body["vlm"] is False


def test_too_many_searches_are_slowed_down(site, services):
    services.limiter = RateLimiter(2)
    statuses = [search(site, text="red").status_code for _ in range(3)]
    assert statuses == [200, 200, 429]


def test_the_limit_resets_and_visitors_are_separate(monkeypatch):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(api.time, "monotonic", lambda: clock.now)
    limiter = RateLimiter(1, window=60)
    assert limiter.allow("a")
    assert not limiter.allow("a")
    assert limiter.allow("b")
    clock.now += 61
    assert limiter.allow("a")


def test_a_visitor_cannot_fake_their_address():
    def ask(header, hops):
        headers = {"x-forwarded-for": header} if header else {}
        return visitor(SimpleNamespace(headers=headers, client=SimpleNamespace(host="proxy")), hops)

    assert ask("fake, 9.9.9.9", 1) == "9.9.9.9"
    assert ask("fake", 0) == "proxy"
    assert ask("", 1) == "proxy"
