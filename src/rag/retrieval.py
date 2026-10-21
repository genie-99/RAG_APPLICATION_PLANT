"""F2006/F2014: 선택 항목 메타데이터 + 해당 항목의 외부 문서 검색."""

from src.models import Evidence


def retrieve_evidence(item_id: str, question: str, settings: dict) -> list[Evidence]:
    """항목 메타데이터를 ID로 반드시 포함하고, 외부 문서는 item_id로 필터링한다.

    top_k는 외부 청크 수의 상한이며 전체 근거는 최대 1+top_k개다.
    병합 후 동일 청크 ID와 동일 본문 중복을 제거하고 1부터 번호를 부여한다.
    선택 과제에서는 similarity와 MMR을 같은 계약으로 지원한다.
    """
    raise NotImplementedError("F2006: 범위 제한 검색과 근거 병합을 구현하세요.")
