"""F2008: [근거 N]의 번호를 검증하고 실제 인용한 근거만 UI에 전달한다."""

from src.models import Evidence


def select_cited_evidence(answer: str, evidence: list[Evidence]) -> list[Evidence]:
    """범위 밖 번호는 오류로 처리한다. 인용이 없으면 빈 목록과 별도 UI 안내가 필요하다."""
    raise NotImplementedError("F2008: 인용 번호 검증과 사용한 근거 선별을 구현하세요.")
