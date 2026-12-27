import io

import numpy as np
import pytest
from PIL import Image
from qdrant_client import QdrantClient

from dhoondo.embedder import DIMENSIONS, normalize
from dhoondo.feeds import Brand, Collection
from dhoondo.index import ProductIndex

COLOURS = {"red": (200, 30, 30), "green": (30, 160, 60), "blue": (30, 60, 200)}


class ColourEmbedder:
    """Stands in for the real model: photos and colour words become colours."""

    def images(self, images):
        return self._pad([np.asarray(i.convert("RGB"), float).mean((0, 1)) for i in images])

    def texts(self, texts):
        found = [next((v for k, v in COLOURS.items() if k in t), (90, 90, 90)) for t in texts]
        return self._pad(found)

    def _pad(self, rows):
        out = np.zeros((len(rows), DIMENSIONS), dtype=np.float32)
        out[:, :3] = np.array(rows) + 1
        return normalize(out)


def photo_bytes(colour="red", size=(300, 400), kind="JPEG", **options) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, COLOURS[colour]).save(buffer, kind, **options)
    return buffer.getvalue()


def raw_product(number=1, **changes) -> dict:
    return {
        "id": number,
        "title": "Suede Loafers",
        "handle": f"suede-loafers-{number}",
        "product_type": "Shoes",
        "tags": ["Men"],
        "images": [{"src": f"https://cdn.example/{number}-a.jpg?v=1"}],
        "options": [{"name": "Size", "values": ["41", "42"]}, {"name": "Color", "values": ["RED"]}],
        "variants": [
            {"available": False, "price": "3000.00", "compare_at_price": None,
             "option1": "41", "option2": "RED"},
            {"available": True, "price": "3500.00", "compare_at_price": "5000.00",
             "option1": "42", "option2": "RED"},
        ],
    } | changes  # fmt: skip


@pytest.fixture
def brand() -> Brand:
    return Brand("ndure", "Ndure", "shop.example", [Collection("men-all-shoes", "men")])


@pytest.fixture
def index() -> ProductIndex:
    index = ProductIndex(QdrantClient(":memory:"))
    index.create()
    return index


@pytest.fixture
def embedder() -> ColourEmbedder:
    return ColourEmbedder()
