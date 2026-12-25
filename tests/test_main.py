import json

import main


def test_main_runs_scrape_and_upload_and_writes_logs(tmp_path, monkeypatch):
    articles = [{"id": "1"}, {"id": "2"}]
    monkeypatch.setattr(main, "LOG_DIR", tmp_path)
    monkeypatch.setattr(main, "fetch_articles", lambda: articles)
    monkeypatch.setattr(
        main,
        "save_articles",
        lambda *args, **kwargs: {
            "added": 1,
            "updated": 0,
            "skipped": 1,
            "removed": 0,
        },
    )
    monkeypatch.setattr(main, "create_client", lambda: object())
    monkeypatch.setattr(
        main,
        "sync_store",
        lambda *args, **kwargs: {
            "store": "fileSearchStores/test",
            "files": 2,
            "chunks": 5,
            "added": 1,
            "updated": 0,
            "skipped": 1,
            "removed": 0,
        },
    )

    assert main.main() == 0

    latest = json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))
    assert latest["status"] == "success"
    assert latest["articles_fetched"] == 2
    assert latest["added"] == 1
    assert latest["updated"] == 0
    assert latest["skipped"] == 1
    assert latest["files"] == 2
    assert latest["chunks"] == 5
    assert latest["store"] == "fileSearchStores/test"
    assert latest["scrape_added"] == 1
    assert latest["scrape_skipped"] == 1
    assert latest["duration_ms"] >= 0

    latest_log = (tmp_path / "latest.log").read_text(encoding="utf-8")
    assert "status=success" in latest_log
    assert "added=1 updated=0 skipped=1" in latest_log

    history = (tmp_path / "history.log").read_text(encoding="utf-8")
    assert history == latest_log
    assert len(list((tmp_path / "runs").glob("*.json"))) == 1


def test_main_logs_failure_and_returns_nonzero(tmp_path, monkeypatch):
    def fail():
        raise RuntimeError("network down")

    monkeypatch.setattr(main, "LOG_DIR", tmp_path)
    monkeypatch.setattr(main, "fetch_articles", fail)

    assert main.main() == 1

    latest = json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))
    assert latest["status"] == "failed"
    assert latest["error"] == "RuntimeError: network down"
    latest_log = (tmp_path / "latest.log").read_text(encoding="utf-8")
    assert "status=failed" in latest_log
    assert "error=RuntimeError: network down" in latest_log


def test_prune_old_runs_keeps_latest_30(tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    for index in range(35):
        (runs_dir / f"2026-01-{index:02d}.json").write_text("{}", encoding="utf-8")

    main.prune_old_runs(runs_dir)

    remaining = sorted(path.name for path in runs_dir.glob("*.json"))
    assert len(remaining) == 30
    assert remaining[0] == "2026-01-05.json"
    assert remaining[-1] == "2026-01-34.json"
