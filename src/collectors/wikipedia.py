"""F2004: 한국어 위키백과 수집기 골격. HTTP 정책은 http.py에서 적용한다."""

from src.models import DocumentCandidate, SourceDocument


class WikipediaCollector:
    def search(self, query: str, item_id: str) -> list[DocumentCandidate]:
        raise NotImplementedError("F2004: 위키백과 후보 검색을 구현하세요.")

    def fetch(self, candidate: DocumentCandidate, item_id: str, query: str) -> SourceDocument:
        raise NotImplementedError("F2004: 선택된 문서의 본문·출처 수집을 구현하세요.")
