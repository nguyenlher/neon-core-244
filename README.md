# OptiBot — Support Assistant

Mini-clone of OptiBot: scrapes Help Center articles into clean Markdown, uploads them via the Gemini File Search API, answers support questions with cited URLs, and runs as a daily Docker job on OCI.

## Setup

Requires Python 3.14, [uv](https://docs.astral.sh/uv/), and a Gemini API key.

```bash
cp .env.sample .env   # set API_KEY
uv sync
source .venv/bin/activate
```

## Run locally

```bash
python -m optibot.scraper       # 399 articles -> articles/*.md + manifest.json
python -m optibot.uploader      # API upload: new/changed docs -> File Search Store
python -m optibot.assistant "How do I add a YouTube video?"
python main.py                  # daily job: re-scrape + delta upload
```

Docker (entrypoint `python main.py`; exits `0` on success, `1` on failure):

```bash
docker build -t neon-core-244 .
docker run --rm -e API_KEY=... neon-core-244
```

## Daily job logs

**Public OCI log links:**

Job logs: https://objectstorage.ap-singapore-1.oraclecloud.com/p/BC-pLo_vO3n2l8ghEMdvY6wPDAXdhIgEzPp_kW7pBLxg8RavQIneIKrezM6tfhNH/n/axvwboku2fxy/b/optibot-logs/o/history.log

Last run artifact: https://objectstorage.ap-singapore-1.oraclecloud.com/p/vv_DV5F_X5eeJrhkN4satSkW0rrQeoYXjUrP2JlhT1EAK95z-r_8w4TXhEYOtgxZ/n/axvwboku2fxy/b/optibot-logs/o/latest.log

## Assistant and sample answer

Uses `gemini-3.5-flash-lite` and File Search Store `optibot-optisigns-support` with the required system prompt:

```text
You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply.
```

Answers are grounded only in uploaded docs; `Article URL:` citations come from grounding metadata, up to 3 per reply.

![OptiBot answering "How do I add a YouTube video?"](docs/assistant-demo.png)

*Sample run: OptiBot answers "How do I add a YouTube video?" using the uploaded docs and cites the source with an `Article URL:` line.*

## Ingestion, chunking, and delta sync

- Scrapes **399** published Zendesk Help Center articles to `<slug>-<id>.md`; `articles/manifest.json` records ID, title, URL, filename, SHA-256, and timestamp.
- Cleaning removes scripts/styles/nav/forms, resolves relative links/images, converts embeds to links, and preserves headings, links, code blocks, tables, and images.
- Each H2 gets an `Article URL:` line outside code fences so chunks remain citable.
- Uploads use the File Search Store API (`upload_to_file_search_store`, no UI) with whitespace chunking `max_tokens_per_chunk=512`, `max_overlap_tokens=50`: **399 files, ~931 chunks** (`count_chunks` estimate; API has no exact count).
- Delta sync keys docs as `optibot:<article_id>:<sha256>`; uploads only new/changed docs and removes stale managed docs.

## Daily job deployment

`main.py` re-scrapes, detects new/updated articles by SHA-256, uploads only the delta, logs `fetched added updated skipped removed files chunks`, writes `latest.log`, `latest.json`, `history.log`, and `runs/<run_id>.json`, and exits `0`/`1`.

On OCI (`/opt/neon-core-244`), `deploy/neon-core-244.service` + `deploy/neon-core-244.timer` run `deploy/run_daily.sh` daily at 02:00 UTC via Docker and publish logs to OCI Object Storage using instance principal.

## Tests

```bash
pytest -q
```
