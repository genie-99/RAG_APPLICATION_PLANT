"""F2001/F2002: 항목 로드 → 텍스트 생성 → RAG1 임베딩·저장 전체 실행.

실행: python -m scripts.index_items
입력 확인: python -m scripts.index_items --dry-run
로컬 GPU: python -m scripts.index_items --embedding-backend bge-m3
E5 GPU: python -m scripts.index_items --embedding-backend e5-base
기본 실행은 store.py에 설정한 임베딩 API를 호출하고 Chroma에 저장한다.
"""

import argparse
import logging

from src.config import load_domain, load_settings, project_path
from src.collectors.registry import record_sources
from src.data.loader import load_items
from src.data.text_builder import build_item_text
from src.vectorstore.indexing import index_items
from src.vectorstore.store import create_stores


def run(*, dry_run: bool = False, embedding_backend: str = "api") -> int:
    """설정된 항목을 읽어 색인한다. dry_run은 텍스트 생성까지만 확인한다."""
    if embedding_backend not in {"api", "bge-m3", "e5-base"}:
        raise ValueError("embedding_backend는 api, bge-m3, e5-base 중 하나여야 합니다.")
    # 1. 입력 경로와 최소 항목 수는 설정 파일에서 가져온다.
    settings = load_settings()
    domain = load_domain()
    minimum_items = domain.get("minimum_items", 100)
    if type(minimum_items) is not int or minimum_items < 1:
        raise ValueError("domain.json의 minimum_items는 1 이상의 정수여야 합니다.")
    path = project_path(settings["paths"]["items"])
    items = load_items(path, minimum_items=minimum_items)
    print(f"RAG1 입력 파일: {path}")
    print(f"입력 식물 수: {len(items)}")

    # DB나 API 없이 읽기/텍스트 생성만 확인한다. .env도 읽지 않는다.
    if dry_run:
        texts = [build_item_text(item, domain) for item in items]
        if any(not text.strip() for text in texts):
            raise ValueError("비어 있는 검색 텍스트가 있습니다. item_text_fields를 확인하세요.")
        print(f"생성한 검색 텍스트 수: {len(texts)}")
        print("RAG1 입력 준비 확인 완료 (--dry-run: 임베딩 및 DB 저장 없음)")
        return len(texts)

    # 2. 첫 번째 반환값이 RAG1 저장소다. RAG2 저장소와 구분해서 전달한다.
    if embedding_backend == "bge-m3":
        from src.vectorstore.store_bge_m3 import collection_names, create_stores as create_bge_stores

        item_store, _ = create_bge_stores(settings)
        collection_name = collection_names(settings)[0]
    elif embedding_backend == "e5-base":
        from src.vectorstore.store_e5_base import collection_names, create_stores as create_e5_stores

        item_store, _ = create_e5_stores(settings)
        collection_name = collection_names(settings)[0]
    else:
        item_store, _ = create_stores(settings)
        collection_name = settings["collections"]["items"]
    before = len(item_store.get(include=[])["ids"])
    print(f"대상 컬렉션: {collection_name}")
    print(f"색인 전 컬렉션 전체 건수: {before}")
    print("RAG1 임베딩 및 저장 시작", flush=True)

    # 3. index_items 내부에서 build_item_text → 임베딩 → upsert → 저장 검증을 수행한다.
    stored = index_items(items, item_store, domain)
    if stored != len(items):
        raise RuntimeError(f"입력 {len(items)}건과 저장 확인 {stored}건이 다릅니다.")
    after = len(item_store.get(include=[])["ids"])
    if settings["paths"].get("sources"):
        record_sources(project_path(settings["paths"]["sources"]), items)

    # 완료 안내는 색인과 결과 조회가 모두 성공한 뒤에 출력한다.
    print(f"이번 입력의 저장 확인: {stored}건")
    print(f"색인 후 컬렉션 전체 건수: {after} (변화: {after - before:+d})")
    print(f"DB 저장 위치: {project_path(settings['paths']['vector_store']).resolve()}")
    print("RAG1 색인 완료")
    return stored


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="items.json을 읽어 RAG1 저장소에 색인합니다.")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="항목 읽기와 검색 텍스트 생성만 확인합니다. API와 Chroma는 사용하지 않습니다.",
    )
    parser.add_argument(
        "--embedding-backend", choices=("api", "bge-m3", "e5-base"), default="api",
        help="api: 기존 API / bge-m3 또는 e5-base: 해당 모델의 로컬 NVIDIA GPU 임베딩",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        run(dry_run=args.dry_run, embedding_backend=args.embedding_backend)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError) as exc:
        raise SystemExit(f"RAG1 색인 실패: {exc}") from None
    except Exception as exc:
        # 외부 API 응답 원문에는 인증정보가 포함될 수 있어 오류 종류만 표시한다.
        hint = "GPU·모델 다운로드와 DB 연결" if args.embedding_backend != "api" else "임베딩 API의 키·모델 권한과 DB 연결"
        raise SystemExit(f"RAG1 색인 실패 ({type(exc).__name__}). {hint}을 확인하세요.") from None


if __name__ == "__main__":
    main()
