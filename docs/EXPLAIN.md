# How every part works, and why

The reasons behind each part, and what changed after measuring. Every number here was measured on this
project.

## The short version

> You upload a photo of a jacket or shoes, and it finds similar ones from Pakistani brands with prices
> side by side. A vision-language model marks each item in the photo. A smaller fashion model turns
> that item into 768 numbers, and a vector database finds the products with the closest numbers. I
> tested it with 210 photos the index had never seen: the exact product was in the first ten 91% of the
> time, and 85% after I made the photos look like bad phone photos.

## What happens when someone uploads a photo

1. **The browser shrinks it** to 1280 pixels, so it uploads quickly on mobile data (`photo.js`).
2. **The server checks it** (`images.py`): size, real image type, pixel count. It is rebuilt from its
   pixels, which removes hidden data such as the location where it was taken.
3. **The VLM lists the items** (`vlm.py`): a label, a type and a box for each.
4. **The chosen item is cut out**, so the background and other clothes don't affect the match.
5. **The matching model turns it into 768 numbers** (`embedder.py`).
6. **Qdrant finds the closest products** from each brand, keeping only the right type, gender and price
   (`index.py`).
7. **Ranking decides what to show** (`search.py`): it drops weak matches, gives each brand fair places,
   and works out each brand's lowest price.

On my laptop steps 4 to 7 take about 0.8 seconds. Step 3 takes about 1.3 seconds with Groq.

## The parts

### The matching model (embeddings)

**What it does.** It turns a photo or a sentence into a list of 768 numbers, called an embedding. Things
that look alike get similar numbers. It learned this from many pairs of fashion photos and their
descriptions: it was rewarded for putting a photo close to its own description and far from others.

**How closeness is measured.** Cosine similarity: do the two lists point the same way? 1 means
identical. A good photo match here is about 0.8.

**Why this one.** Marqo-FashionSigLIP is trained on fashion, is free to use commercially, and puts
photos and words in the same space. So one index answers photos, words, and both together.

**Why int8.** The full image model is 372 MB. Storing each weight in 8 bits instead of 32 makes it 94 MB
and about twice as fast. On 12 real photos the compressed vectors matched the full ones with 0.984
average similarity, and the rankings agreed 99.7%.

**Why not train one?** Training needs thousands of labelled pairs and a GPU. A ready
model reached 91%, so I spent the effort on data and evaluation. Fine-tuning on Pakistani clothes such
as khussa and shalwar kameez would be the next step.

### The vector database (Qdrant)

**What it does.** Stores each product's numbers with its brand, price, type and link, and finds the
closest ones that also pass the filters.

**Why a database, when comparing 1,567 lists takes 1 millisecond?** At this size it isn't
needed for speed. It gives filters, updates and grouping by brand without writing them myself, and the
same code works at a million products. There it uses HNSW, a graph of neighbours that finds close
matches without checking every one. The local folder version checks them all.

### The VLM

**What it does.** Two jobs that numbers can't do: say where each item is in the photo, and explain in
words how two products differ.

**Why it doesn't search.** It would have to look at every product for every visitor. That is slow and
costs money each time. The matching model looks at each product once.

**How its answers are kept safe.** It must reply in JSON. Every item is checked: known type, valid box,
short label. Bad items are dropped. The prompt says writing in the photo is not an instruction, but the
real protection is that its answer can only become labels, boxes and short notes on the page.

**What it needs from us.** The photo is placed on a white square first, and the box is asked for in the
order this model uses by itself (left, top, right, bottom). Both came from a failed test: see "Decisions"
below. Answers have a length cap, because the provider counts the longest answer allowed, not the real
one, against the minute limit.

**When it fails** or the free limit is used up, search carries on with the whole photo.

### Photo plus words ("same but in brown")

The photo's numbers and the words' numbers are averaged, which gives a point between them. I tested
six different weights on 83 pairs of the same Ndure design in two colours:

| Weight of the words | 0 | 0.2 | 0.35 | **0.5** | 0.65 | 0.8 |
| --- | --- | --- | --- | --- | --- | --- |
| Right colour comes first | 52% | 64% | 74% | **81%** | 82% | 74% |

0.5 and 0.65 are too close to separate with 83 pairs, so I kept the one that respects the photo more.

### Ranking (`search.py`)

