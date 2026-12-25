import json

import optibot.scraper as scraper


def make_article(article_id: int, title: str, body: str = "<p>Body</p>", **extra) -> dict:
    return {
        "id": article_id,
        "title": title,
        "html_url": f"https://support.optisigns.com/hc/en-us/articles/{article_id}-{title.replace(' ', '-')}",
        "updated_at": "2026-01-01T00:00:00Z",
        "body": body,
        **extra,
    }


def test_fetch_articles_paginates_filters_invalid_and_applies_limit(monkeypatch):
    pages = {
        "page1": {
            "articles": [
                make_article(1, "One"),
                make_article(2, "Draft", draft=True),
                make_article(3, "No body", body=""),
                {"id": 99, "title": "No URL", "body": "<p>x</p>"},
            ],
            "next_page": "page2",
        },
        "page2": {
            "articles": [make_article(4, "Four"), make_article(5, "Five")],
            "next_page": None,
        },
    }

    def fake_get_json(session, url, **kwargs):
        return pages[url]

    monkeypatch.setattr(scraper, "API_URL", "page1")
    monkeypatch.setattr(scraper, "get_json", fake_get_json)

    all_articles = scraper.fetch_articles()
    limited_articles = scraper.fetch_articles(limit=2)

    assert [article["id"] for article in all_articles] == [1, 4, 5]
    assert [article["id"] for article in limited_articles] == [1, 4]


def test_get_json_retries_server_error(monkeypatch):
    class Response:
        def __init__(self, status, payload=None):
            self.status_code = status
            self.headers = {}
            self._payload = payload

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self):
            return self._payload

    class Session:
        def __init__(self):
            self.calls = 0

        def get(self, url, timeout):
            self.calls += 1
            if self.calls == 1:
                return Response(503)
            return Response(200, {"ok": True})

    monkeypatch.setattr(scraper.time, "sleep", lambda seconds: None)
    session = Session()

    assert scraper.get_json(session, "https://example.com") == {"ok": True}
    assert session.calls == 2


def test_get_json_rejects_non_positive_retries():
    try:
        scraper.get_json(None, "https://example.com", retries=0)
    except ValueError as exc:
        assert "retries" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_parse_max_articles_rejects_negative_values():
    assert scraper.parse_max_articles("0") == 0
    assert scraper.parse_max_articles("5") == 5
    try:
        scraper.parse_max_articles("-1")
    except ValueError as exc:
        assert "MAX_ARTICLES" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_full_sync_writes_manifest_hashes_and_skips_unchanged_articles(tmp_path):
    out_dir = tmp_path / "articles"
    manifest_path = out_dir / "manifest.json"
    articles = [make_article(20, "Same Title"), make_article(10, "Same Title")]

    first = scraper.save_articles(articles, out_dir=out_dir, manifest_path=manifest_path)
    second = scraper.save_articles(articles, out_dir=out_dir, manifest_path=manifest_path)

    assert first["added"] == 2
    assert first["updated"] == 0
    assert second["added"] == 0
    assert second["updated"] == 0
    assert second["skipped"] == 2
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["article_count"] == 2
    assert [entry["id"] for entry in manifest["articles"]] == ["10", "20"]
    assert [entry["file"] for entry in manifest["articles"]] == ["same-title-10.md", "same-title-20.md"]
    assert all(len(entry["sha256"]) == 64 for entry in manifest["articles"])


def test_full_sync_removes_only_managed_stale_files(tmp_path):
    out_dir = tmp_path / "articles"
    manifest_path = out_dir / "manifest.json"
    scraper.save_articles(
        [make_article(1, "One"), make_article(2, "Two")],
        out_dir=out_dir,
        manifest_path=manifest_path,
    )
    manual_file = out_dir / "manual.md"
    manual_file.write_text("keep me", encoding="utf-8")

    summary = scraper.save_articles(
        [make_article(1, "One", body="<p>Updated</p>"), make_article(3, "Three")],
        out_dir=out_dir,
        manifest_path=manifest_path,
    )

    assert summary["updated"] == 1
    assert summary["added"] == 1
    assert summary["removed"] == 1
    assert not (out_dir / "two-2.md").exists()
    assert manual_file.exists()
    assert (out_dir / "one-1.md").exists()
    assert (out_dir / "three-3.md").exists()


