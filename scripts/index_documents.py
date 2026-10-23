"""F2005: 로컬 PDF 읽기 → 설정 기반 청킹 → RAG2 임베딩·저장 전체 실행.

실행: python -m scripts.index_documents
입력 확인: python -m scripts.index_documents --dry-run
로컬 GPU: python -m scripts.index_documents --embedding-backend bge-m3
E5 GPU: python -m scripts.index_documents --embedding-backend e5-base
PDF 추출 캐시를 재사용하고, 현재 설정으로 청킹한 결과를 직접 색인 함수에 전달한다.
plants.json이나 pdf_chunks.json을 입력으로 사용하지 않는다.
"""

import argparse
import logging

from src.collectors.local_files import load_pdf_directory
from src.collectors.registry import record_sources
from src.config import load_settings, project_path
from src.models import Chunk
from src.vectorstore.chunking import split_document
from src.vectorstore.indexing import index_document_chunks
from src.vectorstore.store import create_stores


def _load_pdf_chunks(settings: dict) -> list[Chunk]:
    """기존 API 버전의 PDF 로딩과 글자 수 기반 청킹."""
    directory = project_path(settings["paths"]["raw_documents"])
    chunk_size = settings["chunking"]["chunk_size"]
    chunk_overlap = settings["chunking"]["chunk_overlap"]
    # 오래 걸릴 수 있는 PDF/OCR 처리 전에 청킹 설정부터 확인한다.
    if type(chunk_size) is not int or chunk_size <= 0:
        raise ValueError("chunk_size는 1 이상의 정수여야 합니다.")
    if type(chunk_overlap) is not int or not 0 <= chunk_overlap < chunk_size:
        raise ValueError("chunk_overlap은 0 이상이고 chunk_size보다 작은 정수여야 합니다.")

    print(f"RAG2 원문 폴더: {directory}")
    print(f"청킹 설정: 최대 {chunk_size}자, 겹침 {chunk_overlap}자")
    print("PDF 본문 읽기 시작 (기존 추출 캐시 재사용)", flush=True)
    pdf_count = sum(path.is_file() and path.suffix.lower() == ".pdf" for path in directory.iterdir())
    documents = load_pdf_directory(
        directory, cache_dir=project_path(settings["paths"]["collection_cache"]),
    )
    document_count = len({(document.item_id, document.document_id) for document in documents})
    if not documents or document_count != pdf_count:
        raise ValueError("모든 PDF의 본문을 확인하지 못했습니다. 빈 문서나 중복 문서 ID를 확인하세요.")

    # 한 PDF의 페이지를 개별 색인하면 다른 페이지가 오래된 청크로 삭제될 수 있다.
    # 모든 페이지를 먼저 청킹한 뒤, 전체 목록으로 index_document_chunks를 한 번 호출한다.
    chunks: list[Chunk] = []
    for document in documents:
        chunks.extend(split_document(document, chunk_size=chunk_size, chunk_overlap=chunk_overlap))
    if not chunks:
        raise ValueError("PDF에서 색인할 청크를 얻지 못했습니다.")
    if len({chunk.chunk_id for chunk in chunks}) != len(chunks):
        raise ValueError("중복된 청크 ID가 있습니다. PDF의 항목/문서 ID와 페이지 번호를 확인하세요.")

    print(f"읽은 PDF 수: {document_count}")
    print(f"본문이 있는 페이지 수: {len(documents)}")
    print(f"생성한 청크 수: {len(chunks)}")
    return chunks


def run(*, dry_run: bool = False, embedding_backend: str = "api") -> int:
    """PDF 전체를 모아 색인한다. 로컬 모델의 dry_run은 토크나이저만 필요하다."""
    if embedding_backend not in {"api", "bge-m3", "e5-base"}:
        raise ValueError("embedding_backend는 api, bge-m3, e5-base 중 하나여야 합니다.")
    settings = load_settings()
    if embedding_backend == "bge-m3":
        from src.vectorstore.chunking_bge_m3 import load_pdf_chunks

        chunks = load_pdf_chunks(settings)
    elif embedding_backend == "e5-base":
        from src.vectorstore.chunking_e5_base import load_pdf_chunks

        chunks = load_pdf_chunks(settings)
    else:
        chunks = _load_pdf_chunks(settings)
    if dry_run:
        print("RAG2 입력 준비 확인 완료 (--dry-run: 임베딩 및 DB 저장 없음)")
        return len(chunks)

    # 두 번째 반환값이 RAG2 저장소다. 색인은 원본 PDF나 추출 캐시를 수정하지 않는다.
    if embedding_backend == "bge-m3":
        from src.vectorstore.store_bge_m3 import collection_names, create_stores as create_bge_stores

        _, document_store = create_bge_stores(settings)
        collection_name = collection_names(settings)[1]
    elif embedding_backend == "e5-base":
        from src.vectorstore.store_e5_base import collection_names, create_stores as create_e5_stores

        _, document_store = create_e5_stores(settings)
        collection_name = collection_names(settings)[1]
    else:
        _, document_store = create_stores(settings)
        collection_name = settings["collections"]["documents"]
    before = len(document_store.get(include=[])["ids"])
    print(f"대상 컬렉션: {collection_name}")
    print(f"색인 전 컬렉션 전체 건수: {before}")
    print("RAG2 임베딩 및 저장 시작", flush=True)
    stored = index_document_chunks(chunks, document_store)
    if stored != len(chunks):
        raise RuntimeError(f"입력 청크 {len(chunks)}개와 저장 확인 {stored}개가 다릅니다.")
    after = len(document_store.get(include=[])["ids"])
    if settings["paths"].get("sources"):
        record_sources(project_path(settings["paths"]["sources"]), chunks)

    # 실제 저장/오래된 청크 정리/결과 조회가 성공해야 완료를 표시한다.
    print(f"이번 입력의 저장 확인: {stored}건")
    print(f"색인 후 컬렉션 전체 건수: {after} (변화: {after - before:+d})")
    print(f"DB 저장 위치: {project_path(settings['paths']['vector_store']).resolve()}")
    print("RAG2 색인 완료")
    return stored


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="로컬 PDF를 청킹하여 RAG2 저장소에 색인합니다.")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="PDF 읽기와 청킹만 확인합니다. PDF 캐시 생성과 로컬 모델 토크나이저 다운로드가 있을 수 있습니다.",
    )
    parser.add_argument(
        "--embedding-backend", choices=("api", "bge-m3", "e5-base"), default="api",
        help="api: 기존 청킹/API / bge-m3 또는 e5-base: 모델별 청킹과 로컬 NVIDIA GPU 임베딩",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        run(dry_run=args.dry_run, embedding_backend=args.embedding_backend)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError) as exc:
        raise SystemExit(f"RAG2 색인 실패: {exc}") from None
    except Exception as exc:
        hint = "GPU·모델 다운로드와 DB 연결" if args.embedding_backend != "api" else "임베딩 API의 키·모델 권한과 DB 연결"
        raise SystemExit(f"RAG2 색인 실패 ({type(exc).__name__}). {hint}을 확인하세요.") from None


if __name__ == "__main__":
    main()
