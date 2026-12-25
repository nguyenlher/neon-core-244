"""Turn Zendesk Help Center article HTML into clean Markdown."""

import hashlib
import re
import unicodedata
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from markdownify import markdownify

# Lines that toggle a Markdown code fence.
FENCE = re.compile(r"^\s*(```|~~~)")


def slugify(value: str) -> str:
    """Turn an article title into a safe filename piece."""
    ascii_value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
    return slug[:100].rstrip("-")


def clean_html(html: str, base_url: str = "") -> str:
    """Remove page chrome, resolve URLs, and turn videos into links."""
    soup = BeautifulSoup(html or "", "html.parser")

    for tag in soup(["script", "style", "nav", "form"]):
        tag.decompose()

    for tag in soup.find_all(True):
        for attribute in ("href", "src"):
            value = tag.get(attribute)
            if value and base_url:
                tag[attribute] = urljoin(base_url, value)

    for tag in soup(["iframe", "video"]):
        src = tag.get("src")
        if not src:
            source = tag.find("source")
            src = source.get("src") if source else None
        if not src:
            tag.decompose()
            continue
        link = soup.new_tag("a", href=src)
        link.string = "Embedded video"
        tag.replace_with(link)

    return str(soup)


def add_url_under_h2(markdown: str, url: str) -> str:
    """Repeat the source URL under each H2 so later chunks can still cite it."""
    lines = []
    in_code = False

    for line in markdown.splitlines():
        lines.append(line)
        if FENCE.match(line):
            in_code = not in_code
        elif not in_code and line.startswith("## "):
            lines.extend(["", f"Article URL: {url}"])

    return "\n".join(lines)


def collapse_blank_lines(markdown: str) -> str:
    """Keep at most one blank line outside code fences."""
    output = []
    in_code = False
    blank_lines = 0

    for line in markdown.splitlines():
        if FENCE.match(line):
            in_code = not in_code
            output.append(line)
            blank_lines = 0
            continue

        if in_code:
            output.append(line)
            continue

        if not line.strip():
            blank_lines += 1
            if blank_lines == 1:
                output.append("")
            continue

        blank_lines = 0
        output.append(line)

    return "\n".join(output).strip()


def to_markdown(article: dict) -> str:
    """Convert one Zendesk article to Markdown with citation metadata."""
    url = article.get("html_url") or article.get("url") or ""
    body = markdownify(
        clean_html(article.get("body") or "", url),
        heading_style="ATX",
        bullets="-",
        table_infer_header=True,
    )
    body = collapse_blank_lines(body)
    body = add_url_under_h2(body, url)
    title = re.sub(r"\s+", " ", str(article.get("title") or "Untitled")).strip()
    return f"# {title}\n\nArticle URL: {url}\n\n{body}\n"


def sha256_text(text: str) -> str:
    """Return the SHA-256 hash used to detect article changes."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