def test_limited_sync_does_not_delete_or_overwrite_and_uses_id_fallback(tmp_path):
    out_dir = tmp_path / "articles"
    manifest_path = out_dir / "manifest.json"
    scraper.save_articles(
        [make_article(1, "Same Title"), make_article(2, "Two")],
        out_dir=out_dir,
        manifest_path=manifest_path,
    )

    summary = scraper.save_articles(
        [make_article(3, "Same Title"), make_article(4, "***")],
        out_dir=out_dir,
        manifest_path=manifest_path,
        full_sync=False,
    )

    assert summary["added"] == 2
    assert (out_dir / "same-title-1.md").exists()
    assert (out_dir / "same-title-3.md").exists()
    assert (out_dir / "article-4.md").exists()
    assert (out_dir / "two-2.md").exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert [entry["id"] for entry in manifest["articles"]] == ["1", "2", "3", "4"]


def test_full_sync_does_not_overwrite_unmanaged_markdown_file(tmp_path):
    out_dir = tmp_path / "articles"
    out_dir.mkdir()
    manifest_path = out_dir / "manifest.json"
    unmanaged = out_dir / "custom.md"
    unmanaged.write_text("user notes", encoding="utf-8")

    summary = scraper.save_articles(
        [make_article(1, "Custom")], out_dir=out_dir, manifest_path=manifest_path
    )

    assert summary["added"] == 1
    assert unmanaged.read_text(encoding="utf-8") == "user notes"
    assert (out_dir / "custom-1.md").exists()


def test_save_refuses_to_overwrite_unmanaged_collision(tmp_path):
    out_dir = tmp_path / "articles"
    out_dir.mkdir()
    existing = out_dir / "custom-1.md"
    existing.write_text("user notes", encoding="utf-8")

    try:
        scraper.save_articles(
            [make_article(1, "Custom")],
            out_dir=out_dir,
            manifest_path=out_dir / "manifest.json",
        )
    except RuntimeError as exc:
        assert "unmanaged" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")
    assert existing.read_text(encoding="utf-8") == "user notes"


def test_full_sync_skips_unsafe_manifest_paths(tmp_path):
    out_dir = tmp_path / "articles"
    out_dir.mkdir()
    manifest_path = out_dir / "manifest.json"
    outside = tmp_path / "outside.md"
    outside.write_text("keep me", encoding="utf-8")
    nested = out_dir / "nested"
    nested.mkdir()
    nested_file = nested / "keep.md"
    nested_file.write_text("keep me too", encoding="utf-8")
    stale = out_dir / "old.md"
    stale.write_text("stale", encoding="utf-8")
    manifest_path.write_text(
        json.dumps(
            {
                "articles": [
                    {"id": "1", "file": "../outside.md"},
                    {"id": "2", "file": "nested/keep.md"},
                    {"id": "3", "file": str(outside)},
                    {"id": "4", "file": "old.md"},
                ]
            }
        ),
        encoding="utf-8",
    )

    summary = scraper.save_articles(
        [make_article(9, "Nine")], out_dir=out_dir, manifest_path=manifest_path
    )

    assert summary["removed"] == 1
    assert outside.exists()
    assert nested_file.exists()
    assert not stale.exists()


def test_unchanged_article_is_rewritten_when_file_content_differs(tmp_path):
    out_dir = tmp_path / "articles"
    manifest_path = out_dir / "manifest.json"
    articles = [make_article(1, "One")]

    scraper.save_articles(articles, out_dir=out_dir, manifest_path=manifest_path)
    article_path = out_dir / "one-1.md"
    expected = article_path.read_text(encoding="utf-8")
    article_path.write_text("tampered", encoding="utf-8")

    summary = scraper.save_articles(articles, out_dir=out_dir, manifest_path=manifest_path)

    assert summary["updated"] == 1
    assert summary["skipped"] == 0
    assert article_path.read_text(encoding="utf-8") == expected


def test_limited_sync_title_change_is_non_destructive(tmp_path):
    out_dir = tmp_path / "articles"
    manifest_path = out_dir / "manifest.json"
    scraper.save_articles(
        [make_article(1, "Original Title")],
        out_dir=out_dir,
        manifest_path=manifest_path,
    )

    summary = scraper.save_articles(
        [make_article(1, "New Title", body="<p>Changed</p>")],
        out_dir=out_dir,
        manifest_path=manifest_path,
        full_sync=False,
    )

    assert summary["updated"] == 1
    assert (out_dir / "original-title-1.md").exists()
    assert (out_dir / "new-title-1.md").exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["article_count"] == 1
    assert manifest["articles"][0]["file"] == "new-title-1.md"
    assert manifest["articles"][0]["title"] == "New Title"
