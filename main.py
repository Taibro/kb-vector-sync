"""Entrypoint: scrape -> convert to Markdown -> delta sync to OpenAI Vector Store -> exit."""
from __future__ import annotations

import json
import logging
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from openai import OpenAI

from app.config import load_config
from app.converter import build_doc
from app.scraper import ZendeskClient
from app.store import get_or_create_vector_store, sync

log = logging.getLogger("main")


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stdout,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    started = time.time()
    cfg = load_config()

    # 1) Scrape + convert
    zd = ZendeskClient(cfg.base_url, cfg.locale)
    sections = zd.sections()
    docs = []
    for art in zd.iter_articles():
        if art.get("draft"):
            continue
        docs.append(build_doc(art, sections.get(art.get("section_id")), cfg.chunk_tag))
        if cfg.max_articles and len(docs) >= cfg.max_articles:
            break
    if not docs:
        log.error("no articles scraped")
        return 1

    out = Path(cfg.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for d in docs:
        (out / d.filename).write_text(d.markdown, encoding="utf-8")
    log.info("scraped %d articles -> %s", len(docs), out)

    summary: dict = {
        "started_at": datetime.fromtimestamp(started, timezone.utc).isoformat(),
        "scraped": len(docs),
        "dry_run": cfg.dry_run,
    }
    exit_code = 0
    if not cfg.dry_run:
        # 2) Delta sync to Vector Store
        client = OpenAI(api_key=cfg.api_key, max_retries=5)
        vs_id = get_or_create_vector_store(client, cfg)
        stats = sync(client, vs_id, docs, cfg, allow_delete=cfg.max_articles == 0)
        summary |= asdict(stats) | {"vector_store_id": vs_id, "chunking": cfg.chunk_tag}
        exit_code = 0 if stats.failed == 0 else 1
        log.info(
            "RESULT added=%d updated=%d skipped=%d deleted=%d failed=%d | est. chunks this run=%d, total=%d",
            stats.added,
            stats.updated,
            stats.skipped,
            stats.deleted,
            stats.failed,
            stats.chunks_this_run_est,
            stats.chunks_total_est,
        )

    summary["duration_s"] = round(time.time() - started, 1)
    art_dir = Path(cfg.artifacts_dir)
    art_dir.mkdir(parents=True, exist_ok=True)
    (art_dir / "last_run.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    log.info("SUMMARY %s", json.dumps(summary))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
