# kb-sync

Scrape Zendesk Help Center articles → clean Markdown → delta-sync into an OpenAI Vector Store → answer support questions with `file_search`. Runs once and exits (`0` on success, `1` on upload failures), ready for daily scheduled execution.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.sample .env                                  # set API_KEY (OpenAI API key)
```

## Run locally

```bash
DRY_RUN=true python main.py                          # scrape & write Markdown only
python main.py                                       # run 1: added=N; run 2: skipped=N
python scripts/ask.py "How do I add a YouTube video?"
pytest -q
```

## Docker

```bash
docker build -t kb-sync .
docker run --rm -e API_KEY=sk-... kb-sync            # runs once, exits 0
docker run --rm -e API_KEY=sk-... kb-sync main.py    # equivalent explicit entrypoint
```

## Daily job

- Vector Store: `optibot-support-docs` (`vs_6b24e3482d9c8191bded2c6f53f54b46`) — **399** published articles indexed (`1204` est. chunks, `3,373,627` bytes).
- Scheduled daily at `0 2 * * *` UTC on an **Oracle Cloud (OCI) Ubuntu VM** (Docker + `cron`), deployed via [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml) — [deployment & cron verification log](https://github.com/Taibro/kb-vector-sync/actions/runs/50258839673/job/155012332989).
- Public run log & `last_run.json` artifact: [GitHub Actions `run-sync-once`](https://github.com/Taibro/kb-vector-sync/actions/runs/50259280052).
- Initial full sync: `RESULT added=396 updated=0 skipped=3 deleted=0 failed=0 | est. chunks this run=1187, total=1204` (after 3-article smoke test).
- Repeat Docker delta run (`docker run --rm -e API_KEY=... kb-sync`, exit `0`): `RESULT added=0 updated=0 skipped=399 deleted=0 failed=0 | est. chunks this run=0, total=1204`.

## Design notes

- **Source:** Zendesk Help Center API (`articles.json` + `sections.json`) with cursor pagination (`page[size]=100`), exponential backoff + `Retry-After` handling on `429`, and drafts skipped.
- **Markdown:** Headings (ATX), lists, tables, and fenced code blocks (with language tags) preserved; relative links resolved to absolute URLs; script/nav noise and image URLs stripped (meaningful `alt` kept); video `<iframe>` embeds converted to `Video: <url>` links. Each file starts with `Article URL:` and repeats it beneath every `## ` heading (outside code fences) so retrieved chunks keep citation URLs.
- **Chunking:** Static `800` tokens / `200` overlap, 1 file per article. Keeps multi-step how-to guides intact inside single chunks while halving overlap vs. OpenAI's default (`400`) to reduce duplicate embedding volume and maintain a 1:1 article-to-file mapping for clean delta updates and citations.
- **Stateless delta sync:** `sha256(chunk_tag + markdown)` is stored in each vector store file's `attributes` (`article_id`, `content_hash`, `url`, `title`, `edited_at`). Each run diffs scraped docs against vector store `attributes` → add / update / skip / delete. Updates upload the new version *before* deleting the old file (from both the vector store and Files storage). Includes duplicate cleanup and a mass-delete guard (`>30%` removal blocked).
- **Logging:** File counts (`added`/`updated`/`skipped`/`deleted`/`failed`) are exact; chunk counts are **estimates** (`est.`, computed via `tiktoken` `o200k_base`) because OpenAI's Vector Store file API does not expose actual chunk counts.
- **Assistant replacement:** OpenAI sunset the Assistants API on 26 Aug 2026; the support bot uses an OpenAI Playground **Prompt** + Responses API `file_search` over the same Vector Store with the verbatim system prompt.

## Sample answer

![OptiBot Playground answer with citations](docs/answer.png)

## What was cut / next steps

- No A/B evaluation across multiple chunk sizes (e.g., `800/200` vs `400/100`) yet.
- Partially failed uploads rely on the next daily scheduled run (or immediate rerun) rather than an internal dead-letter queue or alerting webhook.
