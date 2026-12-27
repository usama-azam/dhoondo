# Dhoondo

Upload a photo of a jacket or a pair of shoes and see similar ones from Pakistani brands, with prices
side by side. "Dhoondo" is Urdu for "find it".

1. Add a photo, or describe what you want in words.
2. An AI model that can see (a VLM) marks each item in the photo. Pick one, or drag your own box.
3. The site shows the closest products and each brand's lowest similar price.
4. Refine it: "same but in black", a price limit, men or women, cheapest first.
5. Press "What's different?" to compare your photo with one product.

You buy from the brand's own website. Photos are not saved.

## How it works

```
photo ─► VLM finds the items ─► crop ─► matching model ─► 768 numbers ─► Qdrant ─► ranking ─► page
                                             ▲                             ▲
words ───────────────────────────────────────┘                             │
brand feeds ─► clean and sort into 21 types ─► matching model ─────────────┘
```

| Part | Built with | Code |
| --- | --- | --- |
| Website | React 19, Vite | `frontend/src` |
| API, limits, photo checks | FastAPI, Pillow | `backend/dhoondo/api.py`, `images.py` |
| Item finding and comparing | Any VLM with an OpenAI-style API | `backend/dhoondo/vlm.py` |
| Matching model | Marqo-FashionSigLIP on ONNX Runtime, CPU only | `backend/dhoondo/embedder.py` |
| Product index | Qdrant, local folder or cloud | `backend/dhoondo/index.py` |
| Ranking | Cut-offs and fair places per brand | `backend/dhoondo/search.py` |
| Collection | Shopify product feeds | `backend/dhoondo/feeds.py`, `catalog.py`, `ingest.py` |

The VLM never does the searching. Showing it 1,567 products for every visitor would be slow and
expensive. The matching model turns each photo into numbers once, and comparing numbers is quick.
Without a VLM key the site still searches; it just can't mark items or explain matches.

## How well it works

`python evals/run.py` searches with 210 photos the index has never seen: a different photo of a product
it does hold, 30 from each of 7 brands.

| | Clean shop photo | Made to look like a phone photo |
| --- | --- | --- |
| Exact product is the first result | 60% | 50% |
| Exact product is in the first 10 | 91% | 85% |
| First 10 results are the right type | 94% | 94% |

- **"Same but in brown":** the right colour of the same design comes first 81% of the time (83 pairs).
- **Brands to compare in each search:** 2.1 of the 2.2 that sell that type, up from 1.9 before each brand
  got guaranteed places.

What these numbers don't show: the phone photos are shop photos that were tilted, darkened and blurred
by code, not real ones. The colour test uses one brand, and its setting was chosen on the same pairs.
The VLM's boxes were only checked by hand, on three photos. They fit clothes well and shoes loosely.

## Run it

You need [uv](https://docs.astral.sh/uv/) and Node 24.

```
uv sync
uv run python -m dhoondo.get_model
uv run python -m dhoondo.ingest
npm --prefix frontend ci
npm --prefix frontend run build
uv run uvicorn dhoondo.api:app
```

Open http://localhost:8000. For the VLM, copy `.env.example` to `.env` and add a key.

Tests: `uv run pytest` and `npm --prefix frontend test`.

## Where the products come from

Brands with a public product feed whose terms were read and don't forbid it: J., Gul Ahmed, Alkaram,
Bonanza Satrangi, Furor, Ndure, Servis and Stylo. Khaadi, Sapphire, Outfitters, Bata, Limelight and
Breakout are left out; `config/brands.yaml` gives each reason. Not forbidding something is not the same
as giving permission, so any brand can ask to be removed, and that takes one line.

The collector says who it is, asks for one page at a time, and stops when refused.

## Known limits

- **The catalogue is a snapshot** of 1,567 products from 27 December 2026. Shopify currently refuses the
  collector, so prices don't refresh daily yet. `docs/OPERATIONS.md` explains the fix.
- **Coverage is uneven.** Servis has no products yet, and men's shoes come almost only from Ndure.
- **The free Groq plan is small:** 100 requests a day and about 2 to 4 a minute. When it runs out, the
  site searches the whole photo instead.
- **Visitor and VLM limits are kept in memory**, so they only hold with one running copy of the server.

More: [how every part works and why](docs/EXPLAIN.md), [running the site](docs/OPERATIONS.md).

The matching model is Apache 2.0. Product names, photos and prices belong to the brands. This is a
student project and is not connected to any of them.
