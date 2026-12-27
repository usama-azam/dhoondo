"""The web API, and the server for the built website."""

import asyncio
import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Annotated, Literal

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field, ValidationError

from dhoondo.catalog import sized
from dhoondo.embedder import Embedder
from dhoondo.images import MAX_BYTES, BadImage, Box, crop, from_square, load_photo, square, to_jpeg
from dhoondo.index import Filters, ProductIndex, connect
from dhoondo.ingest import download
from dhoondo.search import Searcher, Sort
from dhoondo.settings import Settings, get_settings
from dhoondo.taxonomy import BY_KEY, CATEGORIES, GROUPS
from dhoondo.vlm import VLM, Unavailable

log = logging.getLogger("dhoondo")

SUMMARY_SECONDS = 15 * 60
# Big enough to see details, small enough for the VLM provider's per-minute limit.
COMPARE_SIZE = 512


class SearchOptions(BaseModel):
    text: str = Field("", max_length=120)
    box: Box | None = None
    group: Literal["footwear", "outerwear", "tops", "bottoms", "eastern"] | None = None
    category: str | None = None
    gender: Literal["men", "women"] | None = None
    brands: list[str] = Field(default_factory=list, max_length=30)
    min_price: int | None = Field(None, ge=0)
    max_price: int | None = Field(None, ge=0)
    sort: Sort = "match"

    def filters(self) -> Filters:
        return Filters(
            groups=[self.group] if self.group else [],
            categories=[self.category] if self.category else [],
            brands=self.brands,
            gender=self.gender,
            min_price=self.min_price,
            max_price=self.max_price,
        )


class RateLimiter:
    """At most `limit` requests a minute for each visitor, kept in memory."""

    def __init__(self, limit: int, window: float = 60) -> None:
        self._limit = limit
        self._window = window
        self._seen: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, visitor: str) -> bool:
        now = time.monotonic()
        if len(self._seen) > 10_000:
            self._seen = defaultdict(
                deque, {k: v for k, v in self._seen.items() if v and v[-1] > now - self._window}
            )
        times = self._seen[visitor]
        while times and times[0] <= now - self._window:
            times.popleft()
        if len(times) >= self._limit:
            return False
        times.append(now)
        return True


class Services:
    """Everything a request needs, built once when the server starts."""

    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        key = settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
        self.index = ProductIndex(
            connect(settings.qdrant_url, key, str(settings.data_dir / "qdrant"))
        )
        self.index.create(on_server=bool(settings.qdrant_url))
        self.embedder = Embedder(settings.model_dir, threads=settings.model_threads)
        self.searcher = Searcher(self.index, self.embedder)
        self.limiter = RateLimiter(settings.requests_per_minute)
        self.proxy_hops = settings.trusted_proxy_hops
        self.photos = httpx.Client(headers={"User-Agent": settings.crawler_user_agent}, timeout=15)
        self.vlm = None
        if settings.vlm_api_key and settings.vlm_api_key.get_secret_value():
            self.vlm = VLM(
                http,
                settings.vlm_base_url,
                settings.vlm_model,
                settings.vlm_api_key.get_secret_value(),
                settings.vlm_daily_limit,
                settings.vlm_timeout_seconds,
                settings.vlm_reasoning_effort,
            )
        self._summary: dict | None = None
        self._summary_at = 0.0

    def summary(self) -> dict:
        if self._summary is None or time.monotonic() - self._summary_at > SUMMARY_SECONDS:
            self._summary = self.index.summary()
            self._summary_at = time.monotonic()
        return self._summary


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "services"):
        async with httpx.AsyncClient() as http:
            app.state.services = await asyncio.to_thread(Services, get_settings(), http)
            yield
            app.state.services.index.close()
    else:
        yield


