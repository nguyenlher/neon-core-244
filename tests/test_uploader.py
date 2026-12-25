import json
import threading
from types import SimpleNamespace

from optibot.converter import sha256_text
from optibot.uploader import (
    STORE_DISPLAY_NAME,
    count_chunks,
    get_or_create_store,
    sync_store,
)


class FakeOperation:
    def __init__(self, done=True, error=None):
        self.done = done
        self.error = error


class FakeDocuments:
    def __init__(self, state):
        self.state = state

    def list(self, parent):
        return [
            SimpleNamespace(name=doc["name"], display_name=doc["display_name"])
            for doc in self.state["documents"]
        ]

    def delete(self, *, name, config=None):
        self.state["deleted"].append(name)
        self.state["documents"] = [
            doc for doc in self.state["documents"] if doc["name"] != name
        ]


class FakeFileSearchStores:
    def __init__(self, state):
        self.state = state
        self.documents = FakeDocuments(state)
        self.lock = threading.Lock()

    def list(self):
        return [
            SimpleNamespace(name=store["name"], display_name=store["display_name"])
            for store in self.state["stores"]
        ]

    def create(self, *, config):
        store = {
            "name": f"fileSearchStores/test-store-{len(self.state['stores']) + 1}",
            "display_name": config.display_name,
        }
        self.state["stores"].append(store)
        return SimpleNamespace(name=store["name"], display_name=store["display_name"])

    def upload_to_file_search_store(self, *, file_search_store_name, file, config):
        with self.lock:
            self.state["uploads"].append(
                {
                    "store": file_search_store_name,
                    "file": file,
                    "display_name": config.display_name,
                    "mime_type": config.mime_type,
                    "max_tokens": config.chunking_config.white_space_config.max_tokens_per_chunk,
                    "overlap": config.chunking_config.white_space_config.max_overlap_tokens,
                }
            )
            doc_name = f"{file_search_store_name}/documents/doc-{len(self.state['uploads'])}"
            self.state["documents"].append(
                {"name": doc_name, "display_name": config.display_name}
            )
        return FakeOperation()


class FakeOperations:
    def get(self, operation):
        return operation


class FakeClient:
    def __init__(self):
        self.state = {"stores": [], "documents": [], "uploads": [], "deleted": []}
        self.file_search_stores = FakeFileSearchStores(self.state)
        self.operations = FakeOperations()


def write_article(articles_dir, filename, markdown):
    articles_dir.mkdir(parents=True, exist_ok=True)
    (articles_dir / filename).write_text(markdown, encoding="utf-8")
    return sha256_text(markdown)


def write_manifest(manifest_path, entries):
    manifest_path.write_text(
        json.dumps({"schema_version": 1, "articles": entries}), encoding="utf-8"
    )


def test_count_chunks_approximates_whitespace_chunks():
    assert count_chunks("") == 0
    assert count_chunks("one two three") == 1
    assert count_chunks(" ".join(["word"] * 1000)) == 3


def test_get_or_create_store_reuses_matching_or_creates():
    fake = FakeClient()
    store = get_or_create_store(fake)
    assert store.display_name == STORE_DISPLAY_NAME
    assert len(fake.state["stores"]) == 1

    second = get_or_create_store(fake)
    assert second.name == store.name
    assert len(fake.state["stores"]) == 1


def test_sync_store_uploads_once_then_skips_unchanged(tmp_path):
    fake = FakeClient()
    fake.state["stores"].append(
        {"name": "fileSearchStores/test-store", "display_name": STORE_DISPLAY_NAME}
    )
    articles_dir = tmp_path / "articles"
    manifest_path = articles_dir / "manifest.json"
    sha1 = write_article(articles_dir, "one-1.md", "# One\n\nBody\n")
    sha2 = write_article(articles_dir, "two-2.md", "# Two\n\nBody\n")
    write_manifest(
        manifest_path,
        [
            {"id": "1", "file": "one-1.md", "sha256": sha1},
            {"id": "2", "file": "two-2.md", "sha256": sha2},
        ],
    )

    first = sync_store(fake, articles_dir=articles_dir, manifest_path=manifest_path)
    assert first["added"] == 2
    assert first["updated"] == 0
    assert first["skipped"] == 0
    assert first["removed"] == 0
    assert first["files"] == 2
    assert first["chunks"] == 2
    assert len(fake.state["uploads"]) == 2
    upload = fake.state["uploads"][0]
    assert upload["mime_type"] == "text/markdown"
    assert upload["max_tokens"] == 512
    assert upload["overlap"] == 50
    assert {item["display_name"] for item in fake.state["uploads"]} == {
        f"optibot:1:{sha1}",
        f"optibot:2:{sha2}",
    }

    second = sync_store(fake, articles_dir=articles_dir, manifest_path=manifest_path)
    assert second["added"] == 0
    assert second["updated"] == 0
    assert second["skipped"] == 2
    assert second["removed"] == 0
    assert len(fake.state["uploads"]) == 2


def test_sync_store_updates_changed_removes_stale_and_keeps_unrelated(tmp_path):
    fake = FakeClient()
    fake.state["stores"].append(
        {"name": "fileSearchStores/test-store", "display_name": STORE_DISPLAY_NAME}
    )
    fake.state["documents"].append(
        {"name": "fileSearchStores/test-store/documents/unrelated", "display_name": "keep-me"}
    )
    articles_dir = tmp_path / "articles"
    manifest_path = articles_dir / "manifest.json"
    sha1 = write_article(articles_dir, "one-1.md", "# One\n\nOld\n")
    sha2 = write_article(articles_dir, "two-2.md", "# Two\n\nOld\n")
    write_manifest(
        manifest_path,
        [
            {"id": "1", "file": "one-1.md", "sha256": sha1},
            {"id": "2", "file": "two-2.md", "sha256": sha2},
        ],
    )
    sync_store(fake, articles_dir=articles_dir, manifest_path=manifest_path)

    sha1_new = write_article(articles_dir, "one-1.md", "# One\n\nNew\n")
    sha3 = write_article(articles_dir, "three-3.md", "# Three\n\nNew\n")
    write_manifest(
        manifest_path,
        [
            {"id": "1", "file": "one-1.md", "sha256": sha1_new},
            {"id": "3", "file": "three-3.md", "sha256": sha3},
        ],
    )
    summary = sync_store(fake, articles_dir=articles_dir, manifest_path=manifest_path)

    assert summary["added"] == 1
    assert summary["updated"] == 1
    assert summary["skipped"] == 0
    assert summary["removed"] == 2
    assert summary["files"] == 2
    display_names = {doc["display_name"] for doc in fake.state["documents"]}
    assert display_names == {
        "keep-me",
        f"optibot:1:{sha1_new}",
        f"optibot:3:{sha3}",
    }
    assert "fileSearchStores/test-store/documents/unrelated" not in fake.state["deleted"]
    assert len(fake.state["deleted"]) == 2
