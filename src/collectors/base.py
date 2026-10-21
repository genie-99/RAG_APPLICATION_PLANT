"""새 외부 출처가 구현할 공통 계약."""

from typing import Protocol

from src.models import DocumentCandidate, SourceDocument


class DocumentCollector(Protocol):
    def search(self, query: str, item_id: str) -> list[DocumentCandidate]:
        """후보 제목·요약·출처를 반환한다. 본문 다운로드는 선별 후 수행한다."""
        ...

    def fetch(self, candidate: DocumentCandidate, item_id: str, query: str) -> SourceDocument:
        """원문 출처·관련 항목·검색어·수집 시각을 보존한다."""
        ...
