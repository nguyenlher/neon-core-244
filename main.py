"""Run the daily OptiBot scrape and File Search upload job."""

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from optibot.config import ARTICLES_DIR, LOG_DIR, MANIFEST_PATH
from optibot.scraper import fetch_articles, save_articles
from optibot.uploader import create_client, sync_store

MAX_RUN_FILES = 30


def utc_now():
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_atomic(path, text):
    """Replace a file atomically so readers never see partial output."""
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(text, encoding="utf-8")
    temp_path.replace(path)


def summary_line(summary):
    """Format one compact log line with the daily job counts."""
    error = summary.get("error")
    line = (
        f"{summary['finished_at']} run_id={summary['run_id']} "
        f"status={summary['status']} "
        f"fetched={summary.get('articles_fetched', 0)} "
        f"added={summary.get('added', 0)} "
        f"updated={summary.get('updated', 0)} "
        f"skipped={summary.get('skipped', 0)} "
        f"removed={summary.get('removed', 0)} "
        f"files={summary.get('files', 0)} "
        f"chunks={summary.get('chunks', 0)} "
        f"duration_ms={summary.get('duration_ms', 0)}"
    )
    if error:
        line += " error=" + str(error).replace("\n", " ")
    return line


def prune_old_runs(runs_dir):
    """Keep only the most recent per-run JSON artifacts."""
    run_files = sorted(runs_dir.glob("*.json"))
    for old_file in run_files[:-MAX_RUN_FILES]:
        old_file.unlink()


def write_run_logs(summary, log_dir):
    """Write the latest, historical, and per-run job artifacts."""
    log_dir = Path(log_dir)
    runs_dir = log_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    line = summary_line(summary)
    write_atomic(log_dir / "latest.log", line + "\n")
    write_atomic(
        log_dir / "latest.json",
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    write_atomic(
        runs_dir / f"{summary['run_id']}.json",
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    with (log_dir / "history.log").open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    prune_old_runs(runs_dir)


def run_job(log_dir=None):
    """Scrape articles, upload the delta, and persist structured job logs."""
    log_dir = Path(log_dir or LOG_DIR)
    started = time.monotonic()
    started_at = utc_now()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    summary = {
        "run_id": run_id,
        "started_at": started_at,
        "status": "running",
    }
    try:
        articles = fetch_articles()
        scrape = save_articles(
            articles,
            ARTICLES_DIR,
            MANIFEST_PATH,
            full_sync=True,
        )
        upload = sync_store(
            create_client(),
            articles_dir=ARTICLES_DIR,
            manifest_path=MANIFEST_PATH,
        )
        summary.update(
            {
                "status": "success",
                "articles_fetched": len(articles),
                "added": upload["added"],
                "updated": upload["updated"],
                "skipped": upload["skipped"],
                "removed": upload["removed"],
                "files": upload["files"],
                "chunks": upload["chunks"],
                "store": upload["store"],
                "scrape_added": scrape["added"],
                "scrape_updated": scrape["updated"],
                "scrape_skipped": scrape["skipped"],
                "scrape_removed": scrape["removed"],
            }
        )
    except Exception as exc:
        summary.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
        raise
    finally:
        summary["finished_at"] = utc_now()
        summary["duration_ms"] = int((time.monotonic() - started) * 1000)
        write_run_logs(summary, log_dir)
        print(summary_line(summary), flush=True)
    return summary


def main():
    """Run once; return 0 on success and 1 on failure."""
    try:
        summary = run_job()
    except Exception:
        return 1
    return 0 if summary["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
