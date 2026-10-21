"""F2011: 자연어 조건으로 후보 검색 후 실제 조건을 충족하는 항목만 반환한다."""

from src.models import DomainItem


def discover_items(conditions: str) -> list[DomainItem]:
    """메타데이터 검색 → 조건 선별 프롬프트 → ID·속성 검증. 선택 시 같은 item_id로 채팅한다."""
    raise NotImplementedError("F2011: 후보 검색과 조건 검증을 구현하세요.")
