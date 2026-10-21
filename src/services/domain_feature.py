"""F2010: 도메인 확정 후 정할 특화 기능. 설정의 지시문과 공통 RAG를 사용한다."""

from src.models import ChatResponse


def run_domain_feature(item_id: str, request: str) -> ChatResponse:
    """예: 관람 가이드/읽기 순서/용어 풀이. 근거 없는 내용을 만들지 않고 인용을 함께 반환한다."""
    raise NotImplementedError("F2010: 도메인에 맞는 특화 기능 1개 이상을 정하고 구현하세요.")
