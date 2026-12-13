"""One atomically replaced JSONL record per content key."""

import hashlib
import json
import os
import re
from collections.abc import Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any


def image_content_hashes(image_paths: Sequence[str | Path]) -> list[str]:
    return [hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in image_paths]


class ContentAddressedCache:
    def __init__(self, cache_dir: str | Path | None = None):
        self.cache_dir = Path(cache_dir or os.getenv("RSS_STAGE1_AUDIT_CACHE_DIR")
                              or ".rss_stage1_audit_cache")
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def make_key(
        stage: str, model: str, prompt_hash: str, schema_version: str, text_sha256: str,
        image_content_hashes: Sequence[str] = (),
    ) -> str:
        parts = [stage, model, prompt_hash, schema_version, text_sha256, list(image_content_hashes)]
        return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()

    def _path(self, key: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{64}", key):
            raise ValueError("Expected a SHA-256 cache key")
        return self.cache_dir / f"{key}.jsonl"

    def get(self, key: str) -> dict[str, Any] | None:
        try:
            record = json.loads(self._path(key).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        if record["key"] != key:
            raise ValueError("Cache key mismatch")
        return record["value"]

    def put(self, key: str, value: dict[str, Any]) -> None:
        destination = self._path(key)
        record = json.dumps({"key": key, "value": value}, ensure_ascii=False, allow_nan=False)
        tmp = NamedTemporaryFile(dir=self.cache_dir, delete=False, mode="w", encoding="utf-8")
        try:
            with tmp:
                tmp.write(record + "\n")
            os.replace(tmp.name, destination)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
