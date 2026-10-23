"""항목·질문으로 로컬/위키백과 문서를 수집·저장하고 RAG2에 색인한다."""
import argparse
from src.config import load_settings
from src.services.errors import public_error
from src.services.ingestion import _local_inputs, ensure_documents_indexed
from src.services.runtime import Runtime


def run(item_id, question, *, source="local", embedding_backend=None, dry_run=False, context=None):
    if context is None:
        settings = load_settings()
        settings["ingestion"] = {"source": source}
        if embedding_backend is not None:
            settings["embedding_backend"] = embedding_backend
        context = Runtime(settings=settings)
    item = context.item(item_id)
    if dry_run:
        if source in ("local", "both"):
            paths, _, bundle, _ = _local_inputs(item, context.settings)
            print(f"선택 항목의 PDF: {len(paths)}건 / 문서 묶음: {'있음' if bundle.is_file() else '없음'}")
        print(f"항목: {item.title} / 출처: {source}")
        print("입력 확인 완료. 외부 API·DB 연결·색인은 실행하지 않았습니다.")
        return []
    notices = ensure_documents_indexed(item, question, context=context, progress=print)
    for notice in notices:
        print(notice)
    print("문서 준비 처리 완료. 문서가 없는 경우 안내 메시지를 확인하세요.")
    return notices


def main(argv=None):
    parser = argparse.ArgumentParser(description="선택한 식물의 문서를 수집하고 색인합니다.")
    parser.add_argument("--item-id", required=True)
    parser.add_argument("--question", default="이 식물의 관리 방법을 알려주세요.")
    parser.add_argument("--source", choices=("local", "wikipedia", "both"), default="local")
    parser.add_argument("--embedding-backend", choices=("api", "bge-m3", "e5-base"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        run(args.item_id, args.question, source=args.source, embedding_backend=args.embedding_backend,
            dry_run=args.dry_run)
    except Exception as error:
        raise SystemExit("문서 준비 실패: " + public_error(error)) from None


if __name__ == "__main__":
    main()
