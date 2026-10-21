"""F2005: 외부 문서 청킹. 항목 메타데이터는 이 분할기를 사용하지 않는다."""

from urllib.parse import quote

from src.models import Chunk, SourceDocument

def split_document(document: SourceDocument, chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    """글자 수 기준으로 문서를 나누고 인접 청크의 일부를 겹친다.

    PDF는 페이지별 SourceDocument를 전달한다. 페이지 번호는 출처와 ID에
    보존하고, chunk_index는 전달받은 문서 또는 페이지 안에서 0부터 부여한다.
    """
    if type(chunk_size) is not int or chunk_size <= 0:
        raise ValueError("chunk_size는 1 이상의 정수여야 합니다.")

    if type(chunk_overlap) is not int or not 0 <= chunk_overlap < chunk_size:
        raise ValueError("chunk_overlap은 0 이상이고 chunk_size보다 작은 정수여야 합니다.")

    if not isinstance(document.content, str):
        raise ValueError("문서 본문은 문자열이어야 합니다.")

    for name, value in (("item_id", document.item_id), ("document_id", document.document_id)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"문서에 유효한 {name}가 필요합니다.")

    page = document.source.page
    if page is not None and (type(page) is not int or page < 1):
        raise ValueError("쪽 번호는 1 이상의 정수여야 합니다.")

    # 내용이 없는 문서는 검색용 청크로 저장하지 않는다.
    if not document.content.strip():
        return []

    # ID에 ':'가 포함되어도 다른 항목이나 문서의 ID와 충돌하지 않게 인코딩한다.
    item_key = quote(document.item_id, safe="")
    document_key = quote(document.document_id, safe="")
    id_prefix = f"{item_key}:{document_key}"
    if page is not None:
        id_prefix = f"{id_prefix}:page-{page}"

    chunks: list[Chunk] = []
    start = 0

    while start < len(document.content):
        end = min(start + chunk_size, len(document.content))
        text = document.content[start:end]

        if text.strip():
            chunk_index = len(chunks)
            chunks.append(
                Chunk(
                    chunk_id=f"{id_prefix}:{chunk_index}",
                    document_id=document.document_id,
                    item_id=document.item_id,
                    text=text,
                    source=document.source,
                    chunk_index=chunk_index,
                    query=document.query,
                    collected_at=document.collected_at,
                )
            )

        # 마지막 청크를 만든 뒤 중복된 꼬리 청크가 생기지 않도록 종료한다.
        if end == len(document.content):
            break

        # 다음 청크는 앞 청크의 마지막 chunk_overlap글자를 다시 포함한다.
        start = end - chunk_overlap

    return chunks


def main() -> None:
    import json
    import logging
    from dataclasses import asdict

    # OCR 
    from src.collectors.local_files import load_pdf_directory
    from src.config import load_settings, project_path

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = load_settings()
    directory = project_path(settings["paths"]["raw_documents"])
    # 여기가 OCR 적용하는 곳
    documents = load_pdf_directory(
        directory,
        cache_dir=project_path(settings["paths"]["collection_cache"]),
    )
    chunking_settings = settings["chunking"]
    all_chunks: list[Chunk] = []
    for document in documents:
        all_chunks.extend(
            split_document(
                document,
                chunk_size=chunking_settings["chunk_size"],
                chunk_overlap=chunking_settings["chunk_overlap"],
            )
        )

    if len({chunk.chunk_id for chunk in all_chunks}) != len(all_chunks):
        raise ValueError("서로 다른 PDF가 동일한 청크 ID를 사용합니다. 다운로드 기록을 확인하세요.")
    if not all_chunks:
        raise ValueError("PDF에서 청킹할 본문을 얻지 못했습니다.")

    output = project_path(settings["paths"]["processed_documents"]) / "pdf_chunks.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".json.tmp")
    temporary.write_text(json.dumps([asdict(chunk) for chunk in all_chunks], ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    temporary.replace(output)

    print(f"읽은 PDF 수: {len({(doc.item_id, doc.document_id) for doc in documents})}")
    print(f"본문이 있는 페이지 수: {len(documents)}")
    print(f"생성한 청크 수: {len(all_chunks)}")
    print(f"청크 저장 위치: {output}")
    if all_chunks:
        first = all_chunks[0]
        print(f"첫 청크 ID: {first.chunk_id}")
        print(f"첫 청크 글자 수: {len(first.text)}")
        print(first.text)
        print(f"출처: {first.source.uri} / {first.source.page}쪽")


if __name__ == "__main__":
    main()
