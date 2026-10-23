"""F2006/F2014: 선택 항목 메타데이터 + 해당 항목의 외부 문서 검색.

색인할 때 사용한 두 저장소에서 본문과 출처를 읽어 Evidence로 복원한다.
이 모듈을 import하는 것만으로 DB 연결이나 임베딩 호출을 실행하지 않는다.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, get_args
import unicodedata

from src.models import Chunk, Evidence, SourceRef, SourceType
from src.vectorstore.store import create_stores

if TYPE_CHECKING:
    from langchain_chroma import Chroma

# 비어있는 문자열인지 검사
def _require_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name}는 비어 있지 않은 문자열이어야 합니다.")
    return value


def _search_options(settings: dict) -> tuple[str, dict]:
    if not isinstance(settings, dict):
        raise ValueError("settings는 딕셔너리여야 합니다.")
    retrieval = settings.get("retrieval", {})
    if not isinstance(retrieval, dict):
        raise ValueError("settings.retrieval은 딕셔너리여야 합니다.")

    search_type = retrieval.get("search_type", "similarity")
    if search_type not in ("similarity", "mmr"):
        raise ValueError("search_type은 similarity 또는 mmr이어야 합니다.")
    top_k = retrieval.get("top_k", 5)
    if type(top_k) is not int or top_k < 0:
        raise ValueError("top_k는 0 이상의 정수여야 합니다.")
    options = {"k": top_k}

    if search_type == "mmr":
        fetch_k = retrieval.get("fetch_k", 30)
        if type(fetch_k) is not int or fetch_k < 1 or fetch_k < top_k:
            raise ValueError("fetch_k는 1 이상이며 top_k 이상의 정수여야 합니다.")
        lambda_mult = retrieval.get("lambda_mult", 0.5)
        if (type(lambda_mult) not in (int, float)
                or not math.isfinite(lambda_mult) or not 0 <= lambda_mult <= 1):
            raise ValueError("lambda_mult는 0 이상 1 이하의 유한한 숫자여야 합니다.")
        options.update(fetch_k=fetch_k, lambda_mult=lambda_mult)
    return search_type, options


def _restore_chunk(text: str, metadata: dict, item_id: str, *, is_item: bool = False) -> Chunk:
    """indexing.py가 평탄화한 출처와 식별자를 공통 데이터 계약으로 되돌린다."""
    _require_text(text, "저장된 본문")
    if not isinstance(metadata, dict) or metadata.get("item_id") != item_id:
        raise ValueError("저장된 item_id가 선택 항목과 다릅니다. 색인을 확인하세요.")

    source_type = metadata.get("source_type")
    if source_type not in get_args(SourceType):
        raise ValueError("저장된 source_type이 올바르지 않습니다. 다시 색인하세요.")
    page = metadata.get("page")
    if page is not None and (type(page) is not int or page < 1):
        raise ValueError("저장된 page는 1 이상의 정수여야 합니다.")
    source = SourceRef(
        source_type=source_type,
        title=_require_text(metadata.get("source_title"), "출처 제목"),
        uri=_require_text(metadata.get("source_uri"), "출처 URI"),
        page=page,
    )

    # RAG1은 항목 하나가 청크 하나이며 Chroma의 레코드 ID가 item_id다.
    chunk_id = item_id if is_item else _require_text(metadata.get("chunk_id"), "chunk_id")
    document_id = item_id if is_item else _require_text(metadata.get("document_id"), "document_id")
    chunk_index = 0 if is_item else metadata.get("chunk_index")
    if type(chunk_index) is not int or chunk_index < 0:
        raise ValueError("저장된 chunk_index는 0 이상의 정수여야 합니다.")
    query = metadata.get("query", "")
    collected_at = metadata.get("collected_at", "")
    if not isinstance(query, str) or not isinstance(collected_at, str):
        raise ValueError("저장된 query와 collected_at은 문자열이어야 합니다.")
    return Chunk(
        chunk_id=chunk_id, document_id=document_id, item_id=item_id,
        text=text, source=source, chunk_index=chunk_index,
        query=query, collected_at=collected_at,
    )


def _normalized_text(text: str) -> str:
    # 비교할 때만 유니코드와 공백을 정규화하고, 반환하는 원문은 보존한다.
    return " ".join(unicodedata.normalize("NFC", text).split())


def retrieve_evidence(
    item_id: str,
    question: str,
    settings: dict,
    *,
    stores: tuple[Chroma, Chroma] | None = None,
) -> list[Evidence]:
    """항목 고정 근거와 범위를 제한한 외부 근거에 1부터 번호를 붙인다.

    top_k는 외부 청크 수의 상한이며 전체 근거는 최대 1+top_k개다.
    top_k=0이면 메타데이터만 반환한다. 중복 제거 후 근거 수는 더 적을 수 있다.
    항목 메타데이터가 없으면 LookupError로 색인이 필요함을 알린다.

    stores에는 색인에 사용한 create_stores(settings)의 반환값을 전달한다.
    API, BGE-M3, E5 저장소 모두 같은 방식으로 재사용할 수 있다.
    생략하면 store.py의 기본 API 저장소를 준비한다. 로컬 모델로 색인했다면
    해당 모델의 저장소를 전달해야 같은 임베딩 모델과 컬렉션에서 검색한다.
    """
    _require_text(item_id, "item_id")
    _require_text(question, "question")
    search_type, options = _search_options(settings)
    item_store, document_store = stores if stores is not None else create_stores(settings)

    # 1. 질문 유사도와 관계없이 선택 항목을 정확한 ID로 가져온다.
    saved = item_store.get(ids=[item_id], include=["documents", "metadatas"])
    if not saved["ids"]:
        raise LookupError(f"선택 항목 '{item_id}'의 메타데이터가 없습니다. 먼저 RAG1을 색인하세요.")
    if (saved["ids"] != [item_id] or len(saved["documents"]) != 1
            or len(saved["metadatas"]) != 1):
        raise ValueError("항목 메타데이터 조회 결과가 올바르지 않습니다. 색인을 확인하세요.")
    item_chunk = _restore_chunk(saved["documents"][0], saved["metadatas"][0], item_id, is_item=True)
    evidence = [Evidence(number=1, chunk=item_chunk)]
    if options["k"] == 0:
        return evidence

    # 2. 두 검색 방식 모두 DB에서부터 다른 항목의 문서를 제외한다.
    options["filter"] = {"item_id": item_id}
    if search_type == "mmr":
        documents = document_store.max_marginal_relevance_search(question, **options)
    else:
        documents = document_store.similarity_search(question, **options)

    # 3. 메타데이터를 우선 보존하고 검색 순서대로 고유한 외부 근거를 병합한다.
    seen_ids = {item_chunk.chunk_id}
    seen_texts = {_normalized_text(item_chunk.text)}
    for document in documents:
        # 주입된 저장소에서도 다른 항목의 근거가 섞이지 않도록 다시 확인한다.
        if document.metadata.get("item_id") != item_id:
            continue
        chunk = _restore_chunk(document.page_content, document.metadata, item_id)
        normalized = _normalized_text(chunk.text)
        if chunk.chunk_id in seen_ids or normalized in seen_texts:
            continue
        seen_ids.add(chunk.chunk_id)
        seen_texts.add(normalized)
        evidence.append(Evidence(number=len(evidence) + 1, chunk=chunk))
        if len(evidence) == 1 + options["k"]:
            break
    return evidence
