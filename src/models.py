"""레이어 간 공통 데이터 계약. Chroma에는 필드를 평탄화하여 저장한다."""

from dataclasses import dataclass
from typing import Literal


SourceType = Literal["item_metadata", "wikipedia", "pdf", "public_api", "local_bundle"]


@dataclass(frozen=True)
class SourceRef:
    source_type: SourceType
    title: str
    uri: str
    page: int | None = None  # PDF는 1부터 시작하는 원본 쪽 번호


@dataclass(frozen=True)
class DomainItem:
    item_id: str
    title: str
    summary: str
    attributes: dict[str, object]
    source: SourceRef


@dataclass(frozen=True)
class DocumentCandidate:
    candidate_id: str
    title: str
    summary: str
    source: SourceRef
    is_primary: bool = False  # 선택 항목 자체를 다룬 문서


@dataclass(frozen=True)
class SourceDocument:
    document_id: str
    item_id: str
    content: str
    source: SourceRef
    query: str
    collected_at: str  # 시간대가 포함된 ISO 8601
    is_primary: bool = False


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    document_id: str
    item_id: str
    text: str
    source: SourceRef
    chunk_index: int
    query: str = ""
    collected_at: str = ""


@dataclass(frozen=True)
class Evidence:
    number: int
    chunk: Chunk


@dataclass(frozen=True)
class ChatResponse:
    answer: str
    cited_evidence: list[Evidence]
    notices: list[str]
