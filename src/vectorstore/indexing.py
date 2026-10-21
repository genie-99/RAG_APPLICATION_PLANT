"""F2002/F2005: 검색용 텍스트를 임베딩하고 본문·출처와 함께 Chroma에 저장한다.

store.py 또는 store_bge_m3.py가 준비한 LangChain Chroma 저장소를 전달받아 사용한다.
add_texts()가 연결된 모델로 임베딩한 뒤 upsert(없으면 추가, 있으면 갱신)한다.
모델 선택은 store.py, 문서 분할은 chunking.py의 책임이다.
이 모듈을 import하거나 단독 실행하는 것만으로 색인/API 호출을 시작하지 않는다.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, get_args

from src.data.text_builder import build_item_text
from src.models import Chunk, DomainItem, SourceRef, SourceType

if TYPE_CHECKING:
    from langchain_chroma import Chroma


# 한 번에 저장할 레코드 수다. 청크의 글자 수(chunk_size)와는 다르다.
_BATCH_SIZE = 64
_Metadata = dict[str, str | int | float | bool | None]
_RESERVED_FIELDS = {
    "item_id", "document_id", "chunk_id", "chunk_index", "title",
    "source_type", "source_title", "source_uri", "page", "query", "collected_at",
}


def _require_text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name}는 비어 있지 않은 문자열이어야 합니다.")


def _validate_ids(ids: list[str]) -> None:
    for record_id in ids:
        _require_text(record_id, "ID")
    if len(ids) != len(set(ids)):
        raise ValueError("한 번의 색인 입력에 중복된 ID가 있습니다.")


def _source_metadata(source: SourceRef) -> _Metadata:
    """중첩된 SourceRef를 검색 결과에서 읽을 수 있는 평평한 필드로 바꾼다."""
    if source.source_type not in get_args(SourceType):
        raise ValueError("지원하지 않는 source_type입니다.")
    _require_text(source.title, "출처 제목")
    _require_text(source.uri, "출처 URI")
    metadata: _Metadata = {
        "source_type": source.source_type,
        "source_title": source.title,
        "source_uri": source.uri,
    }
    if source.page is not None:
        if type(source.page) is not int or source.page < 1:
            raise ValueError("출처의 page는 1 이상의 정수여야 합니다.")
        metadata["page"] = source.page
    return metadata


def _item_metadata(item: DomainItem) -> _Metadata:
    metadata = _source_metadata(item.source)
    metadata.update(item_id=item.item_id, title=item.title)
    if not isinstance(item.attributes, dict):
        raise ValueError("attributes는 딕셔너리여야 합니다.")
    for name, value in item.attributes.items():
        _require_text(name, "속성 이름")
        if name in _RESERVED_FIELDS or name.startswith("chroma:"):
            raise ValueError(f"속성 이름이 저장소의 예약 필드와 겹칩니다: {name}")
        # 필터에는 단일 문자열/숫자/참거짓 값만 저장한다. 목록과 딕셔너리는
        # build_item_text()가 만든 본문에 포함되어 의미 검색에 사용된다.
        # 모르는 값(None)은 '독성 없음(False)' 등으로 바꾸지 않는다.
        if value is None or isinstance(value, (list, dict)):
            continue
        if not isinstance(value, (str, int, float, bool)):
            raise ValueError(f"지원하지 않는 속성 값의 형식입니다: {name}")
        if isinstance(value, str) and not value.strip():
            continue
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"속성에 NaN이나 무한대는 저장할 수 없습니다: {name}")
        metadata[name] = value
    return metadata


def _upsert_texts(
    store: Chroma,
    ids: list[str],
    texts: list[str],
    metadatas: list[_Metadata],
) -> int:
    """저장 후 ID뿐 아니라 본문과 메타데이터까지 조회해 갱신을 확인한다."""
    positions = {record_id: index for index, record_id in enumerate(ids)}
    updates = [dict(metadata) for metadata in metadatas]

    # 쓰기 전에 모든 ID의 소유 항목/문서를 검사한다. 잘못 만든 청크 ID로
    # 다른 식물의 데이터를 덮어쓰는 일을 막는다.
    for start in range(0, len(ids), _BATCH_SIZE):
        previous = store.get(ids=ids[start:start + _BATCH_SIZE], include=["metadatas"])
        for record_id, old in zip(previous["ids"], previous["metadatas"], strict=True):
            index = positions[record_id]
            current = metadatas[index]
            old = old or {}
            if any(old.get(key) != current.get(key) for key in ("item_id", "document_id")):
                raise ValueError(f"기존 ID가 다른 항목/문서에 속하거나 식별 정보가 없습니다: {record_id}")
            # Chroma upsert는 메타데이터를 병합한다. 사라진 속성에는 None을
            # 보내 기존 키를 제거한다(chromadb 1.5.9 지원). 생략만 하면 이전
            # 광량/독성/page 값이 남아 잘못된 검색 필터나 출처가 될 수 있다.
            updates[index] = {key: None for key in old if key not in current} | current

    stored_count = 0
    for start in range(0, len(ids), _BATCH_SIZE):
        end = start + _BATCH_SIZE
        batch_ids = ids[start:end]
        # 이 지점에서 저장소에 연결한 임베딩 모델이 실행된다(API 또는 로컬 GPU).
        # LangChain Chroma.add_texts는 내부에서 upsert하므로 같은 ID는 갱신된다.
        store.add_texts(texts=texts[start:end], metadatas=updates[start:end], ids=batch_ids)

        saved = store.get(ids=batch_ids, include=["documents", "metadatas"])
        if set(saved["ids"]) != set(batch_ids):
            raise RuntimeError("요청한 ID 중 Chroma에 저장되지 않은 데이터가 있습니다.")
        for record_id, text, metadata in zip(
            saved["ids"], saved["documents"], saved["metadatas"], strict=True
        ):
            index = positions[record_id]
            if text != texts[index] or metadata != metadatas[index]:
                raise RuntimeError(f"Chroma에 저장된 본문 또는 메타데이터가 입력과 다릅니다: {record_id}")
        stored_count += len(saved["ids"])
    return stored_count


def index_items(items: list[DomainItem], store: Chroma, domain_config: dict) -> int:
    """RAG1: 항목당 1텍스트를 item_id로 저장하고 실제 확인한 건수를 반환한다.

    store에는 create_stores()의 첫 번째 반환값을 전달한다.
    예: items.json 100개 → DomainItem 100개 → 본문/임베딩/메타데이터 100건.
    반환값은 이번 입력 ID의 저장 확인 건수이며, 신규 추가 건수나 DB 전체 건수가 아니다.
    입력에서 빠진 다른 항목은 삭제하지 않는다. 빈 입력은 0을 반환한다.
    """
    if not items:
        return 0
    ids = [item.item_id for item in items]
    _validate_ids(ids)
    texts: list[str] = []
    metadatas: list[_Metadata] = []
    # 모든 입력을 먼저 검증한다. 뒤쪽 항목의 형식 오류로 앞쪽만 저장되는 일을 막는다.
    for item in items:
        _require_text(item.title, "항목 제목")
        if not isinstance(item.summary, str):
            raise ValueError("항목 summary는 문자열이어야 합니다.")
        metadatas.append(_item_metadata(item))
        text = build_item_text(item, domain_config)
        _require_text(text, "항목 검색 텍스트")
        texts.append(text)
    return _upsert_texts(store, ids, texts, metadatas)


def _document_filter(item_id: str, document_id: str) -> dict:
    # document_id만으로 삭제하면 같은 문서를 쓰는 다른 식물의 청크도 지워진다.
    return {"$and": [{"item_id": item_id}, {"document_id": document_id}]}


def index_document_chunks(chunks: list[Chunk], store: Chroma) -> int:
    """RAG2: 문서 청크를 저장하고 같은 항목/문서의 오래된 청크만 정리한다.

    store에는 create_stores()의 두 번째 반환값을 전달한다.
    같은 (item_id, document_id)의 최신 청크 전체를 한 번에 전달해야 한다.
    PDF도 모든 페이지의 청크를 모아 호출한다. 일부만 넘기면 나머지는 삭제 대상이다.
    여러 문서를 한 번에 전달할 수 있고, 입력에 없는 문서는 건드리지 않는다.

    빈 목록은 삭제 범위를 알 수 없어 0을 반환하며 기존 데이터는 보존한다.
    반환값은 이번에 처리한 문서들의 최종 청크 수다.
    여러 배치의 쓰기는 하나의 트랜잭션이 아니다. 실패하면 일부 갱신이 남을 수
    있으므로 같은 전체 입력으로 재시도한다. 같은 문서를 동시에 색인하지 않는다.
    """
    if not chunks:
        return 0
    ids = [chunk.chunk_id for chunk in chunks]
    _validate_ids(ids)
    texts: list[str] = []
    metadatas: list[_Metadata] = []
    groups: dict[tuple[str, str], set[str]] = {}

    for chunk in chunks:
        _require_text(chunk.item_id, "item_id")
        _require_text(chunk.document_id, "document_id")
        _require_text(chunk.text, "청크 본문")
        if type(chunk.chunk_index) is not int or chunk.chunk_index < 0:
            raise ValueError("chunk_index는 0 이상의 정수여야 합니다.")
        if not isinstance(chunk.query, str) or not isinstance(chunk.collected_at, str):
            raise ValueError("query와 collected_at은 문자열이어야 합니다.")
        metadata = _source_metadata(chunk.source)
        metadata.update(
            chunk_id=chunk.chunk_id, item_id=chunk.item_id, document_id=chunk.document_id,
            chunk_index=chunk.chunk_index, title=chunk.source.title,
            query=chunk.query, collected_at=chunk.collected_at,
        )
        texts.append(chunk.text)  # 원문의 공백과 줄바꿈, PDF 페이지 번호를 보존한다.
        metadatas.append(metadata)
        groups.setdefault((chunk.item_id, chunk.document_id), set()).add(chunk.chunk_id)

    stale_ids: set[str] = set()
    for (item_id, document_id), current_ids in groups.items():
        previous = store.get(where=_document_filter(item_id, document_id), include=[])
        stale_ids.update(set(previous["ids"]) - current_ids)

    # 새 청크 전체의 임베딩/저장/조회 검증이 성공한 뒤에만 오래된 청크를 삭제한다.
    # 임베딩 실패 시 이전 문서를 먼저 지워 버리지 않도록 순서를 지킨다.
    _upsert_texts(store, ids, texts, metadatas)
    stale = sorted(stale_ids)
    for start in range(0, len(stale), _BATCH_SIZE):
        store.delete(ids=stale[start:start + _BATCH_SIZE])

    stored_count = 0
    for (item_id, document_id), current_ids in groups.items():
        saved = store.get(where=_document_filter(item_id, document_id), include=[])
        if set(saved["ids"]) != current_ids:
            raise RuntimeError(f"문서 청크 저장/정리 결과가 입력과 다릅니다: {item_id}/{document_id}")
        stored_count += len(saved["ids"])
    return stored_count
