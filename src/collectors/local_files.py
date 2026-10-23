"""F2004: 제공 문서 묶음으로 수집 대체. F2016 선택 시 PDF 출처를 추가한다."""

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import get_args

from src.models import SourceDocument, SourceRef, SourceType


def load_document_bundle(path: Path, item_id: str) -> list[SourceDocument]:
    """JSON 문서 묶음을 검증하고 선택한 항목의 문서만 반환한다."""
    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError("문서를 찾을 item_id가 필요합니다.")

    with path.open("r", encoding="utf-8-sig") as file:
        records = json.load(file)
    if not isinstance(records, list):
        raise ValueError("문서 묶음의 최상위 구조는 배열이어야 합니다.")

    documents: list[SourceDocument] = []
    seen_ids: set[tuple[str, str, int | None]] = set()
    for index, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            raise ValueError(f"{index}번째 문서는 객체여야 합니다.")

        for field in ("document_id", "item_id", "content", "query", "collected_at"):
            value = record.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{index}번째 문서의 {field}가 필요합니다.")

        source_data = record.get("source")
        if not isinstance(source_data, dict):
            raise ValueError(f"{index}번째 문서의 source가 필요합니다.")
        for field in ("source_type", "title", "uri"):
            value = source_data.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{index}번째 문서의 source.{field}가 필요합니다.")
        if source_data["source_type"] not in get_args(SourceType):
            raise ValueError(f"{index}번째 문서의 출처 유형이 올바르지 않습니다.")

        page = source_data.get("page")
        if page is not None and (type(page) is not int or page < 1):
            raise ValueError(f"{index}번째 문서의 page는 1 이상의 정수여야 합니다.")
        identity = (record["item_id"], record["document_id"], page)
        if identity in seen_ids:
            raise ValueError(f"중복된 문서/페이지입니다: {identity}")
        seen_ids.add(identity)
        is_primary = record.get("is_primary", False)
        if not isinstance(is_primary, bool):
            raise ValueError(f"{index}번째 문서의 is_primary는 불리언이어야 합니다.")

        try:
            collected_at = datetime.fromisoformat(record["collected_at"].replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{index}번째 문서의 수집 시각이 올바르지 않습니다.") from exc
        if collected_at.tzinfo is None:
            raise ValueError(f"{index}번째 문서의 수집 시각에 시간대가 필요합니다.")

        if record["item_id"] == item_id:
            documents.append(
                SourceDocument(
                    document_id=record["document_id"],
                    item_id=record["item_id"],
                    content=record["content"],
                    source=SourceRef(
                        source_type=source_data["source_type"],
                        title=source_data["title"],
                        uri=source_data["uri"],
                        page=page,
                    ),
                    query=record["query"],
                    collected_at=record["collected_at"],
                    is_primary=is_primary,
                )
            )

    return documents


def _read_pdf_manifest(directory: Path) -> dict[str, dict]:
    manifest_path = directory / "pdf_download_manifest.json"
    if not manifest_path.is_file():
        return {}
    records = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if not isinstance(records, list):
        raise ValueError("PDF 다운로드 기록은 JSON 배열이어야 합니다.")
    by_filename: dict[str, dict] = {}
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("filename"), str):
            raise ValueError("PDF 다운로드 기록에 filename이 필요합니다.")
        filename = record["filename"]
        if filename in by_filename:
            raise ValueError(f"PDF 다운로드 기록에 중복 파일명이 있습니다: {filename}")
        by_filename[filename] = record
    return by_filename


def load_pdf(path: Path, item_id: str, *, metadata: dict | None = None,
             cache_dir: Path | None = None) -> list[SourceDocument]:
    """PDF 본문을 페이지별로 읽고 식물 ID, 원문 주소, 원본 쪽 번호를 보존한다.

    다운로드 기록이 있으면 원문 URL과 수집 시각을 사용한다. 기록이 없는
    로컬 PDF는 파일 URI와 파일 수정 시각을 사용한다. 빈 페이지는 건너뛰되
    이후 페이지의 쪽 번호는 바꾸지 않는다.
    """
    from src.collectors.pdf_text import extract_pdf_pages

    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError("PDF를 연결할 item_id가 필요합니다.")
    path = path.resolve(strict=True)
    if metadata is None:
        metadata = _read_pdf_manifest(path.parent).get(path.name, {})
    if metadata:
        if metadata.get("status") != "saved":
            raise ValueError(f"다운로드가 완료되지 않은 PDF입니다: {path.name}")
        if metadata.get("item_id") != item_id:
            raise ValueError(f"PDF의 식물 ID와 다운로드 기록이 다릅니다: {path.name}")
        if metadata.get("filename") != path.name:
            raise ValueError("PDF 파일명과 다운로드 기록이 다릅니다.")
        expected_hash = metadata.get("sha256")
        if expected_hash and hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
            raise ValueError(f"다운로드 기록의 해시와 PDF가 다릅니다: {path.name}")
    document_id = metadata.get("document_id", path.stem)
    if not isinstance(document_id, str) or not document_id.strip():
        raise ValueError("PDF의 document_id가 필요합니다.")
    source_uri = metadata.get("source_uri", path.as_uri())
    collected_at = metadata.get("downloaded_at", datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat())
    if not isinstance(source_uri, str) or not source_uri.strip():
        raise ValueError("PDF의 출처 주소가 필요합니다.")
    collected_time = datetime.fromisoformat(collected_at.replace("Z", "+00:00"))
    if collected_time.tzinfo is None:
        raise ValueError("PDF 수집 시각에 시간대가 필요합니다.")

    documents = []
    for page in extract_pdf_pages(path, cache_dir):
        if not page["text"].strip():
            continue
        documents.append(SourceDocument(
            document_id=document_id,
            item_id=item_id,
            content=page["text"],
            source=SourceRef(source_type="pdf", title=metadata.get("original_filename") or path.name,
                             uri=source_uri, page=page["page"]),
            query="",  # 파일 다운로드에는 LLM 검색어를 만들어 넣지 않는다.
            collected_at=collected_at,
            is_primary=bool(metadata),
        ))
    return documents


def load_pdf_directory(directory: Path, *, cache_dir: Path | None = None) -> list[SourceDocument]:
    """실제 저장된 PDF만 읽는다. plants.json의 본문과 문서 개수에 의존하지 않는다."""
    paths = sorted(path for path in directory.iterdir() if path.is_file() and path.suffix.lower() == ".pdf")
    if not paths:
        raise FileNotFoundError(f"읽을 PDF가 없습니다: {directory}")
    records = _read_pdf_manifest(directory)
    documents = []
    logger = logging.getLogger(__name__)
    for index, path in enumerate(paths, start=1):
        metadata = records.get(path.name, {})
        if metadata:
            item_id = metadata.get("item_id")
        else:
            match = re.fullmatch(r"(plant-\d+)_(.+)", path.stem)
            if match is None:
                raise ValueError(f"PDF의 식물 ID를 알 수 없습니다: {path.name}. 다운로드 기록 또는 plant-0001_문서명.pdf 형식이 필요합니다.")
            item_id = match.group(1)
        logger.info("PDF 읽기 [%d/%d]: %s", index, len(paths), path.name)
        documents.extend(load_pdf(path, item_id, metadata=metadata, cache_dir=cache_dir))
    return documents
