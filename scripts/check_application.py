"""실제 모델/API를 호출하는 선택적 서비스 검사. 결과를 JSON으로 저장한다."""
import argparse
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from time import perf_counter

from src.collectors.cache import write_json
from src.config import project_path
from src.rag.retrieval import retrieve_evidence
from src.services.chat import answer_question
from src.services.discovery import discover_items
from src.services.domain_feature import run_domain_feature
from src.services.errors import public_error
from src.services.ingestion import ensure_documents_indexed
from src.services.runtime import Runtime


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--item-id", default="plant-0001")
    args = parser.parse_args(argv)
    context = Runtime()
    item = context.item(args.item_id)
    question = "적정 온도와 습도는 어떻게 되나요?"
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "item_id": item.item_id, "checks": {}}
    checks = (
        ("chat", lambda: asdict(answer_question(item.item_id, question, [], context=context))),
        ("guide", lambda: asdict(run_domain_feature(
            item.item_id, "북향 창가에서 키우려고 합니다. 근거를 바탕으로 짧은 관리 체크리스트를 작성해 주세요.", context=context))),
        ("discovery", lambda: [value.item_id for value in discover_items(
            f"이름이 '{item.title}'인 식물을 찾아주세요.", context=context)]),
    )
    for name, action in checks:
        started = perf_counter()
        try:
            result = action()
            ok = bool(result.get("cited_evidence")) if isinstance(result, dict) else item.item_id in result
            report["checks"][name] = {"ok": ok, "result": result}
        except Exception as error:
            report["checks"][name] = {"ok": False, "error": public_error(error)}
        report["checks"][name]["seconds"] = round(perf_counter() - started, 3)
        print(f"{name}: {'통과' if report['checks'][name]['ok'] else '실패'} "
              f"({report['checks'][name]['seconds']}초)", flush=True)
    try:
        progress = []
        ensure_documents_indexed(item, question, context=context, progress=progress.append)
        report["checks"]["cache"] = {"ok": "이미 색인한 문서 재사용" in progress, "progress": progress}
        report["retrieval_comparison"] = {}
        for mode in ("similarity", "mmr"):
            settings = deepcopy(context.settings)
            settings["retrieval"]["search_type"] = mode
            evidence = retrieve_evidence(item.item_id, question, settings, stores=context.stores)
            report["retrieval_comparison"][mode] = [entry.chunk.chunk_id for entry in evidence]
        report["checks"]["retrieval"] = {"ok": all(
            ids and ids[0] == item.item_id for ids in report["retrieval_comparison"].values())}
    except Exception as error:
        report["checks"]["retrieval"] = {"ok": False, "error": public_error(error)}
    output = project_path("storage/logs/application_check_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
    write_json(output, report)
    print(f"실제 서비스 검사 결과: {output}")
    return 0 if all(check["ok"] for check in report["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
