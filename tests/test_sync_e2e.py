"""Run sync() three times against an in-memory FakeOpenAI client."""
import itertools
from types import SimpleNamespace as NS

from app.config import Config
from app.converter import build_doc
from app.store import sync


class FakeOpenAI:
    def __init__(self):
        self._ids = itertools.count(1)
        self.files_store, self.vsf = {}, {}
        self.files = NS(create=self._create, delete=lambda fid: self.files_store.pop(fid, None))
        self.vector_stores = NS(
            files=NS(create_and_poll=self._attach, list=self._list, delete=self._detach),
            retrieve=lambda vs: NS(file_counts={"completed": len(self.vsf)}, usage_bytes=0),
        )

    def _create(self, file, purpose):
        fid = f"file-{next(self._ids)}"
        self.files_store[fid] = file[0]
        return NS(id=fid)

    def _attach(self, file_id, vector_store_id, attributes, chunking_strategy):
        self.vsf[file_id] = NS(
            id=file_id,
            attributes=attributes,
            status="completed",
            created_at=next(self._ids),
            last_error=None,
        )
        return self.vsf[file_id]

    def _list(self, vector_store_id, limit):
        return iter(list(self.vsf.values()))

    def _detach(self, file_id, vector_store_id):
        self.vsf.pop(file_id, None)


CFG = Config("k", "m", "n", "", "https://h", "en-us", "d", "a", 0, 800, 200, 2, False)


def make_docs(n, changed=()):
    return [
        build_doc(
            {
                "id": i,
                "html_url": f"https://h/hc/en-us/articles/{i}-a",
                "title": f"T{i}",
                "body": f"<p>body {i}{' v2' if i in changed else ''}</p>",
                "edited_at": "x",
            },
            None,
            CFG.chunk_tag,
        )
        for i in range(1, n + 1)
    ]


def test_three_runs():
    client = FakeOpenAI()
    s1 = sync(client, "vs", make_docs(5), CFG)
    assert (s1.added, s1.updated, s1.skipped, s1.failed) == (5, 0, 0, 0)

    s2 = sync(client, "vs", make_docs(5), CFG)
    assert (s2.added, s2.updated, s2.skipped) == (0, 0, 5)

    s3 = sync(client, "vs", make_docs(5, changed={2}), CFG)
    assert (s3.added, s3.updated, s3.skipped) == (0, 1, 4)
    assert len(client.vsf) == 5 and len(client.files_store) == 5


def test_scrape_gap_does_not_mass_delete():
    client = FakeOpenAI()
    sync(client, "vs", make_docs(20), CFG)
    s = sync(client, "vs", make_docs(2), CFG)
    assert s.deleted == 0 and len(client.vsf) == 20
