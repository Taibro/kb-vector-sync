"""Stateless delta sync to OpenAI Vector Store using file attributes as state."""
from __future__ import annotations

import logging
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache

log = logging.getLogger("store")


@dataclass
class Stats:
    """Summary counters for a single sync run."""

    scraped: int = 0
    added: int = 0
    updated: int = 0
    skipped: int = 0
    deleted: int = 0
    failed: int = 0
    chunks_this_run_est: int = 0
    chunks_total_est: int = 0


@dataclass
class Remote:
    """Indexed remote vector store file entry."""

    file_id: str
    content_hash: str | None
    status: str
    created_at: int


# ---------- Chunk estimation (OpenAI VectorStoreFile does not expose chunk count) ----------
@lru_cache(maxsize=1)
def _encoder():
    try:
        import tiktoken

        return tiktoken.get_encoding("o200k_base")
    except Exception:  # offline / missing wheel / BPE download error -> char-based fallback
        return None


def count_tokens(text: str) -> int:
    """Return token count using o200k_base or a 4-chars/token fallback."""
    enc = _encoder()
    return len(enc.encode(text)) if enc else max(1, len(text) // 4)


def estimate_chunks(text: str, max_tokens: int, overlap: int) -> int:
    """Estimate static chunk count for a document."""
    n = count_tokens(text)
    if n <= max_tokens:
        return 1
    return 1 + math.ceil((n - max_tokens) / (max_tokens - overlap))


# ---------- Vector store operations ----------
def get_or_create_vector_store(client, cfg) -> str:
    """Return configured vector store ID, or find/create one by name."""
    if cfg.vector_store_id:
        return cfg.vector_store_id
    for vs in client.vector_stores.list(limit=100):
        if vs.name == cfg.vector_store_name:
            return vs.id
    vs = client.vector_stores.create(name=cfg.vector_store_name)
    log.info("created vector store %s (%s)", vs.id, cfg.vector_store_name)
    return vs.id


def load_remote_index(client, vs_id: str) -> tuple[dict[str, Remote], list[Remote]]:
    """Read attributes of all vector store files -> ({article_id: Remote}, dupes).
    Older duplicate files sharing an article_id (from an interrupted run) are queued for cleanup.
    """
    index: dict[str, Remote] = {}
    dupes: list[Remote] = []
    for vf in client.vector_stores.files.list(vector_store_id=vs_id, limit=100):
        attrs = vf.attributes or {}
        aid = attrs.get("article_id")
        if aid is None:  # Ignore foreign files not managed by this job.
            continue
        cur = Remote(vf.id, attrs.get("content_hash"), vf.status, vf.created_at)
        aid = str(aid)
        if aid in index:
            older, newer = sorted([index[aid], cur], key=lambda r: r.created_at)
            dupes.append(older)
            index[aid] = newer
        else:
            index[aid] = cur
    return index, dupes


def diff(docs, remote: dict[str, Remote]):
    """Partition documents into (add, update, skip, removed_remote)."""
    add, upd, skip = [], [], []
    for d in docs:
        r = remote.get(d.article_id)
        if r is None:
            add.append(d)
        elif r.status != "completed" or r.content_hash != d.content_hash:
            upd.append((d, r))
        else:
            skip.append(d)
    live = {d.article_id for d in docs}
    gone = [r for aid, r in remote.items() if aid not in live]
    return add, upd, skip, gone


def _delete_remote(client, vs_id: str, file_id: str) -> None:
    """Detach from vector store AND delete underlying File object to avoid storage leaks."""
    for fn in (
        lambda: client.vector_stores.files.delete(file_id, vector_store_id=vs_id),
        lambda: client.files.delete(file_id),
    ):
        try:
            fn()
        except Exception as exc:
            log.warning("delete %s: %s", file_id, exc)


def _upload_one(client, vs_id: str, doc, cfg) -> str | None:
    file_id = None
    try:
        f = client.files.create(
            file=(doc.filename, doc.markdown.encode("utf-8"), "text/markdown"),
            purpose="assistants",
        )
        file_id = f.id
        vsf = client.vector_stores.files.create_and_poll(
            file_id=file_id,
            vector_store_id=vs_id,
            attributes=doc.attributes(),
            chunking_strategy=cfg.chunking_strategy,
        )
        if vsf.status != "completed":
            raise RuntimeError(f"status={vsf.status} last_error={vsf.last_error}")
        return file_id
    except Exception as exc:
        log.error("upload failed article=%s: %s", doc.article_id, exc)
        if file_id:
            _delete_remote(client, vs_id, file_id)
        return None


def sync(client, vs_id: str, docs, cfg, allow_delete: bool = True) -> Stats:
    """Sync scraped documents against the vector store using delta hashing."""
    stats = Stats(scraped=len(docs))
    remote, dupes = load_remote_index(client, vs_id)
    add, upd, skip, gone = diff(docs, remote)
    stats.skipped = len(skip)
    log.info(
        "plan: add=%d update=%d skip=%d remove=%d dupes=%d (existing=%d)",
        len(add), len(upd), len(skip), len(gone), len(dupes), len(remote),
    )

    est = lambda d: estimate_chunks(d.markdown, cfg.chunk_max_tokens, cfg.chunk_overlap_tokens)
    stats.chunks_total_est = sum(est(d) for d in docs)

    def work(item):
        doc, old = item
        new_id = _upload_one(client, vs_id, doc, cfg)
        # Upload replacement before deleting old file to avoid retrieval downtime.
        if new_id and old:
            _delete_remote(client, vs_id, old.file_id)
        return doc, old, new_id

    items = [(d, None) for d in add] + upd
    with ThreadPoolExecutor(max_workers=cfg.workers) as pool:
        for doc, old, new_id in pool.map(work, items):
            if new_id is None:
                stats.failed += 1
                continue
            stats.chunks_this_run_est += est(doc)
            if old is None:
                stats.added += 1
            else:
                stats.updated += 1

    for r in dupes:
        _delete_remote(client, vs_id, r.file_id)
        stats.deleted += 1

    if allow_delete and gone:
        if len(gone) > max(5, 0.3 * len(remote)):
            log.warning(
                "refusing to delete %d files (>30%% of store) — possible partial scrape",
                len(gone),
            )
        else:
            for r in gone:
                _delete_remote(client, vs_id, r.file_id)
                stats.deleted += 1

    vs = client.vector_stores.retrieve(vs_id)
    log.info("vector store %s: file_counts=%s usage_bytes=%s", vs_id, vs.file_counts, vs.usage_bytes)
    return stats