app = FastAPI(title="Dhoondo", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/schema")


def services(request: Request) -> Services:
    return request.app.state.services


def visitor(request: Request, hops: int) -> str:
    """Behind a host's proxy, only the last `hops` addresses in the header can be trusted."""
    forwarded = request.headers.get("x-forwarded-for", "")
    addresses = [part.strip() for part in forwarded.split(",") if part.strip()]
    if hops and len(addresses) >= hops:
        return addresses[-hops]
    return request.client.host if request.client else "unknown"


def limited(request: Request, svc: Annotated[Services, Depends(services)]) -> None:
    if not svc.limiter.allow(visitor(request, svc.proxy_hops)):
        raise HTTPException(429, "Too many searches in a short time. Please wait a minute.")


Svc = Annotated[Services, Depends(services)]


async def read_photo(upload: UploadFile) -> Image.Image:
    data = await upload.read(MAX_BYTES + 1)
    try:
        return await asyncio.to_thread(load_photo, data)
    except BadImage as error:
        raise HTTPException(422, str(error)) from error


def parse_options(raw: str) -> SearchOptions:
    try:
        options = SearchOptions.model_validate_json(raw or "{}")
    except ValidationError as error:
        raise HTTPException(422, "Those search options aren't valid.") from error
    if options.category and options.category not in BY_KEY:
        raise HTTPException(422, "That category doesn't exist.")
    options.text = options.text.strip()
    return options


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/catalogue")
def catalogue(svc: Svc) -> dict:
    return svc.summary() | {
        "vlm": svc.vlm is not None,
        "groups": GROUPS,
        "category_labels": {c.key: {"label": c.label, "group": c.group} for c in CATEGORIES},
    }


@app.post("/api/detect", dependencies=[Depends(limited)])
async def detect(svc: Svc, photo: Annotated[UploadFile, File()]) -> dict:
    """Finds the items in a photo. Without a VLM the site searches the whole photo instead."""
    started = time.perf_counter()
    image = await read_photo(photo)
    if svc.vlm:
        try:
            found = await svc.vlm.detect(to_jpeg(square(image)))
            items = [
                {
                    "label": item.label,
                    "category": item.category,
                    "group": BY_KEY[item.category].group,
                    "gender": None if item.gender == "unknown" else item.gender,
                    "box": from_square(item.box(), image.size),
                }
                for item in found
            ]
            log.info("detect vlm items=%s ms=%.0f", len(items), _ms(started))
            return {"source": "vlm", "items": items}
        except Unavailable as reason:
            log.warning("VLM unavailable: %s", reason)
    log.info("detect skipped ms=%.0f", _ms(started))
    return {"source": "none", "items": []}


@app.post("/api/search", dependencies=[Depends(limited)])
async def search(
    svc: Svc,
    options: Annotated[str, Form()] = "{}",
    photo: Annotated[UploadFile | None, File()] = None,
) -> dict:
    started = time.perf_counter()
    wanted = parse_options(options)
    if photo is None and not wanted.text:
        raise HTTPException(422, "Add a photo or type what you're looking for.")
    image = crop(await read_photo(photo), wanted.box) if photo else None
    found = await asyncio.to_thread(
        svc.searcher.run, image, wanted.text, wanted.filters(), wanted.sort
    )
    log.info(
        "search photo=%s text=%s results=%s best=%.3f ms=%.0f",
        photo is not None,
        bool(wanted.text),
        len(found.hits),
        max((h.score for h in found.hits), default=0),
        _ms(started),
    )
    return {
        "confident": found.confident,
        "brands": found.brands,
        "products": [_public(hit.product) | {"score": round(hit.score, 3)} for hit in found.hits],
    }


@app.post("/api/compare", dependencies=[Depends(limited)])
async def compare(
    svc: Svc,
    photo: Annotated[UploadFile, File()],
    product_id: Annotated[int, Form()],
    options: Annotated[str, Form()] = "{}",
) -> dict:
    """Asks the VLM what is the same and what differs between the photo and one product."""
    if svc.vlm is None:
        raise HTTPException(503, "Comparing needs a VLM key, and this site has none set up.")
    image = crop(await read_photo(photo), parse_options(options).box)
    product = await asyncio.to_thread(svc.index.product, product_id)
    if product is None:
        raise HTTPException(404, "That product is no longer listed.")
    # The address comes from our own index, never from the visitor.
    picture = await asyncio.to_thread(download, svc.photos, product["images"][0])
    if picture is None:
        raise HTTPException(502, "The shop's photo didn't load. Please try again.")
    try:
        result = await svc.vlm.compare(
            to_jpeg(square(image), COMPARE_SIZE), to_jpeg(square(picture), COMPARE_SIZE)
        )
    except Unavailable as reason:
        log.warning("compare failed: %s", reason)
        raise HTTPException(503, "The comparison isn't available right now.") from reason
    return result.model_dump()


def _public(product: dict) -> dict:
    fields = (
        "product_id", "brand", "brand_name", "title", "category", "gender", "colour",
        "price", "old_price", "sizes", "url",
    )  # fmt: skip
    return {name: product[name] for name in fields} | {"image": sized(product["images"][0], 480)}


def _ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000


def mount_website(target: FastAPI, settings: Settings) -> None:
    if settings.frontend_dir.is_dir():
        target.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="site")


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
mount_website(app, get_settings())
