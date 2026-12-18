from app.converter import build_doc, html_to_markdown

BASE = "https://help.example.com/hc/en-us/articles/42-demo"

HTML = """
<h2>Add a video</h2>
<script>alert(1)</script>
<p>See <a href="/hc/en-us/articles/7-other">this guide</a> and <a href="#faq">FAQ</a>.</p>
<img src="https://cdn.example.com/a.png" alt="Screenshot of the menu">
<img src="https://cdn.example.com/b.png" alt="image.png">
<iframe src="//www.youtube.com/embed/abc"></iframe>
<pre><code class="language-bash">ls -la
echo "## not a heading"</code></pre>
<ul><li>One</li><li>Two</li></ul>
"""


def test_headings_links_code_preserved():
    out = html_to_markdown(HTML, BASE)
    assert "## Add a video" in out
    assert "(https://help.example.com/hc/en-us/articles/7-other)" in out
    assert f"({BASE}#faq)" in out
    assert "```bash\nls -la" in out
    assert "- One" in out and "- Two" in out


def test_noise_removed():
    out = html_to_markdown(HTML, BASE)
    assert "alert(1)" not in out
    assert "cdn.example.com" not in out
    assert "[Image: Screenshot of the menu]" in out
    assert "image.png" not in out
    assert "https://www.youtube.com/embed/abc" in out


def test_build_doc_header_hash_and_h2_url():
    art = {
        "id": 42,
        "html_url": BASE,
        "title": "Demo: a 'title'",
        "body": HTML,
        "edited_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-02-02T00:00:00Z",
    }
    d1 = build_doc(art, "Getting Started", "static-800-200")
    assert d1.markdown.startswith("# Demo: a 'title'\n\nArticle URL: " + BASE)
    assert "Section: Getting Started" in d1.markdown
    assert "Last updated: 2026-01-01T00:00:00Z" in d1.markdown
    # URL repeated under H2, but NOT inserted inside fenced code blocks.
    assert d1.markdown.count("Article URL:") == 2
    assert d1.filename == "42-demo.md"
    # Deterministic hash; changes on chunking or body edits.
    assert d1.content_hash == build_doc(art, "Getting Started", "static-800-200").content_hash
    assert d1.content_hash != build_doc(art, "Getting Started", "static-400-100").content_hash
    assert (
        d1.content_hash
        != build_doc({**art, "body": HTML + "<p>new</p>"}, "Getting Started", "static-800-200").content_hash
    )
