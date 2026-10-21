"""두 노드의 구현 위치. 외부 I/O 의존성은 구현 시 서비스에서 주입한다."""

from src.rag.state import RAGState


def retrieve(state: RAGState) -> dict:
    """retrieval.py로 근거를 확보하고 evidence 필드만 갱신한다."""
    raise NotImplementedError("F2006: 선택 항목의 메타데이터와 외부 근거 검색을 연결하세요.")


def generate(state: RAGState) -> dict:
    """답변 생성 → 인용 번호 검증 → answer/cited_evidence/notices를 갱신한다."""
    raise NotImplementedError("F2007/F2008: 근거 기반 생성과 인용 검증을 연결하세요.")
