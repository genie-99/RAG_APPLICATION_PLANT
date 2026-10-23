"""명시한 외부 서비스만 실제 호출한다. API 키나 오류 응답 원문은 출력하지 않는다."""
import argparse
import json
import os
from time import monotonic

from src.config import load_environment


def check_chat():
    from src.llm import create_chat_model
    model = create_chat_model()
    result = model.invoke("연결 확인 요청입니다. '연결 정상'이라는 한 문장만 출력하세요.")
    content = getattr(result, "content", "")
    if not content:
        raise ValueError("모델 응답이 비어 있습니다.")
    return {"model": os.getenv("CHAT_MODEL", ""), "response_received": True}


def check_wikipedia():
    from src.collectors.wikipedia import WikipediaCollector
    collector = WikipediaCollector()
    candidates = collector.search("스킨답서스", "connection-check")
    if not candidates:
        raise ValueError("검색 결과가 없습니다.")
    document = collector.fetch(candidates[0], "connection-check", "스킨답서스")
    return {"candidate_count": len(candidates), "title": document.source.title,
            "content_characters": len(document.content)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chat", action="store_true", help="현재 CHAT_MODEL을 한 번 호출합니다.")
    parser.add_argument("--wikipedia", action="store_true", help="위키백과 검색과 본문 수집을 확인합니다.")
    args = parser.parse_args(argv)
    if not (args.chat or args.wikipedia):
        parser.error("--chat 또는 --wikipedia를 지정하세요.")
    load_environment()
    report = {}
    for name, enabled, check in (("chat", args.chat, check_chat),
                                  ("wikipedia", args.wikipedia, check_wikipedia)):
        if not enabled:
            continue
        started = monotonic()
        try:
            report[name] = {"ok": True, **check()}
        except Exception as error:
            # API 오류의 원문에는 요청/인증정보가 포함될 수 있으므로 출력하지 않는다.
            report[name] = {"ok": False, "error_type": type(error).__name__}
            status = getattr(error, "status_code", None)
            if isinstance(status, int):
                report[name]["http_status"] = status
        report[name]["elapsed_seconds"] = round(monotonic() - started, 3)
        print(json.dumps({name: report[name]}, ensure_ascii=False), flush=True)
    return 0 if all(result["ok"] for result in report.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
