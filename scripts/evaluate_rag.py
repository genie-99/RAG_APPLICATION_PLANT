"""F2015: 같은 질문·모델의 RAG 전후 답변/인용/처리 시간을 JSON으로 저장한다.

실제 실행은 모델 API를 호출한다. --dry-run은 평가 입력만 확인한다.
사실 정확성은 자동으로 점수화하지 않으며 저장된 답변과 원문을 사람이 대조한다.
"""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from time import perf_counter

from src.collectors.cache import write_json
from src.config import load_settings, project_path
from src.llm import invoke_text
from src.services.chat import answer_question
from src.services.errors import public_error
from src.services.runtime import Runtime, validate_question


def evaluate(questions, context, *, dry_run=False):
    if not isinstance(questions, list) or len(questions) < 5:
        raise ValueError("평가에는 항목 ID와 질문이 포함된 질문 5개 이상이 필요합니다.")
    for entry in questions:
        if not isinstance(entry, dict):
            raise ValueError("평가 질문은 객체여야 합니다.")
        context.item(entry.get("item_id"))
        validate_question(entry.get("question"))
    if dry_run:
        return {"question_count": len(questions), "executed": False}
    # 전후 비교 동안 자료 수집으로 색인 상태가 달라지지 않도록 한다.
    from copy import deepcopy
    settings = deepcopy(context.settings)
    settings["ingestion"] = {"source": "none"}
    evaluation_context = Runtime(settings=settings, domain=context.domain, items=context.items,
                                 stores=context.stores, model=context.model)
    rows = []
    for entry in questions:
        item = context.item(entry["item_id"])
        started = perf_counter()
        baseline = invoke_text(context.model,
                               f"식물: {item.title}\n질문: {entry['question']}\n"
                               "외부 근거 검색 없이 알고 있는 내용으로 한국어로 답하세요. 모르면 모른다고 답하세요.")
        baseline_seconds = perf_counter() - started
        started = perf_counter()
        response = answer_question(item.item_id, entry["question"], [], context=evaluation_context)
        rows.append({
            **entry, "without_rag": baseline, "with_rag": asdict(response),
            "seconds_without_rag": baseline_seconds, "seconds_with_rag": perf_counter() - started,
            "review": {"factual_accuracy": None, "citation_support": None, "unknown_handling": None},
        })
    return {
        "executed": True, "created_at": datetime.now(timezone.utc).isoformat(),
        "model": str(getattr(context.model, "model_name", "injected")),
        "embedding_backend": context.backend, "retrieval": settings.get("retrieval", {}),
        "chunking": settings.get("chunking", {}), "results": rows,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="RAG 전후 답변과 처리 시간을 기록합니다.")
    parser.add_argument("--item-id", help="기본 질문 5개를 사용할 식물 ID")
    parser.add_argument("--questions", type=Path, help="item_id/question 객체 배열 JSON")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--embedding-backend", choices=("api", "bge-m3", "e5-base"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
        if args.embedding_backend:
            settings["embedding_backend"] = args.embedding_backend
        context = Runtime(settings=settings)
        if args.questions:
            questions = json.loads(args.questions.read_text(encoding="utf-8-sig"))
        else:
            item_id = args.item_id or context.items[0].item_id
            questions = [{"item_id": item_id, "question": value} for value in context.domain["evidence_questions"]]
        result = evaluate(questions, context, dry_run=args.dry_run)
        if args.dry_run:
            print(f"평가 입력 {result['question_count']}개 확인. 모델/API/DB는 호출하지 않았습니다.")
            return
        output = args.output or project_path("storage/logs") / (
            "rag_evaluation_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
        write_json(output, result)
        print(f"평가 결과 저장: {output}")
        print("사실 정확성과 인용의 타당성은 원문과 대조해 review 필드에 기록하세요.")
    except Exception as error:
        raise SystemExit("평가 실패: " + public_error(error)) from None


if __name__ == "__main__":
    main()
