"""F2003~F2005: 검색어 → 캐시 → 후보 선별 → 본문 수집 → 청킹·색인."""
from __future__ import annotations
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path

from src.collectors import cache
from src.collectors.local_files import _read_pdf_manifest, load_document_bundle, load_pdf
from src.collectors.wikipedia import WikipediaCollector
from src.collectors.registry import record_sources
from src.config import project_path
from src.llm import ModelOutputError, invoke_checked, parse_json, selected_ids
from src.models import DocumentCandidate, DomainItem
from src.rag.prompts import render_prompt
from src.services.runtime import Runtime, progress_update, validate_question
from src.vectorstore.indexing import index_document_chunks


def extract_keywords(item: DomainItem, question: str, *, context=None) -> list[str]:
    context = context if context is not None else Runtime()
    question = validate_question(question)
    prompt = render_prompt("keyword_extraction.txt", expert_role=context.domain["expert_role"],
                           item=json.dumps(asdict(item), ensure_ascii=False), question=question)
    def validate(output):
        result = parse_json(output)
        if (not isinstance(result, list) or len(result) > 20
                or any(not isinstance(v, str) or not v.strip() or len(v) > 200 for v in result)):
            raise ModelOutputError("검색어는 200자 이하 문자열 최대 4개의 JSON 배열로만 출력하세요.")
        return result

    result = invoke_checked(context.model, prompt, validate)
    # 이름은 LLM이 빠뜨려도 첫 검색어로 포함한다.
    keywords, seen = [], set()
    for value in [item.title, *result]:
        normalized = cache.normalize_query(value)
        if normalized not in seen:
            seen.add(normalized)
            keywords.append(value.strip())
    return keywords[:4]


def select_candidates(item: DomainItem, question: str, candidates: list[DocumentCandidate],
                      *, context=None) -> list[DocumentCandidate]:
    if not candidates:
        return []
    context = context if context is not None else Runtime()
    by_id = {candidate.candidate_id: candidate for candidate in candidates}
    if len(by_id) != len(candidates):
        raise ValueError("후보 문서 ID가 중복되었습니다.")
    prompt = render_prompt("candidate_selection.txt", expert_role=context.domain["expert_role"],
                           item=json.dumps(asdict(item), ensure_ascii=False), question=question,
                           candidates=json.dumps([asdict(c) for c in candidates], ensure_ascii=False))
    ids = invoke_checked(context.model, prompt,
                         lambda output: selected_ids(parse_json(output), "candidate_ids", set(by_id)))
    primary = [c.candidate_id for c in candidates if c.is_primary]
    # 일반 문서 수 제한보다 항목 자체 문서 보장이 우선한다.
    ordered = list(dict.fromkeys(primary + ids))
    return [by_id[key] for key in ordered if key in primary] + [
        by_id[key] for key in ordered if key not in primary
    ][:5]


def _local_inputs(item, settings):
    directory = project_path(settings["paths"]["raw_documents"])
    manifest = _read_pdf_manifest(directory) if directory.is_dir() else {}
    paths = [path for path in sorted(directory.glob("*.pdf"))
             if manifest.get(path.name, {}).get("item_id") == item.item_id
             or (path.name not in manifest and path.name.startswith(item.item_id + "_"))]
    bundle_value = settings["paths"].get("document_bundle")
    bundle = project_path(bundle_value) if bundle_value else directory / "bundle.json"
    signature = [(path.name, hashlib.sha256(path.read_bytes()).hexdigest(), manifest.get(path.name))
                 for path in paths]
    if bundle.is_file():
        signature.append((str(bundle), hashlib.sha256(bundle.read_bytes()).hexdigest()))
    return paths, manifest, bundle, cache.fingerprint([item.item_id, signature])


def _split_documents(documents, context):
    if context.backend == "bge-m3":
        from src.vectorstore.chunking_bge_m3 import split_document
    elif context.backend == "e5-base":
        from src.vectorstore.chunking_e5_base import split_document
    else:
        from src.vectorstore.chunking import split_document
    options = context.settings["chunking"]
    chunks = []
    for document in documents:
        chunks.extend(split_document(document, options["chunk_size"], options["chunk_overlap"]))
    return chunks


