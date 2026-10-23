"""Compare generation and embedding models with separately rebuilt Chroma indexes.

The real retrieve/generate nodes run on frozen retrieval results. Gold labels are
only available to metric functions and the judge, never to answering nodes.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
import csv
from datetime import datetime, timezone
import importlib.metadata
import json
import math
import os
from pathlib import Path
import random
import shutil
import sys
from time import perf_counter

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.compare_evaluations import (
    JUDGE_PROMPT, JUDGE_VERSION, average, digest, directory_hashes, file_digest,
    judge_trial, percentile, run_trial, safe_error, source_fingerprints,
    summarize, validate_references, write_json,
)


def ranking_metrics(ranked_ids, gold_ids, k):
    """Precision uses actual returned count; absent relevance labels yield NA."""
    if len(ranked_ids) != len(set(ranked_ids)) or k < 1:
        raise ValueError("Ranking must be unique and k must be positive")
    gold, selected = set(gold_ids), ranked_ids[:k]
    if not gold:
        return dict(recall=None, precision=None, hit_rate=None, rr=None, ndcg=None)
    relevance = [int(chunk_id in gold) for chunk_id in selected]
    hits = sum(relevance)
    first = next((i + 1 for i, relevant in enumerate(relevance) if relevant), None)
    dcg = sum(relevant / math.log2(i + 2) for i, relevant in enumerate(relevance))
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(gold), k)))
    return {"recall": hits / len(gold),
            "precision": hits / len(selected) if selected else None,
            "hit_rate": int(hits > 0), "rr": 1 / first if first else 0.0,
            "ndcg": dcg / ideal}


class ItemSnapshotStore:
    def __init__(self, records):
        self.records = records

    def get(self, *, ids, include):
        found = [key for key in ids if key in self.records]
        return {"ids": found, "documents": [self.records[key]["text"] for key in found],
                "metadatas": [deepcopy(self.records[key]["metadata"]) for key in found]}


class FrozenDocumentStore:
    """Only the saved query and item filter can access these ranked documents."""
    def __init__(self, question, item_id, ranked_ids, records):
        self.question, self.item_id = question, item_id
        self.ranked_ids, self.records = ranked_ids, records

    def similarity_search(self, query, *, k, filter):
        from langchain_core.documents import Document
        if query != self.question or filter != {"item_id": self.item_id}:
            raise ValueError("Frozen retrieval query or item scope changed")
        rows = [self.records[key] for key in self.ranked_ids[:k]]
        if any(row["metadata"]["item_id"] != self.item_id for row in rows):
            raise ValueError("Cross-item evidence in frozen retrieval")
        return [Document(page_content=row["text"], metadata=deepcopy(row["metadata"])) for row in rows]


def export_store(store):
    data = store.get(include=["documents", "metadatas"])
    return {key: {"text": text, "metadata": metadata}
            for key, text, metadata in sorted(zip(data["ids"], data["documents"], data["metadatas"]))}


def variants_for(config):
    result = []
    for k in config["generation_top_k"]:
        for embedding in config["embedding_models"]:
            for model in config["chat_models"]:
                result.append({"id": f"{model.replace('-', '_').replace('.', '_')}_{embedding.rsplit('-', 1)[1]}_k{k}",
                               "label": f"{model} / {embedding} / k={k}",
                               "model": model, "resolved_model": model, "embedding_model": embedding,
                               "use_skill": config["use_skill"],
                               "retrieval": {"search_type": "similarity", "top_k": k}})
    return result


def prepare_embeddings(client, model, records, cases, output, corpus_hash):
    """Cache vectors with identity/hash checks; every corpus uses its own directory."""
    from scripts.local_evaluation_embeddings import LOCAL_MODULES, prepare_local_embeddings
    if model in LOCAL_MODULES:
        return prepare_local_embeddings(model, records, cases, output, corpus_hash)
    import numpy as np
    folder = output / "embeddings" / model
    folder.mkdir(parents=True, exist_ok=True)
    signature = digest({"model": model, "corpus": corpus_hash,
                        "queries": [{"id": c["id"], "question": c["question"]} for c in cases]})
    manifest_path, vectors_path = folder / "manifest.json", folder / "vectors.npz"
    if manifest_path.exists():
        saved = json.loads(manifest_path.read_text(encoding="utf-8"))
        if saved["signature"] != signature:
            raise ValueError("Embedding cache identity or corpus changed")
        if saved.get("completed"):
            if file_digest(vectors_path) != saved["vectors_sha256"]:
                raise ValueError("Saved embedding vectors changed")
            with np.load(vectors_path, allow_pickle=False) as arrays:
                return saved, arrays["documents"], arrays["queries"]
    saved = {"signature": signature, "model": model, "corpus_sha256": corpus_hash,
             "document_ids": list(records), "query_ids": [c["id"] for c in cases],
             "document_calls": [], "query_calls": [], "completed": False}
    write_json(manifest_path, saved)

    def embed(texts, kind):
        started = perf_counter()
        reply = client.embeddings.create(model=model, input=texts, encoding_format="float")
        vectors = [item.embedding for item in sorted(reply.data, key=lambda item: item.index)]
        if len(vectors) != len(texts) or len({len(v) for v in vectors}) != 1:
            raise ValueError("Embedding response shape does not match inputs")
        if reply.model != model:
            raise ValueError("Provider returned a different embedding model")
        saved[kind + "_calls"].append({"seconds": perf_counter() - started, "input_count": len(texts),
                                      "returned_model": reply.model, "usage": reply.usage.model_dump()})
        write_json(manifest_path, saved)
        return vectors

    texts, vectors = [row["text"] for row in records.values()], []
    for offset in range(0, len(texts), 64):
        vectors.extend(embed(texts[offset:offset + 64], "document"))
    queries = [embed([case["question"]], "query")[0] for case in cases]
    documents, queries = np.asarray(vectors, dtype=np.float32), np.asarray(queries, dtype=np.float32)
    if documents.ndim != 2 or queries.shape[1] != documents.shape[1]:
        raise ValueError("Document and query dimensions differ")
    if not np.isfinite(documents).all() or not np.isfinite(queries).all():
        raise ValueError("Embedding vector contains non-finite values")
    np.savez_compressed(vectors_path, documents=documents, queries=queries)
    saved.update(completed=True, dimension=documents.shape[1],
                 document_vector_bytes=documents.nbytes, query_vector_bytes=queries.nbytes,
                 vectors_sha256=file_digest(vectors_path))
    write_json(manifest_path, saved)
    return saved, documents, queries


def retrieve_all(model, records, cases, vectors, queries, output, corpus_hash, cutoffs):
    import chromadb
    from chromadb.config import Settings
    folder = output / "embeddings" / model / "index"
    client = chromadb.PersistentClient(path=str(folder), settings=Settings(anonymized_telemetry=False))
    identity = {"embedding_model": model, "corpus_sha256": corpus_hash, "dimension": vectors.shape[1]}
    collection = client.get_or_create_collection("evaluation_documents", embedding_function=None,
                                                 metadata=identity, configuration={"hnsw": {"space": "cosine"}})
    if collection.metadata != identity:
        raise ValueError("Index embedding identity changed")
    started = perf_counter()
    ids = list(records)
    if collection.count() != len(ids):
        for offset in range(0, len(ids), 64):
            batch = ids[offset:offset + 64]
            collection.upsert(ids=batch, documents=[records[key]["text"] for key in batch],
                              metadatas=[records[key]["metadata"] for key in batch],
                              embeddings=vectors[offset:offset + 64].tolist())
    index_write_seconds = perf_counter() - started
    if digest(export_store(collection)) != digest(records):
        raise ValueError("Rebuilt index texts or IDs differ from source corpus")
    results = []
    for case, vector in zip(cases, queries):
        candidate_count = sum(r["metadata"]["item_id"] == case["item_id"] for r in records.values())
        started = perf_counter()
        data = collection.query(query_embeddings=[vector.tolist()], where={"item_id": case["item_id"]},
                                n_results=min(max(cutoffs), candidate_count), include=["distances"])
        ranked = data["ids"][0]
        results.append({"case_id": case["id"], "embedding_model": model,
                        "candidate_count": candidate_count, "ranked_ids": ranked,
                        "cosine_distances": data["distances"][0],
                        "search_seconds": perf_counter() - started,
                        "metrics": {str(k): ranking_metrics(ranked, case["relevant_external_ids"], k) for k in cutoffs}})
    return results, index_write_seconds


def paired_comparisons(rows, variants):
    pairs = []
    for i, left in enumerate(variants):
        for right in variants[i + 1:]:
            fields = ("model", "embedding_model", "retrieval")
            changed = [field for field in fields if left[field] != right[field]]
            if len(changed) != 1:
                continue
            indexed = {(r["case_id"], r["repeat"]): r for r in rows if r["variant_id"] == left["id"]}
            wins = ties = losses = 0
            for row in rows:
                if row["variant_id"] != right["id"]:
                    continue
                other = indexed.get((row["case_id"], row["repeat"]))
                if not other or any(r.get("judge", {}).get("status") != "ok" for r in (row, other)):
                    continue
                delta = row["judge"]["scores"]["correctness"] - other["judge"]["scores"]["correctness"]
                wins += int(delta > 0)
                ties += int(delta == 0)
                losses += int(delta < 0)
            pairs.append({"left": left["id"], "right": right["id"], "changed": changed[0],
                          "right_wins": wins, "ties": ties, "right_losses": losses})
    return pairs


def verify_fair_inputs(rows, variants):
    lookup, groups = {v["id"]: v for v in variants}, {}
    for row in rows:
        if row["status"] != "ok":
            continue
        variant = lookup[row["variant_id"]]
        key = (row["case_id"], row["repeat"], variant["embedding_model"], variant["retrieval"]["top_k"])
        signature = digest({"evidence": row["evidence"], "skill": row["skill_sha256"],
                            "first_prompt": row["model_calls"][0]["prompt_sha256"]})
        if key in groups and groups[key] != signature:
            raise ValueError("Answer models did not receive identical evidence and prompts")
        groups[key] = signature
    return len(groups)


def report(result):
    def number(value):
        return "N/A" if value is None else f"{value:.3f}"
    lines = ["# 답변 모델·임베딩 교차 평가", "", f"실행: {result['run_id']}", "",
             "8문항 파일럿. AI 보조 정답지와 LLM 채점은 사람의 검수를 받지 않았습니다.",
             "시간은 저장된 검색 결과를 실제 retrieve/generate 노드에 전달한 실행 시간입니다.",
             "실시간 질의 임베딩·벡터 검색·UI·수집 시간은 포함하지 않습니다.", "",
             "| 조건 | 성공/계획 | 정답성 /2 | 답변 가능 완전 정답 | 불가 처리 | 근거 충실도 /2 | 중앙 초 | 입력 토큰 | 출력 토큰 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for key, s in result.get("summary", {}).items():
        lines.append(f"| {key} | {s['successful']}/{s['planned']} | {number(s['judge_means_0_to_2']['correctness'])} | {number(s['answerable_correct_rate'])} | {number(s['unknown_handling_rate'])} | {number(s['judge_means_0_to_2']['groundedness'])} | {number(s['latency_median_seconds'])} | {number(s['mean_input_tokens'])} | {number(s['mean_output_tokens'])} |")
    lines += ["", "## 검색 지표", "", "기본 정보는 제외합니다. 정답 외부 문서가 없는 3문항은 NA입니다.", "",
              "| 임베딩 | k | 채점 문항 | Recall | Precision 실제 반환 수 | Hit rate | MRR@k | nDCG@k |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for model, data in result.get("embedding_summary", {}).items():
        for k, metrics in data["quality"].items():
            lines.append(f"| {model} | {k} | {metrics['count']} | " + " | ".join(number(metrics[name]) for name in ("recall", "precision", "hit_rate", "rr", "ndcg")) + " |")
    lines += ["", "## 같은 문항에서 한 조건만 바꾼 비교", "", "승/무/패는 오른쪽 조건의 정답성 기준입니다.", "",
              "| 왼쪽 | 오른쪽 | 변경 | 승/무/패 |", "| --- | --- | --- | --- |"]
    for pair in result.get("paired", []):
        lines.append(f"| {pair['left']} | {pair['right']} | {pair['changed']} | {pair['right_wins']}/{pair['ties']}/{pair['right_losses']} |")
    lines += ["", "## 문항별 원본 답변", ""]
    for row in sorted(result["rows"], key=lambda r: (r["case_id"], r["variant_id"], r["repeat"])):
        lines += [f"### {row['case_id']} / {row['variant_id']} / 반복 {row['repeat']}", "", row["question"], ""]
        if row["status"] != "ok":
            lines += [f"실행 실패: {row['error']['type']}", ""]
            continue
        lines += [row["answer"], "", f"시간: {row['seconds']:.3f}초.", ""]
        judge = row.get("judge", {})
        if judge.get("status") == "ok":
            lines += [json.dumps(judge["scores"], ensure_ascii=False), ""]
    return "\n".join(lines)


def main(argv=None):
    here = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=here)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--dataset", type=Path, default=here / "evaluation/cases.json")
    parser.add_argument("--experiments", type=Path, default=here / "evaluation/model_embedding_experiments.json")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--judge", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    config = json.loads(args.experiments.read_text(encoding="utf-8-sig"))
    dataset = json.loads(args.dataset.read_text(encoding="utf-8-sig"))
    cases, variants = dataset["cases"], variants_for(config)
    if not 1 <= args.workers <= 4 or args.repeats < 1:
        parser.error("workers는 1~4, repeats는 1 이상이어야 합니다.")
    if len({c["id"] for c in cases}) != len(cases) or not cases:
        parser.error("중복 없는 평가 문항이 필요합니다.")
    if any(type(k) is not int or k < 1 for k in config["generation_top_k"] + config["retrieval_top_k"]):
        parser.error("top_k는 양의 정수여야 합니다.")
    if max(config["generation_top_k"]) > max(config["retrieval_top_k"]):
        parser.error("검색 측정 범위가 생성 검색 범위보다 작습니다.")
    print(f"계획: {len(cases)}문항 × {len(variants)}조건 × {args.repeats}회 = {len(cases)*len(variants)*args.repeats}답변. 채점: {args.judge}", flush=True)
    if args.dry_run:
        return 0
    root = args.project_root.resolve()
    sys.path.insert(0, str(root))
    os.environ["LANGSMITH_TRACING"] = os.environ["LANGCHAIN_TRACING_V2"] = "false"
    if args.env_file:
        from dotenv import load_dotenv
        load_dotenv(args.env_file, override=False)
    from openai import OpenAI
    from src.config import load_settings, project_path
    from src.services.runtime import Runtime
    from src.vectorstore.store import _embedding_settings
    from src.rag.graph import build_graph
    settings = load_settings()
    output = (args.output or root / "storage/evaluations" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ_models")).resolve()
    if output.exists() and any(output.iterdir()) and not args.resume:
        raise ValueError("새 출력 폴더 또는 --resume을 사용하세요.")
    output.mkdir(parents=True, exist_ok=True)
    source_index = project_path(settings["paths"]["vector_store"]).resolve()
    snapshot = output / "source_index"
    if not snapshot.exists():
        before = directory_hashes(source_index)
        shutil.copytree(source_index, snapshot)
        if before != directory_hashes(source_index) or before != directory_hashes(snapshot):
            raise ValueError("Source index changed while copying")
        write_json(output / "source_index_hashes.json", before)
    settings["paths"]["vector_store"] = str(snapshot)
    settings["ingestion"] = {"source": "none"}
    context = Runtime(settings=settings)
    build_graph(context=context)
    validate_references(cases, context, output)
    corpus = {"items": export_store(context.stores[0]), "documents": export_store(context.stores[1])}
    corpus_hash = digest(corpus)
    scope = config.get("document_scope", "all")
    if scope not in ("all", "evaluated_items"):
        raise ValueError("Unknown document_scope")
    selected_items = {case["item_id"] for case in cases}
    indexed_records = {key: value for key, value in corpus["documents"].items()
                       if scope == "all" or value["metadata"]["item_id"] in selected_items}
    # All queries use item filters. Limiting the index to evaluated items leaves
    # each query's eligible candidates exactly the same; build costs differ.
    candidate_hashes = {item: digest({key: value for key,value in indexed_records.items()
                                    if value["metadata"]["item_id"] == item}) for item in selected_items}
    signature = digest({"dataset": dataset, "config": config, "corpus": corpus_hash,
                        "source": source_fingerprints(root), "runner": file_digest(__file__),
                        "helpers": file_digest(here / "scripts/compare_evaluations.py"),
                        "local_embeddings": file_digest(here / "scripts/local_evaluation_embeddings.py"),
                        "local_adapters": {name: file_digest(root / name) for name in
                                           ("src/vectorstore/store_bge_m3.py", "src/vectorstore/store_e5_base.py")},
                        "repeats": args.repeats, "judge": args.judge, "rubric": JUDGE_PROMPT})
    result_path = output / "results.json"
    if args.resume and result_path.exists():
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if result["signature"] != signature:
            raise ValueError("평가 코드·조건·문항·원문이 바뀌어 재개할 수 없습니다.")
    else:
        result = {"run_id": output.name, "created_at": datetime.now(timezone.utc).isoformat(),
                  "signature": signature, "dataset": dataset, "config": config, "variants": variants,
                  "source_hashes": source_fingerprints(root), "corpus_sha256": corpus_hash,
                  "runner_sha256": file_digest(__file__), "repeats": args.repeats,
                  "workers": args.workers, "judge_model": config["judge_model"] if args.judge else None,
                  "judge_version": JUDGE_VERSION, "judge_prompt": JUDGE_PROMPT,
                  "scope": "real_graph_nodes_with_frozen_chroma_retrieval",
                  "document_scope": scope, "indexed_document_count": len(indexed_records),
                  "query_candidate_hashes": candidate_hashes,
                  "preflight": {}, "retrieval": [], "embedding_summary": {}, "rows": [],
                  "model_settings": {"reasoning_effort": config["reasoning_effort"], "temperature": None,
                                     "max_tokens": None, "max_retries": 2, "timeout": 60},
                  "packages": {name: importlib.metadata.version(name) for name in
                               ("openai", "langchain-openai", "langchain-core", "langgraph", "chromadb")}}
    write_json(output / "full_corpus.json", corpus)
    names = list(config["chat_models"]) + ([config["judge_model"]] if args.judge else [])
    models = {name: context.model.model_copy(update={"model_name": name,
              "reasoning_effort": config["reasoning_effort"] if name in config["chat_models"] else None}) for name in names}

    def save():
        result["summary"] = summarize(result["rows"], variants, len(cases)*args.repeats, variants[0]["id"])
        result["paired"] = paired_comparisons(result["rows"], variants)
        result["verified_input_groups"] = verify_fair_inputs(result["rows"], variants)
        write_json(result_path, result)
        (output / "report.md").write_text(report(result), encoding="utf-8")

    save()
    for name, model in models.items():
        if result["preflight"].get(name, {}).get("status") == "ok":
            continue
        try:
            from scripts.compare_evaluations import usage_record
            reply = model.invoke([("human", "연결 확인입니다. OK만 답하세요.")])
            result["preflight"][name] = {"status": "ok", **usage_record(reply)}
            print(f"연결 확인: {name} / ok", flush=True)
        except Exception as error:
            result["preflight"][name] = {"status": "error", **safe_error(error)}
            save()
            raise RuntimeError(f"Requested model unavailable: {name}") from None
        save()
    _, base_url, key = _embedding_settings()
    client = OpenAI(api_key=key, base_url=base_url, timeout=60, max_retries=2)
    for model in config["embedding_models"]:
        if model in result["embedding_summary"]:
            continue
        manifest, vectors, queries = prepare_embeddings(client, model, indexed_records, cases, output, digest(indexed_records))
        retrieved, index_seconds = retrieve_all(model, indexed_records, cases, vectors, queries,
                                                output, digest(indexed_records), config["retrieval_top_k"])
        result["retrieval"].extend(retrieved)
        result["embedding_summary"][model] = {"dimension": manifest["dimension"],
            "provider": manifest.get("provider", "openai_api"),
            "document_count": len(indexed_records), "source_document_count": len(corpus["documents"]), "query_count": len(cases),
            "document_vector_bytes": manifest["document_vector_bytes"],
            "document_embedding_seconds": sum(c["seconds"] for c in manifest["document_calls"]),
            "document_embedding_tokens": sum(c["usage"]["total_tokens"] for c in manifest["document_calls"]),
            "query_embedding_tokens": sum(c["usage"]["total_tokens"] for c in manifest["query_calls"]),
            "query_latency_median_seconds": percentile([c["seconds"] for c in manifest["query_calls"]], .5),
            "query_latency_p95_seconds": percentile([c["seconds"] for c in manifest["query_calls"]], .95),
            "index_write_seconds": index_seconds,
            "quality": {str(k): {"count": sum(r["metrics"][str(k)]["recall"] is not None for r in retrieved),
                        **{name: average([r["metrics"][str(k)][name] for r in retrieved])
                           for name in ("recall", "precision", "hit_rate", "rr", "ndcg")}} for k in config["retrieval_top_k"]}}
        save()
        print(f"임베딩·검색 완료: {model} / {manifest['dimension']}차원 / {len(indexed_records)}문서", flush=True)
    lookup = {(r["embedding_model"], r["case_id"]): r for r in result["retrieval"]}
    item_store, items = ItemSnapshotStore(corpus["items"]), context.items
    def trial(case, variant, repeat):
        retrieved = lookup[(variant["embedding_model"], case["id"])]
        document_store = FrozenDocumentStore(case["question"], case["item_id"], retrieved["ranked_ids"], indexed_records)
        local = Runtime(settings=settings, domain=context.domain, items=items,
                        stores=(item_store, document_store), model=models[variant["resolved_model"]])
        row = run_trial(case, variant, repeat, local, models)
        row["embedding_model"] = variant["embedding_model"]
        row["top_k"] = variant["retrieval"]["top_k"]
        return row
    done = {(r["case_id"], r["variant_id"], r["repeat"]) for r in result["rows"]}
    jobs = [(case, variant, repeat) for repeat in range(1, args.repeats + 1)
            for case in cases for variant in variants if (case["id"], variant["id"], repeat) not in done]
    random.Random(config["seed"]).shuffle(jobs)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(trial, *job) for job in jobs]
        for future in as_completed(futures):
            row = future.result()
            result["rows"].append(row)
            save()
            print(f"답변 {len(result['rows'])}/{len(cases)*len(variants)*args.repeats}: {row['case_id']} / {row['variant_id']} / {row['status']}", flush=True)
    if args.judge:
        by_id = {c["id"]: c for c in cases}
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(judge_trial, row, by_id[row["case_id"]], models[config["judge_model"]]): row
                       for row in result["rows"] if row["status"] == "ok" and row.get("judge", {}).get("status") != "ok"}
            for future in as_completed(futures):
                row = futures[future]
                row["judge"] = future.result()
                save()
                print(f"채점: {row['case_id']} / {row['variant_id']} / {row['judge']['status']}", flush=True)
    result["completed_at"] = datetime.now(timezone.utc).isoformat()
    save()
    with (output / "human_review.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["case_id", "variant_id", "repeat", "question", "answer", "reference_answer",
                         "correctness_0_2", "groundedness_0_2", "citation_support_0_2", "abstention_correct", "notes"])
        by_id = {c["id"]: c for c in cases}
        for row in result["rows"]:
            writer.writerow([row["case_id"], row["variant_id"], row["repeat"], row["question"], row.get("answer", ""),
                             by_id[row["case_id"]]["reference_answer"], "", "", "", "", ""])
    print(f"평가 저장: {output}", flush=True)
    return int(any(r["status"] != "ok" or (args.judge and r.get("judge", {}).get("status") != "ok") for r in result["rows"]))


if __name__ == "__main__":
    raise SystemExit(main())
