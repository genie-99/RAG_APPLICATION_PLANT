"""LangGraph 공유 상태. 노드는 변경한 필드만 반환할 수 있다."""

from typing_extensions import TypedDict

from src.models import Evidence


class RAGState(TypedDict, total=False):
    item_id: str
    question: str
    history: list[dict[str, str]]
    evidence: list[Evidence]
    answer: str
    cited_evidence: list[Evidence]
    notices: list[str]
    skill_instructions: str
