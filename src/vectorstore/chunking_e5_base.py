"""multilingual-e5-base의 512토큰 한도에 맞춰 PDF를 자동으로 더 작게 나눈다.

실행: python -m src.vectorstore.chunking_e5_base
기존 chunk_size/overlap의 단위는 글자 수이며, 실제 E5 입력 길이도 함께 검사한다.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from typing import TYPE_CHECKING
from urllib.parse import quote

from src.collectors.local_files import load_pdf_directory
from src.config import load_settings, project_path
from src.models import Chunk, SourceDocument
from src.vectorstore.store_e5_base import MAX_INPUT_TOKENS, input_token_count, load_tokenizer

if TYPE_CHECKING:
    from transformers import PreTrainedTokenizerBase


def _validate_sizes(chunk_size: int, chunk_overlap: int) -> None:
    if type(chunk_size) is not int or chunk_size <= 0:
        raise ValueError("chunk_size는 1 이상의 정수여야 합니다.")
    if type(chunk_overlap) is not int or not 0 <= chunk_overlap < chunk_size:
        raise ValueError("chunk_overlap은 0 이상이고 chunk_size보다 작은 정수여야 합니다.")


def _fit_end(text: str, start: int, end: int, tokenizer: PreTrainedTokenizerBase) -> int:
    """접두사/특수 토큰을 포함해 한도에 들어오는 원문 끝 위치를 찾는다."""
    if input_token_count(text[start:end], tokenizer) <= MAX_INPUT_TOKENS:
        return end
    low, high = start, end - 1
    # 문자열 길이로 탐색하되 매 후보를 실제 토크나이저로 확인한다.
    # 토큰 합치기 때문에 최장 구간이라는 보장은 없지만, 선택된 구간은 항상 한도 이하다.
    while low < high:
        middle = (low + high + 1) // 2
        if input_token_count(text[start:middle], tokenizer) <= MAX_INPUT_TOKENS:
            low = middle
        else:
            high = middle - 1
    if low == start:
        raise ValueError("문자 하나도 E5 입력 한도에 들어가지 않습니다. 토크나이저 설정을 확인하세요.")
    return low


def split_document(
    document: SourceDocument,
    chunk_size: int,
    chunk_overlap: int,
    *,
    tokenizer: PreTrainedTokenizerBase | None = None,
) -> list[Chunk]:
    """원문을 보존하며 나눈다. 접두사는 토큰 계산에만 넣고 결과 본문에는 넣지 않는다.

    E5 토큰 한도로 짧아진 청크의 겹침은 최대 청크 길이의 절반으로 줄인다.
    글자 수 설정이 커도 본문 누락이나 무한 반복 없이 다음 위치로 진행한다.
    """
    _validate_sizes(chunk_size, chunk_overlap)
    if not isinstance(document.content, str):
        raise ValueError("문서 본문은 문자열이어야 합니다.")
    for name, value in (("item_id", document.item_id), ("document_id", document.document_id)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"문서에 유효한 {name}가 필요합니다.")
    page = document.source.page
    if page is not None and (type(page) is not int or page < 1):
        raise ValueError("쪽 번호는 1 이상의 정수여야 합니다.")
    if not document.content.strip():
        return []
    if tokenizer is None:
        tokenizer = load_tokenizer()

    id_prefix = f"{quote(document.item_id, safe='')}:{quote(document.document_id, safe='')}"
    if page is not None:
        id_prefix += f":page-{page}"
    chunks: list[Chunk] = []
    text = document.content
    start = 0
    while start < len(text):
        end = _fit_end(text, start, min(start + chunk_size, len(text)), tokenizer)
        content = text[start:end]
        if content.strip():
            index = len(chunks)
            chunks.append(Chunk(
                chunk_id=f"{id_prefix}:{index}", document_id=document.document_id,
                item_id=document.item_id, text=content, source=document.source,
                chunk_index=index, query=document.query, collected_at=document.collected_at,
            ))
        if end == len(text):
            break
        # 큰 겹침 설정 때문에 짧아진 청크가 한 글자씩만 전진하지 않도록 제한한다.
        overlap = min(chunk_overlap, (end - start) // 2)
        start = end - overlap
    return chunks


def load_pdf_chunks(settings: dict) -> list[Chunk]:
    chunk_size = settings["chunking"]["chunk_size"]
    chunk_overlap = settings["chunking"]["chunk_overlap"]
    _validate_sizes(chunk_size, chunk_overlap)
    directory = project_path(settings["paths"]["raw_documents"])
    pdf_count = sum(path.is_file() and path.suffix.lower() == ".pdf" for path in directory.iterdir())
    if not pdf_count:
        raise FileNotFoundError(f"읽을 PDF가 없습니다: {directory}")
    print(f"RAG2 원문 폴더: {directory}")
    print(f"E5 청킹: 최대 {chunk_size}자 / 접두사 포함 {MAX_INPUT_TOKENS}토큰 이내")
    print("E5-base 토크나이저 준비 (첫 실행 시 다운로드)", flush=True)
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
    print(f"생성한 E5 청크 수: {len(chunks)}")
    return chunks


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = load_settings()
    try:
        chunks = load_pdf_chunks(settings)
        output = project_path(settings["paths"]["processed_documents"]) / "pdf_chunks_e5_base.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps([asdict(chunk) for chunk in chunks], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary.replace(output)
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        raise SystemExit(f"E5-base 청킹 실패: {exc}") from None
    print(f"청크 저장 위치: {output}")
    print("PDF 청킹 완료. 임베딩은 --embedding-backend e5-base 색인 명령으로 실행하세요.")


if __name__ == "__main__":
    main()
