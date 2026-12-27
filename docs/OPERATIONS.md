# Running the site

Commands run from the project folder. `uv` runs them inside the project's own Python environment.

## Put it online

The site is one container: the Python server, the matching model, the built website and the product
index. There is no separate database to keep alive.

### Google Cloud Run (recommended)

The [monthly free allowance](https://cloud.google.com/run/pricing) is 180,000 CPU-seconds,
360,000 GiB-seconds of memory and 2 million requests in `us-central1`, checked in December 2026.
It needs a billing card. Storing the container can cost a few cents a month.

1. Create a Google Cloud project, turn on billing, and set a budget alert.
2. Install the [gcloud tool](https://cloud.google.com/sdk/docs/install), then run `gcloud init`.
3. Build the index on your laptop first (see the README). It is copied into the container.
4. Deploy:

   ```
   gcloud run deploy dhoondo --source . --region us-central1 --allow-unauthenticated --cpu 2 --memory 1Gi --max-instances 1 --set-env-vars MODEL_THREADS=2,TRUSTED_PROXY_HOPS=1
   ```

5. In the Cloud Run page, open the service, choose "Edit and deploy new revision", and add
   `VLM_API_KEY` under "Variables and secrets". Never put the key in a file you commit.

`--max-instances 1` caps the cost, and it is also needed for the limits below: each running copy
counts visitors and VLM requests separately.

### Render (no Google account)

The [free plan](https://render.com/docs/free) has 512 MB of memory and a tenth of a CPU. One photo
search takes several seconds there, and the first visit after 15 quiet minutes waits for a restart.
It builds from a Git repository, which leaves out the index, so Render also needs Qdrant Cloud.

### Qdrant Cloud (for a bigger catalogue)

Set `QDRANT_URL` and `QDRANT_API_KEY`, then run the pipeline again. No code changes. A
[free cluster](https://qdrant.tech/documentation/cloud/create-cluster/) pauses after one unused week
and is deleted after four, which is why the index ships inside the container by default.

## The VLM key

Groq's free plan allows this model 100 requests a day, and each minute 7,000 tokens in and 1,000 out.
Finding items uses about 1,600 in and 200 out, so expect 2 to 4 visitors a minute before the site falls
back to searching the whole photo. For more, upgrade there or use another provider: change
`VLM_BASE_URL` and `VLM_MODEL` in `.env`. The log shows the tokens each request used.

If a key was ever pasted into a chat, a commit or a screenshot, delete it at the provider and make a new
one.

## Limits on strangers

| Setting | What it stops |
| --- | --- |
| `REQUESTS_PER_MINUTE` | One visitor flooding the server |
| `VLM_DAILY_LIMIT` | All visitors together using up the VLM quota. The count restarts with the server, so also set a spending limit at the provider |
| `TRUSTED_PROXY_HOPS` | Visitors faking their address to dodge the first limit |

After deploying, check the last one. Send 40 quick requests that each claim a different address:

```
for i in $(seq 40); do curl -s -o /dev/null -w "%{http_code} " -H "X-Forwarded-For: 10.0.0.$i" -F 'options={"text":"boots"}' https://YOUR-SITE/api/search; done
```

The last ones should answer `429`. If all answer `200`, the number is too high. Then search from
your phone on mobile data: if that is refused too, everyone shares one limit and it is too low.

## Refresh products and prices

```
uv run python -m dhoondo.ingest                  # every brand
uv run python -m dhoondo.ingest --brand ndure    # one brand
uv run python -m dhoondo.ingest --saved data/feeds  # saved pages, visits no feed
```

Then deploy again. The pipeline only downloads photos it hasn't seen. It never removes a brand's
products when the feed was incomplete or suddenly lists less than half of what is stored.

**Known limit.** Shopify limits bots, "most strictly when unsigned", and refused this collector
during development (HTTP 429). It stops when refused; it doesn't disguise itself. Until this is
solved the catalogue is a snapshot, and the site shows the date prices were last checked. Two fixes:

- **Sign requests** with [Web Bot Auth](https://shopify.dev/docs/api/usage/web-bot-auth). You host a
  public key on your own site, register it with Shopify, and sign each request. Verified bots get
  higher limits. This needs the site to be online first.
- **Ask the brands.** An email asking for permission, or a product feed, also settles the question
  of whether they are happy to be listed.

## Add or remove a brand

Edit `config/brands.yaml`. Read the brand's `robots.txt` and terms first; if either says no, list it
under `excluded` with the reason.

**If a brand asks to be taken down:** set `enabled: false`, run the pipeline, and deploy. Its
products are deleted from the index at the start of the run, before any shop is contacted.

## When something breaks

| What you see | Cause and fix |
| --- | --- |
| No boxes on the photo, no "What's different?" | No VLM key, the daily limit is used up, or the provider is down. Search still works. Look for `VLM unavailable` in the log |
| "Too many searches in a short time" for everyone | `TRUSTED_PROXY_HOPS` is too low |
| `already accessed by another instance of Qdrant client` | The local index opens in one program at a time. Stop the server before running the pipeline |
| Results got worse after a change | Run `uv run python evals/run.py --check`, which fails below the quality floors |
