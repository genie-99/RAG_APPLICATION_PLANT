"""F2009: 수집 준비 → 검색·생성 그래프 → 검증된 답변 반환."""
import logging
from time import perf_counter

from src.models import ChatResponse
from src.rag.graph import build_graph
from src.services.ingestion import ensure_documents_indexed
from src.services.runtime import Runtime, progress_update, validate_history, validate_question


def answer_question(item_id: str, question: str, history: list[dict[str, str]],
                    *, context=None, progress=None, template="answer_generation.txt") -> ChatResponse:
    context = context if context is not None else Runtime()
    question = validate_question(question)
    history = validate_history(history)
    item = context.item(item_id)
    started = perf_counter()
    progress_update(progress, "식물 정보와 색인 상태 확인")
    item_store = context.stores[0]
    if item_id not in item_store.get(ids=[item_id], include=[])["ids"]:
        raise LookupError("이 식물의 기본 정보가 색인되지 않았습니다. 먼저 RAG1 색인을 실행하세요.")
    notices = ensure_documents_indexed(item, question, context=context, progress=progress)
    result = build_graph(context=context, progress=progress, template=template).invoke({
        "item_id": item_id, "question": question, "history": history, "notices": notices,
    })
    if context.domain.get("requires_disclaimer") and context.domain.get("disclaimer"):
        result["notices"].append(context.domain["disclaimer"])
    elapsed = perf_counter() - started
    logging.getLogger(__name__).info("질문 처리 완료: %.3f초, 인용 근거 %d개",
                                     elapsed, len(result["cited_evidence"]))
    return ChatResponse(result["answer"], result["cited_evidence"],
                        list(dict.fromkeys(result["notices"])) + [f"처리 시간: {elapsed:.2f}초"])
