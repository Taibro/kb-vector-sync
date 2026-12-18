from types import SimpleNamespace as NS

from app.converter import build_doc
from app.store import Remote, diff, estimate_chunks, load_remote_index


def doc(i, body="<p>x</p>"):
    return build_doc(
        {
            "id": i,
            "html_url": f"https://h/hc/en-us/articles/{i}-a",
            "title": f"T{i}",
            "body": body,
            "edited_at": "2026-01-01",
        },
        None,
        "tag",
    )


def test_diff_add_update_skip_remove():
    d_same, d_changed, d_new = doc(1), doc(2, "<p>v2</p>"), doc(3)
    remote = {
        "1": Remote("f1", d_same.content_hash, "completed", 1),
        "2": Remote("f2", "old-hash", "completed", 1),
        "9": Remote("f9", "zzz", "completed", 1),
    }
    add, upd, skip, gone = diff([d_same, d_changed, d_new], remote)
    assert [d.article_id for d in add] == ["3"]
    assert [d.article_id for d, _ in upd] == ["2"]
    assert [d.article_id for d in skip] == ["1"]
    assert [r.file_id for r in gone] == ["f9"]


def test_failed_remote_file_is_reuploaded():
    d = doc(1)
    _, upd, skip, _ = diff([d], {"1": Remote("f1", d.content_hash, "failed", 1)})
    assert len(upd) == 1 and not skip


class FakeClient:
    def __init__(self, files):
        self.vector_stores = NS(files=NS(list=lambda vector_store_id, limit: iter(files)))


def test_load_remote_index_ignores_foreign_files_and_dedupes():
    files = [
        NS(id="a", attributes={"article_id": "1", "content_hash": "h"}, status="completed", created_at=1),
        NS(id="b", attributes={"article_id": 1, "content_hash": "h"}, status="completed", created_at=5),
        NS(id="c", attributes=None, status="completed", created_at=2),
    ]
    idx, dupes = load_remote_index(FakeClient(files), "vs_1")
    assert list(idx) == ["1"] and idx["1"].file_id == "b"
    assert [r.file_id for r in dupes] == ["a"]


def test_estimate_chunks_monotonic():
    short = estimate_chunks("hello world", 800, 200)
    long = estimate_chunks("hello world " * 3000, 800, 200)
    assert short == 1 and long > short
