"""Sync scraped Markdown articles into a Gemini File Search Store."""

import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

from .config import ARTICLES_DIR, MANIFEST_PATH, ROOT_DIR
from .scraper import load_previous_manifest, safe_markdown_path

STORE_DISPLAY_NAME = "optibot-optisigns-support"
DOC_PREFIX = "optibot:"
DOC_NAME_PATTERN = re.compile(r"^optibot:([^:]+):([0-9a-f]{64})$")
CHUNK_TOKENS = 512
CHUNK_OVERLAP_TOKENS = 50
UPLOAD_WORKERS = 8


def count_chunks(text):
    """Approximate the whitespace-based chunks File Search will create."""
    words = text.split()
    if not words:
        return 0
    step = CHUNK_TOKENS - CHUNK_OVERLAP_TOKENS
    return max(1, (len(words) - CHUNK_OVERLAP_TOKENS + step - 1) // step)


def get_or_create_store(client):
    """Find the OptiBot File Search Store or create it on first run."""
    for store in client.file_search_stores.list():
        if store.display_name == STORE_DISPLAY_NAME:
            return store
    return client.file_search_stores.create(
        config=types.CreateFileSearchStoreConfig(display_name=STORE_DISPLAY_NAME)
    )


def list_uploaded_documents(client, store_name):
    """Return indexed article documents grouped by article ID."""
    documents = {}
    for doc in client.file_search_stores.documents.list(parent=store_name):
        match = DOC_NAME_PATTERN.match(doc.display_name or "")
        if not match:
            continue
        article_id, sha256 = match.groups()
        documents.setdefault(article_id, []).append(
            {"name": doc.name, "sha256": sha256}
        )
    return documents


def delete_document(client, document_name):
    """Delete one indexed document and its chunks."""
    client.file_search_stores.documents.delete(
        name=document_name, config=types.DeleteDocumentConfig(force=True)
    )


def upload_markdown(client, store_name, path, display_name, timeout=300):
    """Upload one Markdown file and wait until File Search finishes indexing it."""
    operation = client.file_search_stores.upload_to_file_search_store(
        file_search_store_name=store_name,
        file=str(path),
        config=types.UploadToFileSearchStoreConfig(
            display_name=display_name,
            mime_type="text/markdown",
            chunking_config=types.ChunkingConfig(
                white_space_config=types.WhiteSpaceConfig(
                    max_tokens_per_chunk=CHUNK_TOKENS,
                    max_overlap_tokens=CHUNK_OVERLAP_TOKENS,
                )
            ),
        ),
    )
    deadline = time.monotonic() + timeout
    while not operation.done:
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Upload timed out for {display_name}")
        time.sleep(2)
        operation = client.operations.get(operation)
    if operation.error:
        raise RuntimeError(f"Upload failed for {display_name}: {operation.error}")


def sync_store(client, articles_dir=ARTICLES_DIR, manifest_path=MANIFEST_PATH):
    """Upload new or changed Markdown files, skip unchanged ones, remove stale docs."""
    articles_dir = Path(articles_dir)
    entries = load_previous_manifest(Path(manifest_path))
    store = get_or_create_store(client)
    store_name = store.name
    uploaded = list_uploaded_documents(client, store_name)
    added = updated = skipped = removed = total_chunks = 0
    pending = []

    for article_id in sorted(entries):
        entry = entries[article_id]
        path = safe_markdown_path(articles_dir, entry.get("file"))
        if path is None or not path.is_file():
            raise RuntimeError(f"Missing Markdown file for article {article_id}")
        sha256 = str(entry.get("sha256") or "")
        if not sha256:
            raise RuntimeError(f"Missing sha256 for article {article_id}")

        markdown = path.read_text(encoding="utf-8")
        total_chunks += count_chunks(markdown)
        old_docs = uploaded.get(article_id, [])
        matching = next(
            (doc for doc in old_docs if doc["sha256"] == sha256), None
        )
        if matching:
            skipped += 1
            for doc in old_docs:
                if doc["name"] != matching["name"]:
                    delete_document(client, doc["name"])
                    removed += 1
            continue
        pending.append(
            {
                "path": path,
                "display_name": f"{DOC_PREFIX}{article_id}:{sha256}",
                "old_docs": old_docs,
            }
        )

    if pending:
        with ThreadPoolExecutor(max_workers=UPLOAD_WORKERS) as pool:
            futures = {
                pool.submit(
                    upload_markdown,
                    client,
                    store_name,
                    item["path"],
                    item["display_name"],
                ): item
                for item in pending
            }
            for future in as_completed(futures):
                item = futures[future]
                future.result()
                if item["old_docs"]:
                    updated += 1
                else:
                    added += 1
                for doc in item["old_docs"]:
                    delete_document(client, doc["name"])
                    removed += 1

    for article_id, docs in uploaded.items():
        if article_id in entries:
            continue
        for doc in docs:
            delete_document(client, doc["name"])
            removed += 1

    return {
        "store": store_name,
        "files": len(entries),
        "chunks": total_chunks,
        "added": added,
        "updated": updated,
        "skipped": skipped,
        "removed": removed,
    }


def create_client():
    """Create a Gemini client from API_KEY in the environment or .env."""
    load_dotenv(ROOT_DIR / ".env")
    api_key = os.getenv("API_KEY")
    if not api_key:
        raise RuntimeError("API_KEY is not configured.")
    return genai.Client(api_key=api_key)


def main():
    summary = sync_store(create_client())
    print(
        f"store={summary['store']} files={summary['files']} "
        f"chunks={summary['chunks']} added={summary['added']} "
        f"updated={summary['updated']} skipped={summary['skipped']} "
        f"removed={summary['removed']}"
    )


if __name__ == "__main__":
    main()