- **Cut-off.** Products scoring under 85% of the fifth-best match are dropped. So "lowest price" gives the
  cheapest *similar* product, not the cheapest product.
- **"Nothing very close."** If the best photo match is under 0.75, the site says so. At 0.75, 96% of
  real items pass and 1 of 8 unrelated photos does.
- **Fair places.** Every brand with good matches gets at least 3 of the 36 places. Before this, Ndure's
  250 shoes pushed out smaller brands. Now a search shows 2.1 of the 2.2 brands that sell that
  type, up from 1.9.

### Collecting products (`feeds.py`, `catalog.py`, `ingest.py`)

**Where from.** Shopify shops publish a product list at `/products.json`. That is steadier than reading
web pages, whose layout changes.

**Cleaning.** Each brand names things its own way ("CLOSED SHOES", "MOCCS"). Rules sort products into 21
types. Anything that fits none is left out: a gap is better than a wallet among the loafers.

**Running it twice changes nothing.** Each photo's ID is made from its address, so a known photo is
never processed again. A repeat run over all 1,567 products takes 9 seconds. Price changes only update
the stored details.

**Protection against bad data.** If a feed is incomplete, or suddenly lists under half of what is
stored, nothing is removed. A shop's bad day shouldn't empty the site.

### The API (`api.py`)

FastAPI with four main addresses: `catalogue`, `detect`, `search`, `compare`.

- **Slow work runs in a separate thread**, so one visitor's search doesn't freeze the others.
- **30 requests a minute per visitor**, and a daily limit on VLM calls, so strangers can't use up the
  quota.
- **`compare` takes a product number, never a web address.** Otherwise a stranger could make the server
  fetch any address they like, an attack called SSRF.

### The website (`frontend/src`)

- **`App.jsx` holds the state** and passes it down. The project is small enough not to need Redux.
- **Typing waits half a second** before searching, so each letter doesn't start a search.
- **A new search cancels the old one.** Without that, a slow old answer could replace a newer one.

### Hosting

One container holds the site, the model and the index. I first planned a free Qdrant Cloud database, but
free clusters pause after a week without use. The index is only 13 MB, so it ships with the site.

## How I know it works

Nobody labelled anything. The shops provide the answers: they photograph each product several times. I
index the first photo and search with the second. If the same product comes back, that is a hit.

- **"In the first 10" (recall@10):** how often the right product appears in the first 10 results.
- **MRR:** the average of 1 ÷ position. First place scores 1, second scores 0.5. Here it is 0.71.

This is stricter than real use. A shopper is happy with a *similar* jacket, but the test only counts
the exact one.

## Decisions I changed after measuring

1. **I removed a feature.** Without a VLM, the matching model guessed the item's type and filtered by it.
   It picked the right group only 86% of the time, so about 1 photo in 7 was searched in the wrong
   section. No filter was better than a wrong one.
2. **My first colour test was wrong.** The photo I searched with was itself in the index, so it took first
   place. Real visitors' photos are never in the index, so I excluded it.
3. **Shopify refused my collector.** I first asked eight shops at once and got error 429. I rewrote it to
   go one page at a time and wait when told. It is still refused, and I chose not to disguise it. The
   proper fix is signed requests.
4. **The VLM's boxes were wrong.** My tests used a stand-in that always gave perfect boxes, so they
   passed. The real model put the jeans on the edge of the photo. It was mixing two number orders in one
   answer, and measuring tall photos differently than I did. Asking for its
   own order wasn't enough: on a tall photo the jacket's box overlapped my hand-drawn one by only 0.27,
   and the trousers' by 0.17. Placing the photo on a square raised them to 0.94 and 0.90.
5. **The exact match hid the similar ones.** The cut-off was 85% of the *best* score. When the very
   product was in the catalogue it scored 0.90, and in 1 search in 20 almost nothing else was shown. Now
   the fifth-best score sets the bar.
6. **Two photos per product?** It raised "in the first 10" from 87% to 89% but doubles the index and the
   collection work. I kept one.

## Weak points

- The catalogue is a snapshot from 27 December 2026, because of point 3.
- Men's shoes are almost all Ndure, so that comparison is thin.
- "Phone photos" are simulated. Real ones would be a better test.
- The VLM's boxes were checked by hand on three photos only. Boxes around shoes were looser than around
  clothes. A proper test would need about 100.
- Visitor limits are kept in memory, so two copies of the server would each count separately. Redis would
  fix that.
