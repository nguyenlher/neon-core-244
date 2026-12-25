"""Fetch Zendesk help center articles and save them as Markdown."""

import json
import os
import time
from pathlib import Path

import requests

from .config import (ARTICLES_DIR, MANIFEST_PATH, MAX_RETRIES,
                     REQUEST_TIMEOUT_SECONDS, ZENDESK_BASE_URL, ZENDESK_LOCALE)
from .converter import sha256_text, slugify, to_markdown

API_URL = f"{ZENDESK_BASE_URL}/api/v2/help_center/{ZENDESK_LOCALE}/articles.json?per_page=100"


def get_json(session, url, *, timeout=REQUEST_TIMEOUT_SECONDS, retries=MAX_RETRIES):
    """GET JSON with retries for network and transient HTTP errors."""
    if retries < 1:
        raise ValueError("retries must be at least 1")
    for attempt in range(retries):
        last_attempt = attempt == retries - 1
        try:
            response = session.get(url, timeout=timeout)
        except requests.RequestException as exc:
            if last_attempt:
                raise RuntimeError(f"Failed to fetch {url}: {exc}") from exc
            time.sleep(2 ** attempt)
            continue
        if response.status_code == 429 or response.status_code >= 500:
            if last_attempt:
                response.raise_for_status()
            retry = (response.headers.get("Retry-After") or "").strip()
            delay = min(int(retry), 60) if retry.isdigit() else min(2 ** attempt, 30)
            time.sleep(delay)
            continue
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as exc:
            if last_attempt:
                raise RuntimeError(f"Invalid JSON from {url}: {exc}") from exc
            time.sleep(2 ** attempt)
            continue
        if not isinstance(payload, dict):
            raise RuntimeError(f"Unexpected JSON payload from {url}")
        return payload


def fetch_articles(limit=0):
    """Return validated published articles; limit=0 means all of them."""
    if limit < 0:
        raise ValueError("limit must be 0 or greater")
    articles, seen_ids, url = [], set(), API_URL
    with requests.Session() as session:
        session.headers["User-Agent"] = "OptiBotIngestion/1.0"
        while url:
            page = get_json(session, url)
            if not isinstance(page.get("articles"), list):
                raise RuntimeError(f"Invalid articles list from {url}")
            for article in page["articles"]:
                if not isinstance(article, dict):
                    continue
                article_id = str(article.get("id") or "")
                article_url = article.get("html_url") or article.get("url")
                if not article_id or article_id in seen_ids or not article_url:
                    continue
                if article.get("draft") or not article.get("body"):
                    continue
                seen_ids.add(article_id)
                articles.append(article)
                if limit and len(articles) >= limit:
                    return articles
            next_page = page.get("next_page")
            if next_page is not None and not isinstance(next_page, str):
                raise RuntimeError(f"Invalid next_page from {url}")
            url = next_page
    return articles


def load_previous_manifest(manifest_path):
    """Load and validate the previous manifest, keyed by article ID."""
    if not manifest_path.exists():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Invalid manifest {manifest_path}: {exc}") from exc
    articles = data.get("articles") if isinstance(data, dict) else None
    if not isinstance(articles, list):
        raise RuntimeError(f"Invalid manifest {manifest_path}: missing articles list")
    entries = {}
    for entry in articles:
        if not isinstance(entry, dict) or not entry.get("id"):
            raise RuntimeError(f"Invalid manifest entry in {manifest_path}")
        entries[str(entry["id"])] = entry
    return entries


def safe_markdown_path(out_dir, filename):
    """Return a direct .md child path, or None for unsafe manifest names."""
    if not isinstance(filename, str) or not filename.endswith(".md"):
        return None
    if filename in {".md", "..md"} or "/" in filename or "\\" in filename:
        return None
    return out_dir / filename


def save_articles(articles, out_dir=ARTICLES_DIR, manifest_path=MANIFEST_PATH, *, full_sync=True):
    """Write changed Markdown files; full sync removes only stale managed files."""
    out_dir, manifest_path = Path(out_dir), Path(manifest_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    previous = load_previous_manifest(manifest_path)
    managed_files = {str(entry.get("file")) for entry in previous.values()}
    added = updated = skipped = removed = 0
    written, entries = set(), []

    for article in sorted(articles, key=lambda item: str(item.get("id", ""))):
        if not isinstance(article, dict) or not article.get("id"):
            raise ValueError("Article is missing an id")
        article_id = str(article["id"])
        base = slugify(str(article.get("title") or "")) or "article"
        safe_id = slugify(article_id) or "article"
        path = out_dir / f"{base}-{safe_id}.md"
        markdown = to_markdown(article)
        digest = sha256_text(markdown)
        old_entry = previous.get(article_id)
        if path.exists() and path.name not in managed_files:
            raise RuntimeError(f"Refusing to overwrite unmanaged file: {path}")
        entry = {
            "id": article_id, "title": article.get("title", ""),
            "url": article.get("html_url") or article.get("url") or "",
            "file": path.name, "sha256": digest,
            "updated_at": article.get("updated_at") or article.get("edited_at") or "",
        }
        entries.append(entry)
        written.add(path.name)
        if old_entry and old_entry.get("sha256") == digest and path.is_file():
            try:
                if sha256_text(path.read_text(encoding="utf-8")) == digest:
                    skipped += 1
                    continue
            except (OSError, UnicodeError):
                pass
        path.write_text(markdown, encoding="utf-8")
        if old_entry is None:
            added += 1
        else:
            updated += 1

    if full_sync:
        for entry in previous.values():
            stale = safe_markdown_path(out_dir, entry.get("file"))
            if stale and stale.name not in written and stale.exists():
                stale.unlink()
                removed += 1
        manifest_entries = entries
    else:
        merged = dict(previous)
        for entry in entries:
            merged[entry["id"]] = entry
        manifest_entries = sorted(merged.values(), key=lambda item: str(item["id"]))

    manifest = {
        "schema_version": 1, "source": ZENDESK_BASE_URL, "locale": ZENDESK_LOCALE,
        "article_count": len(manifest_entries), "articles": manifest_entries,
    }
    temp_path = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    temp_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(manifest_path)
    return {"added": added, "updated": updated, "skipped": skipped, "removed": removed}


def parse_max_articles(value):
    """Parse MAX_ARTICLES without silently accepting negative values."""
    try:
        limit = int(value)
    except ValueError as exc:
        raise ValueError("MAX_ARTICLES must be a non-negative integer") from exc
    if limit < 0:
        raise ValueError("MAX_ARTICLES must be 0 or greater")
    return limit


def main():
    try:
        limit = parse_max_articles(os.getenv("MAX_ARTICLES", "0"))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    found = fetch_articles(limit)
    summary = save_articles(found, full_sync=(limit == 0))
    print(
        f"fetched={len(found)} added={summary['added']} updated={summary['updated']} "
        f"skipped={summary['skipped']} removed={summary['removed']} full_sync={limit == 0}"
    )


if __name__ == "__main__":
    main()
