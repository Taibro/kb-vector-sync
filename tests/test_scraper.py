from app.scraper import ZendeskClient


def test_cursor_pagination_follows_links_next(monkeypatch):
    pages = {
        "https://h/api/v2/help_center/en-us/articles.json": {
            "articles": [{"id": 1}, {"id": 2}],
            "meta": {"has_more": True},
            "links": {"next": "https://h/next?page[after]=abc"},
        },
        "https://h/next?page[after]=abc": {
            "articles": [{"id": 3}],
            "meta": {"has_more": False},
            "links": {"next": None},
        },
    }
    zd = ZendeskClient("https://h/")
    monkeypatch.setattr(zd, "_get", lambda url, params=None, retries=5: pages[url])
    assert [a["id"] for a in zd.iter_articles()] == [1, 2, 3]