def _index(documents, item, scope, query, context, cache_dir, progress):
    if not documents:
        return
    paths = context.settings["paths"]
    if paths.get("processed_documents"):
        output = project_path(paths["processed_documents"]) / ("collected_" + cache.fingerprint([item.item_id, scope, query]) + ".json")
        cache.write_json(output, [asdict(document) for document in documents])
    if paths.get("sources"):
        record_sources(project_path(paths["sources"]), documents)
    store = context.stores[1]
    collection = getattr(store, "_collection", None)
    identity = {
        "backend": context.backend, "chunking": context.settings["chunking"],
        "collections": context.settings["collections"],
        "generation": str(getattr(collection, "id", "")),
        "embedding": getattr(collection, "metadata", None),
        "documents": [asdict(doc) for doc in documents],
    }
    index_fingerprint = cache.fingerprint(identity)
    # 청킹/임베딩/컬렉션/원문이 바뀌면 재색인한다. DB에서 삭제한 청크도 복원한다.
    if cache.is_indexed(item.item_id, scope, query, index_fingerprint, cache_dir=cache_dir):
        expected = cache.indexed_chunk_ids(item.item_id, scope, query, cache_dir=cache_dir)
        saved = store.get(ids=expected, include=[]) if expected else {"ids": []}
        if expected and set(saved["ids"]) == set(expected):
            progress_update(progress, "이미 색인한 문서 재사용")
            return
    progress_update(progress, "문서 청킹 및 저장")
    chunks = _split_documents(documents, context)
    if not chunks:
        raise ValueError("수집 문서에서 색인할 본문을 얻지 못했습니다.")
    count = index_document_chunks(chunks, store)
    if count != len(chunks):
        raise RuntimeError("문서 색인 확인 건수가 입력과 다릅니다.")
    cache.mark_indexed(item.item_id, scope, query, index_fingerprint, cache_dir=cache_dir,
                       chunk_ids=[chunk.chunk_id for chunk in chunks])


def ensure_documents_indexed(item: DomainItem, question: str, *, context=None, progress=None) -> list[str]:
    context = context if context is not None else Runtime()
    question = validate_question(question)
    options = context.settings.get("ingestion", {})
    mode = options.get("source", "local")
    if mode not in ("local", "wikipedia", "both", "none"):
        raise ValueError("수집 출처는 local, wikipedia, both, none 중 하나여야 합니다.")
    if mode == "none":
        return []
    cache_dir = project_path(context.settings["paths"]["collection_cache"])
    notices = []
    # 같은 공유 저장소에서 여러 사용자의 갱신이 서로 뒤섞이지 않도록 조율한다.
    with context.lock:
        if mode in ("local", "both"):
            progress_update(progress, "선택한 식물의 로컬 문서 확인")
            paths, manifest, bundle, signature = _local_inputs(item, context.settings)
            query = "local:" + signature
            documents = cache.get_cached_documents(item.item_id, "local", query, cache_dir=cache_dir)
            if documents is None:
                documents = []
                for path in paths:
                    documents.extend(load_pdf(path, item.item_id, metadata=manifest.get(path.name, {}),
                                              cache_dir=cache_dir))
                if bundle.is_file():
                    documents.extend(load_document_bundle(bundle, item.item_id))
                documents = [replace(doc, query=query) for doc in documents]
                cache.save_documents(item.item_id, "local", query, documents, cache_dir=cache_dir)
            if not documents:
                notices.append("이 식물에 연결된 로컬 문서가 없습니다.")
            _index(documents, item, "local", query, context, cache_dir, progress)

        if mode in ("wikipedia", "both"):
            progress_update(progress, "문서 검색어 추출")
            keyword_key = cache.fingerprint([item.item_id, question])
            keywords = context.keyword_cache.get(keyword_key)
            if keywords is None:
                keywords = extract_keywords(item, question, context=context)
                if len(context.keyword_cache) >= 256:
                    context.keyword_cache.clear()
                context.keyword_cache[keyword_key] = keywords
            if context.collector is None:
                context.collector = WikipediaCollector(settings=context.settings)
            primary_found = False
            for query in keywords:
                progress_update(progress, "수집 캐시 및 위키백과 문서 확인")
                documents = cache.get_cached_documents(item.item_id, "wikipedia", query, cache_dir=cache_dir)
                if documents is None:
                    candidates = context.collector.search(query, item.item_id)
                    candidates = [replace(candidate, is_primary=(
                        cache.normalize_query(candidate.title) == cache.normalize_query(item.title)
                        or (candidate.is_primary and cache.normalize_query(query) == cache.normalize_query(item.title))
                    )) for candidate in candidates]
                    selected = select_candidates(item, question, candidates, context=context)
                    documents = [context.collector.fetch(candidate, item.item_id, query) for candidate in selected]
                    documents = [doc for doc in documents if doc.is_primary or len(doc.content.strip()) >= 100]
                    cache.save_documents(item.item_id, "wikipedia", query, documents, cache_dir=cache_dir)
                primary_found = primary_found or any(doc.is_primary for doc in documents)
                _index(documents, item, "wikipedia", query, context, cache_dir, progress)
            if not primary_found:
                notices.append("위키백과에서 선택한 식물 자체를 다룬 문서를 확보하지 못했습니다.")
    return notices
