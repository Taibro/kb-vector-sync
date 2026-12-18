"""Convert Zendesk HTML article bodies into clean Markdown and hashed Doc records."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from markdownify import markdownify as to_md

_DROP_TAGS = ["script", "style", "noscript", "form", "button", "svg", "nav", "footer"]
_FILE_LIKE_ALT = re.compile(r"\.(png|jpe?g|gif|webp|svg)$", re.I)
_UNSAFE_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*]')


@dataclass(frozen=True)
class Doc:
    """Normalized article document ready for local export and Vector Store upload."""

    article_id: str
    title: str
    url: str
    edited_at: str
    markdown: str
    content_hash: str

    @property
    def filename(self) -> str:
        slug = urlparse(self.url).path.rstrip("/").split("/")[-1] or self.article_id
        slug = _UNSAFE_FILENAME_CHARS.sub("-", slug).strip(" .") or self.article_id
        if len(slug) > 150:
            prefix = f"{self.article_id}-" if not slug.startswith(f"{self.article_id}-") else ""
            slug = f"{prefix}{slug}"[:150].rstrip("-.")
        return f"{slug}.md"

    def attributes(self) -> dict:
        """Vector store file attributes (<=16 keys; string values <=512 chars).
        Acts as stateless sync metadata across container runs.
        """
        return {
            "article_id": self.article_id,
            "content_hash": self.content_hash,
            "url": self.url,
            "title": self.title[:200],
            "edited_at": self.edited_at,
        }


def _code_lang(pre) -> str | None:
    classes = list(pre.get("class") or [])
    code = pre.find("code")
    if code:
        classes += list(code.get("class") or [])
    for c in classes:
        if c.startswith(("language-", "lang-")):
            return c.split("-", 1)[1]
    return None


def html_to_markdown(html: str, base_url: str) -> str:
    """Convert HTML to clean Markdown, resolving relative links against base_url."""
    soup = BeautifulSoup(html or "", "html.parser")

    for tag in soup(_DROP_TAGS):
        tag.decompose()

    # Convert embedded video iframes (YouTube/Vimeo) to plain links.
    for frame in soup.find_all("iframe"):
        src = frame.get("src")
        if not src:
            frame.decompose()
            continue
        abs_src = urljoin(base_url, src)
        link = soup.new_tag("a", href=abs_src)
        link.string = f"Video: {abs_src}"
        para = soup.new_tag("p")
        para.append(link)
        frame.replace_with(para)

    # Drop noisy image URLs while preserving meaningful alt descriptions.
    for img in soup.find_all("img"):
        alt = (img.get("alt") or "").strip()
        keep = alt and not _FILE_LIKE_ALT.search(alt)
        img.replace_with(f"[Image: {alt}]" if keep else "")

    for a in soup.find_all("a", href=True):
        a["href"] = urljoin(base_url, a["href"])

    text = to_md(
        str(soup),
        heading_style="ATX",
        bullets="-",
        code_language_callback=_code_lang,
        escape_underscores=False,
    )
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _repeat_url_under_h2(md_text: str, url: str) -> str:
    """Repeat 'Article URL:' beneath each H2 outside fenced code blocks so chunks retain citations."""
    out, in_code = [], False
    for line in md_text.splitlines():
        out.append(line)
        if line.lstrip().startswith("```"):
            in_code = not in_code
        elif not in_code and line.startswith("## "):
            out += ["", f"Article URL: {url}"]
    return "\n".join(out)


def build_doc(article: dict, section: str | None, chunk_tag: str) -> Doc:
    """Build a Doc with metadata header, cleaned Markdown body, and sha256 content hash."""
    url = article["html_url"]
    title = (article.get("title") or "").strip()
    # Prefer edited_at (changes on title/body edits) over updated_at (metadata changes).
    edited_at = article.get("edited_at") or article.get("updated_at") or ""

    body = _repeat_url_under_h2(html_to_markdown(article.get("body") or "", url), url)
    header = [f"# {title}", "", f"Article URL: {url}"]
    if section:
        header.append(f"Section: {section}")
    header.append(f"Last updated: {edited_at}")
    markdown = "\n".join(header) + "\n\n" + body + "\n"

    digest = hashlib.sha256(f"{chunk_tag}\n{markdown}".encode("utf-8")).hexdigest()
    return Doc(str(article["id"]), title, url, edited_at, markdown, digest)
