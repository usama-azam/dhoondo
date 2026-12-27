"""The product index: one vector per product photo, stored in Qdrant with the product's details.

The same code runs against a local folder on a laptop and against Qdrant Cloud in production.
"""

import datetime as dt
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np
from qdrant_client import QdrantClient, models

from dhoondo.embedder import DIMENSIONS

COLLECTION = "products"
BATCH = 256
MAX_BRANDS = 50
KEYWORD_FIELDS = ("brand", "category", "group", "gender")
INTEGER_FIELDS = ("product_id", "price")


@dataclass
class Filters:
    groups: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    brands: list[str] = field(default_factory=list)
    gender: str | None = None
    min_price: int | None = None
    max_price: int | None = None

    def to_qdrant(self) -> models.Filter:
        must = [
            models.FieldCondition(key=key, match=models.MatchAny(any=values))
            for key, values in (
                ("group", self.groups),
                ("category", self.categories),
                ("brand", self.brands),
                ("gender", [self.gender] if self.gender else []),
            )
            if values
        ]
        if self.min_price is not None or self.max_price is not None:
            price = models.Range(gte=self.min_price, lte=self.max_price)
            must.append(models.FieldCondition(key="price", range=price))
        return models.Filter(must=must)


@dataclass(frozen=True)
class Hit:
    score: float
    product: dict


def connect(url: str, api_key: str | None, folder: str) -> QdrantClient:
    if url:
        return QdrantClient(url=url, api_key=api_key, timeout=15)
    return QdrantClient(path=folder)


def point_id(image_url: str) -> str:
    """The same photo always gets the same id, so nothing is ever embedded twice."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, image_url))


class ProductIndex:
    def __init__(self, client: QdrantClient) -> None:
        self._client = client

    def create(self, on_server: bool = False) -> None:
        """Filter indexes only exist on a real Qdrant server, so a local folder skips them."""
        if self._client.collection_exists(COLLECTION):
            return
        self._client.create_collection(
            COLLECTION,
            vectors_config=models.VectorParams(size=DIMENSIONS, distance=models.Distance.COSINE),
        )
        if not on_server:
            return
        for name in KEYWORD_FIELDS:
            self._client.create_payload_index(COLLECTION, name, models.PayloadSchemaType.KEYWORD)
        for name in INTEGER_FIELDS:
            self._client.create_payload_index(COLLECTION, name, models.PayloadSchemaType.INTEGER)

    def close(self) -> None:
        self._client.close()

    def payloads(self, brand: str | None = None) -> dict[str, dict]:
        """Every stored point's details, optionally for one brand."""
        found, offset = {}, None
        where = Filters(brands=[brand] if brand else []).to_qdrant()
        while True:
            points, offset = self._client.scroll(
                COLLECTION, scroll_filter=where, limit=1000, offset=offset
            )
            found.update({str(p.id): p.payload for p in points})
            if offset is None:
                return found

    def vectors(self) -> tuple[list[dict], np.ndarray]:
        """Every point's details and vector, in matching order. Used to measure quality."""
        payloads, vectors, offset = [], [], None
        while True:
            points, offset = self._client.scroll(
                COLLECTION, limit=1000, offset=offset, with_vectors=True
            )
            payloads += [p.payload for p in points]
            vectors += [p.vector for p in points]
            if offset is None:
                return payloads, np.array(vectors, dtype=np.float32)

    def add(self, ids: list[str], vectors: np.ndarray, payloads: list[dict]) -> None:
        for start in range(0, len(ids), BATCH):
            part = slice(start, start + BATCH)
            batch = models.Batch(
                ids=ids[part], vectors=vectors[part].tolist(), payloads=payloads[part]
            )
            self._client.upsert(COLLECTION, points=batch)

    def update_payload(self, point: str, payload: dict) -> None:
        self._client.overwrite_payload(COLLECTION, payload=payload, points=[point])

    def remove(self, ids: list[str]) -> None:
        if ids:
            self._client.delete(COLLECTION, points_selector=models.PointIdsList(points=ids))

    def search(self, vector: np.ndarray, filters: Filters, per_brand: int) -> list[Hit]:
        """Each brand's best photos in one list, best first. A product appears once, scored by its
        best photo."""
        groups = self._client.query_points_groups(
            COLLECTION,
            group_by="brand",
            query=vector.tolist(),
            query_filter=filters.to_qdrant(),
            limit=MAX_BRANDS,
            group_size=per_brand,
        ).groups
        points = sorted((point for g in groups for point in g.hits), key=lambda p: -p.score)
        best: dict[int, Hit] = {}
        for point in points:
            best.setdefault(point.payload["product_id"], Hit(point.score, point.payload))
        return list(best.values())

    def product(self, product_id: int) -> dict | None:
        match = models.FieldCondition(key="product_id", match=models.MatchValue(value=product_id))
        points, _ = self._client.scroll(
            COLLECTION, scroll_filter=models.Filter(must=[match]), limit=1
        )
        return points[0].payload if points else None

    def summary(self) -> dict:
        """What the site shows about its own catalogue."""
        products = {p["product_id"]: p for p in self.payloads().values()}
        brands: dict[str, dict] = defaultdict(lambda: {"products": 0})
        for product in products.values():
            entry = brands[product["brand"]]
            entry["name"] = product["brand_name"]
            entry["products"] += 1
        updated = max((p["seen_at"] for p in products.values()), default=None)
        return {
            "products": len(products),
            "brands": dict(sorted(brands.items(), key=lambda b: -b[1]["products"])),
            "categories": dict(Counter(p["category"] for p in products.values()).most_common()),
            "updated_at": updated,
        }


def now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
