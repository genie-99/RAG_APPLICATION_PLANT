"""Download pinned Hugging Face models and measure local CUDA embeddings."""
from __future__ import annotations

import argparse
import gc
import importlib
import importlib.metadata
import json
from pathlib import Path
import sys
from time import perf_counter

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.compare_evaluations import digest, file_digest, write_json

LOCAL_MODULES = {"BAAI/bge-m3": "src.vectorstore.store_bge_m3",
                 "intfloat/multilingual-e5-base": "src.vectorstore.store_e5_base"}


def check_lengths(counts, limit):
    overflow = {key: count for key, count in counts.items() if count > limit}
    if overflow:
        raise ValueError(f"{len(overflow)} inputs exceed {limit} tokens; no truncation is allowed")


def prepare_local_embeddings(model, records, cases, output, corpus_hash):
    import numpy as np
    import torch
    module = importlib.import_module(LOCAL_MODULES[model])
    folder = output / "embeddings" / model
    folder.mkdir(parents=True, exist_ok=True)
    signature = digest({"model": model, "revision": module.MODEL_REVISION, "corpus": corpus_hash,
                        "queries": [{"id": c["id"], "question": c["question"]} for c in cases],
                        "runner": file_digest(__file__), "adapter": file_digest(module.__file__)})
    manifest_path, vectors_path = folder / "manifest.json", folder / "vectors.npz"
    if manifest_path.exists():
        saved = json.loads(manifest_path.read_text(encoding="utf-8"))
        if saved["signature"] != signature:
            raise ValueError("Local model revision, settings or corpus changed")
        if saved.get("completed"):
            if file_digest(vectors_path) != saved["vectors_sha256"]:
                raise ValueError("Local vector cache was modified")
            with np.load(vectors_path, allow_pickle=False) as arrays:
                return saved, arrays["documents"], arrays["queries"]
    if not torch.cuda.is_available():
        raise RuntimeError("The project's local embedding adapters require CUDA")
    saved = {"signature": signature, "model": model, "provider": "huggingface_local",
             "revision": module.MODEL_REVISION, "corpus_sha256": corpus_hash,
             "document_ids": list(records), "query_ids": [c["id"] for c in cases],
             "document_calls": [], "query_calls": [], "completed": False,
             "device": torch.cuda.get_device_name(0), "cuda": torch.version.cuda,
             "token_usage_source": "local_tokenizer_not_billable_api_usage",
             "packages": {name: importlib.metadata.version(name) for name in
                          ("torch", "sentence-transformers", "transformers", "langchain-huggingface")}}
    write_json(manifest_path, saved)
    started = perf_counter()
    embeddings = module.create_embeddings(batch_size=8)
    saved["download_and_load_seconds"] = perf_counter() - started
    tokenizer = embeddings._client.tokenizer
    document_prefix = getattr(module, "DOCUMENT_PREFIX", "")
    query_prefix = getattr(module, "QUERY_PREFIX", "")
    def count(text, prefix):
        return len(tokenizer.encode(prefix + text.replace("\n", " "), add_special_tokens=True, truncation=False))
    document_counts = {key: count(row["text"], document_prefix) for key, row in records.items()}
    query_counts = {case["id"]: count(case["question"], query_prefix) for case in cases}
    saved["input_audit"] = {"max_tokens": module.MAX_INPUT_TOKENS,
                            "document_token_counts": document_counts, "query_token_counts": query_counts,
                            "document_prefix": document_prefix, "query_prefix": query_prefix,
                            "truncate": False}
    saved["model_dtype"] = str(next(embeddings._client.parameters()).dtype)
    write_json(manifest_path, saved)
    check_lengths(document_counts, module.MAX_INPUT_TOKENS)
    check_lengths(query_counts, module.MAX_INPUT_TOKENS)
    # Explicit warm-up is excluded from query latency, but its time is preserved.
    started = perf_counter()
    embeddings.embed_query("식물 관리")
    torch.cuda.synchronize()
    saved["warmup_seconds"] = perf_counter() - started
    torch.cuda.reset_peak_memory_stats()
    started = perf_counter()
    vectors = embeddings.embed_documents([row["text"] for row in records.values()])
    torch.cuda.synchronize()
    saved["document_calls"].append({"seconds": perf_counter() - started,
        "input_count": len(records), "returned_model": model,
        "usage": {"total_tokens": sum(document_counts.values())}})
    queries = []
    for case in cases:
        started = perf_counter()
        queries.append(embeddings.embed_query(case["question"]))
        torch.cuda.synchronize()
        saved["query_calls"].append({"case_id": case["id"], "seconds": perf_counter() - started,
                                    "input_count": 1, "returned_model": model,
                                    "usage": {"total_tokens": query_counts[case["id"]]}})
    vectors, queries = np.asarray(vectors, dtype=np.float32), np.asarray(queries, dtype=np.float32)
    if vectors.shape != (len(records), module.EMBEDDING_DIMENSION) or queries.shape != (len(cases), module.EMBEDDING_DIMENSION):
        raise ValueError("Unexpected local embedding dimensions")
    if not np.isfinite(vectors).all() or not np.isfinite(queries).all():
        raise ValueError("Local embedding contains non-finite values")
    if not np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=.01):
        raise ValueError("Local document embeddings are not normalized")
    np.savez_compressed(vectors_path, documents=vectors, queries=queries)
    saved.update(completed=True, dimension=module.EMBEDDING_DIMENSION,
                 document_vector_bytes=vectors.nbytes, query_vector_bytes=queries.nbytes,
                 gpu_peak_allocated_bytes=torch.cuda.max_memory_allocated(),
                 vectors_sha256=file_digest(vectors_path))
    write_json(manifest_path, saved)
    del embeddings
    gc.collect()
    torch.cuda.empty_cache()
    return saved, vectors, queries


def main():
    here = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=here)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, default=here / "evaluation/cases.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--models", nargs="+", choices=list(LOCAL_MODULES), default=list(LOCAL_MODULES))
    args = parser.parse_args()
    sys.path.insert(0, str(args.project_root.resolve()))
    corpus = json.loads(args.corpus.read_text(encoding="utf-8"))
    cases = json.loads(args.dataset.read_text(encoding="utf-8-sig"))["cases"]
    for model in args.models:
        print(f"Hugging Face 다운로드·로컬 GPU 임베딩: {model}", flush=True)
        saved, _, _ = prepare_local_embeddings(model, corpus["documents"], cases, args.output.resolve(), digest(corpus))
        print(f"완료: {model} / {saved['dimension']}차원 / {len(corpus['documents'])}문서", flush=True)


if __name__ == "__main__":
    main()
