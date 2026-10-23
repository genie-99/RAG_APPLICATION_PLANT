"""NF2002: 원문 재사용과 항목별 색인 완료를 분리한 영속 캐시."""
from __future__ import annotations
import hashlib
import json
import os
import tempfile
import unicodedata
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path

from src.config import load_settings, project_path
from src.models import SourceDocument, SourceRef


def normalize_query(query: str) -> str:
    return " ".join(unicodedata.normalize("NFC", query).casefold().split())


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def _path(kind, key, cache_dir=None):
    root = Path(cache_dir) if cache_dir is not None else project_path(load_settings()["paths"]["collection_cache"])
    return root / "collection_v1" / kind / (fingerprint(key) + ".json")


def write_json(path: Path, value) -> None:
    """동시에 쓰거나 중간에 실패해도 기존 JSON을 반쪽으로 덮어쓰지 않는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def get_cached_documents(item_id: str, source_type: str, query: str, *, cache_dir=None,
                         max_age_seconds=604800) -> list[SourceDocument] | None:
    data = _read(_path("raw", [source_type, normalize_query(query)], cache_dir))
    if not isinstance(data, dict):
        return None
    try:
        saved_at = datetime.fromisoformat(data["saved_at"])
        if saved_at.tzinfo is None or (datetime.now(timezone.utc) - saved_at).total_seconds() > max_age_seconds:
            return None
        documents = []
        for record in data["documents"]:
            value = dict(record)
            value["source"] = SourceRef(**value["source"])
            document = SourceDocument(**value)
            if not document.content.strip():
                return None
            documents.append(replace(document, item_id=item_id, query=query))
        return documents
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def save_documents(item_id: str, source_type: str, query: str,
                   documents: list[SourceDocument], *, cache_dir=None) -> None:
    if any(doc.item_id != item_id or not doc.content.strip() for doc in documents):
        raise ValueError("캐시 문서는 같은 항목에 속하며 본문이 있어야 합니다.")
    write_json(_path("raw", [source_type, normalize_query(query)], cache_dir), {
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "documents": [asdict(doc) for doc in documents],
    })


def mark_indexed(item_id: str, source_type: str, query: str, index_fingerprint: str, *, cache_dir=None, chunk_ids=None) -> None:
    write_json(_path("indexed", [item_id, source_type, normalize_query(query)], cache_dir),
               {"fingerprint": index_fingerprint, "chunk_ids": chunk_ids or [],
                "indexed_at": datetime.now(timezone.utc).isoformat()})


def indexed_chunk_ids(item_id, source_type, query, *, cache_dir=None):
    value = _read(_path("indexed", [item_id, source_type, normalize_query(query)], cache_dir))
    return value.get("chunk_ids", []) if isinstance(value, dict) else []


def is_indexed(item_id: str, source_type: str, query: str, index_fingerprint: str, *, cache_dir=None) -> bool:
    value = _read(_path("indexed", [item_id, source_type, normalize_query(query)], cache_dir))
    return isinstance(value, dict) and value.get("fingerprint") == index_fingerprint
