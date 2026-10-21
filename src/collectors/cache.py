"""NF2002: 수집 결과와 색인 완료 상태를 영속 저장하는 캐시 골격.

원문 캐시 키: 출처 종류 + 정규화한 검색어 또는 원문 식별자.
항목별 색인 상태 키: item_id + 출처 종류 + 정규화한 검색어.
다른 항목에서 원문을 재사용할 때 item_id 연관관계를 새로 부여한다.
수집 완료와 색인 완료를 구분하고, 색인 실패를 성공으로 기록하지 않는다.
청킹·임베딩·컬렉션 변경 시 저장된 원문을 재사용하고 색인만 갱신한다.
"""

from src.models import SourceDocument


def get_cached_documents(item_id: str, source_type: str, query: str) -> list[SourceDocument] | None:
    """None은 캐시 없음. 문서 목록과 색인 상태는 별도로 관리한다."""
    raise NotImplementedError("NF2002: 수집 캐시 조회를 구현하세요.")


def save_documents(item_id: str, source_type: str, query: str, documents: list[SourceDocument]) -> None:
    raise NotImplementedError("NF2002: 원문과 수집 완료 상태 저장을 구현하세요.")


def mark_indexed(item_id: str, source_type: str, query: str, index_fingerprint: str) -> None:
    """청킹 설정·임베딩 모델·컬렉션 세대를 포함한 지문으로 색인 완료를 기록한다."""
    raise NotImplementedError("NF2002: 성공한 색인의 완료 상태 저장을 구현하세요.")
