"""F2009: 항목별 질문 처리. 수집·색인 준비 후 두 노드 그래프를 실행한다."""

from src.models import ChatResponse


def answer_question(item_id: str, question: str, history: list[dict[str, str]]) -> ChatResponse:
    """설정·색인 확인 → ingestion → graph → 검증된 답변/출처 반환. 외부 호출 시간을 기록한다."""
    raise NotImplementedError("F2009: 채팅 서비스와 RAG 파이프라인을 연결하세요.")
