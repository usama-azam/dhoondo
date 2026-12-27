# Data

Created by the pipeline and not kept in Git, because the product details belong to the brands.

- `qdrant/`: the product index. `python -m dhoondo.ingest` builds it, and deploying copies it to the server.
- `feeds/`: saved feed pages, for building the index without visiting the shops.
- `eval.db`: photo vectors remembered by `evals/run.py`, so a second run takes seconds.
