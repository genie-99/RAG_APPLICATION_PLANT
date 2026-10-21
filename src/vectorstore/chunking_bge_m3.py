"""BAAI/bge-m3 입력 한도를 확인하며 실제 PDF를 청킹한다.

실행: python -m src.vectorstore.chunking_bge_m3
기존 글자 수 기반 분할과 PDF 출처를 유지하고, 모델 토크나이저로 길이를 확인한다.
GPU/임베딩은 사용하지 않으며, 첫 실행에는 토크나이저만 다운로드한다.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from typing import TYPE_CHECKING

from src.collectors.local_files import load_pdf_directory
from src.config import load_settings, project_path
from src.models import Chunk, SourceDocument
from src.vectorstore.chunking import split_document as split_by_characters
from src.vectorstore.store_bge_m3 import MAX_INPUT_TOKENS, MODEL_NAME, MODEL_REVISION

if TYPE_CHECKING:
    from transformers import PreTrainedTokenizerBase


def load_tokenizer() -> PreTrainedTokenizerBase:
    """모델 가중치 없이 BGE-M3의 문장 분해 규칙만 읽는다."""
    try:
        from transformers import AutoTokenizer
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "BGE-M3 토크나이저가 필요합니다. CUDA 지원 PyTorch 설치 후 "
            "python -m pip install -r requirements-bge-m3.txt 명령을 실행하세요."
        ) from exc
    return AutoTokenizer.from_pretrained(
        MODEL_NAME, revision=MODEL_REVISION,
        cache_dir=str(project_path("storage/models")), use_fast=True, trust_remote_code=False,
    )


def split_document(
    document: SourceDocument,
    chunk_size: int,
    chunk_overlap: int,
    *,
    tokenizer: PreTrainedTokenizerBase | None = None,
) -> list[Chunk]:
    """글자 수로 나눈 청크를 검증한다. 한도 초과 본문을 조용히 잘라 버리지 않는다.

    chunk_size/overlap은 기존 설정과 같은 '글자 수'다. 8192는 '토큰 수'이므로
    두 숫자를 직접 비교하지 않고 실제 모델의 토크나이저로 확인한다.
    여러 페이지를 처리할 때는 load_tokenizer() 결과 하나를 재사용한다.
    """
    chunks = split_by_characters(document, chunk_size, chunk_overlap)
    if not chunks:
        return []
    if tokenizer is None:
        tokenizer = load_tokenizer()
    for chunk in chunks:
        # HuggingFaceEmbeddings가 모델에 전달하는 것과 같이 줄바꿈을 공백으로 센다.
        # 저장하는 chunk.text 자체는 수정하지 않아 원본 줄바꿈/표 구조를 보존한다.
        tokens = tokenizer.encode(
            chunk.text.replace("\n", " "), add_special_tokens=True, truncation=False,
        )
        if len(tokens) > MAX_INPUT_TOKENS:
            raise ValueError(
                f"청크 {chunk.chunk_id}가 BGE-M3 입력 한도({MAX_INPUT_TOKENS}토큰)를 "
                f"넘었습니다: {len(tokens)}토큰. settings.json의 chunk_size를 줄이세요."
            )
    return chunks


def load_pdf_chunks(settings: dict) -> list[Chunk]:
    """PDF 전체 페이지를 모아 처리한다. plants.json은 읽지 않는다."""
    chunk_size = settings["chunking"]["chunk_size"]
    chunk_overlap = settings["chunking"]["chunk_overlap"]
    if type(chunk_size) is not int or chunk_size <= 0:
        raise ValueError("chunk_size는 1 이상의 정수여야 합니다.")
    if type(chunk_overlap) is not int or not 0 <= chunk_overlap < chunk_size:
        raise ValueError("chunk_overlap은 0 이상이고 chunk_size보다 작은 정수여야 합니다.")

    directory = project_path(settings["paths"]["raw_documents"])
    pdf_count = sum(path.is_file() and path.suffix.lower() == ".pdf" for path in directory.iterdir())
    if not pdf_count:
        raise FileNotFoundError(f"읽을 PDF가 없습니다: {directory}")
    print(f"RAG2 원문 폴더: {directory}")
    print(f"청킹 설정: 최대 {chunk_size}자, 겹침 {chunk_overlap}자 / BGE-M3 토큰 길이 검증")
    print("BGE-M3 토크나이저 준비 (첫 실행 시 다운로드)", flush=True)
    tokenizer = load_tokenizer()
    documents = load_pdf_directory(
        directory, cache_dir=project_path(settings["paths"]["collection_cache"]),
    )
    document_count = len({(document.item_id, document.document_id) for document in documents})
    if not documents or document_count != pdf_count:
        raise ValueError("모든 PDF의 본문을 확인하지 못했습니다. 빈 문서나 중복 문서 ID를 확인하세요.")
    chunks: list[Chunk] = []
    for document in documents:
        chunks.extend(split_document(document, chunk_size, chunk_overlap, tokenizer=tokenizer))
    if not chunks:
        raise ValueError("PDF에서 청킹할 본문을 얻지 못했습니다.")
    if len({chunk.chunk_id for chunk in chunks}) != len(chunks):
        raise ValueError("중복된 청크 ID가 있습니다. PDF의 항목/문서 ID와 쪽 번호를 확인하세요.")
    print(f"읽은 PDF 수: {document_count}")
    print(f"본문이 있는 페이지 수: {len(documents)}")
    print(f"생성한 청크 수: {len(chunks)}")
    return chunks


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = load_settings()
    try:
        chunks = load_pdf_chunks(settings)
        output = project_path(settings["paths"]["processed_documents"]) / "pdf_chunks_bge_m3.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps([asdict(chunk) for chunk in chunks], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(output)
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        raise SystemExit(f"BGE-M3 청킹 실패: {exc}") from None
    print(f"청크 저장 위치: {output}")
    print("PDF 청킹과 토큰 길이 검증 완료. 임베딩과 DB 저장은 별도 색인 명령으로 실행하세요.")


if __name__ == "__main__":
    main()
