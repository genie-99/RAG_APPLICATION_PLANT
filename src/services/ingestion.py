"""F2003~F2005: 검색어 추출 → 캐시 → 후보 검색·선별 → 원문 수집 → 색인."""

from src.models import DocumentCandidate, DomainItem


def extract_keywords(item: DomainItem, question: str) -> list[str]:
    """프롬프트 1의 JSON 배열을 검증한다. 항목 자체의 검색어는 코드로 반드시 추가한다."""
    raise NotImplementedError("F2003: 검색어 추출과 결과 검증을 구현하세요.")


def select_candidates(item: DomainItem, question: str, candidates: list[DocumentCandidate]) -> list[DocumentCandidate]:
    """프롬프트 2의 ID를 검증한다. is_primary 문서는 선별·길이 제한보다 우선 포함한다."""
    raise NotImplementedError("F2004: 후보 선별과 항목 자체 문서 보장 규칙을 구현하세요.")


def ensure_documents_indexed(item: DomainItem, question: str) -> None:
    """중복 수집을 피하고 실패를 완료로 기록하지 않는다. UI에 단계별 상태를 전달한다."""
    raise NotImplementedError("F2003~F2005: 수집과 색인 흐름을 연결하세요.")
