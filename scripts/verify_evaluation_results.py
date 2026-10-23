"""Offline audit of completed runs, source candidates, metrics, vectors and prompts."""
import argparse
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.compare_evaluations import digest, file_digest
from scripts.evaluate_model_embeddings import export_store, ranking_metrics, verify_fair_inputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result-root", type=Path, default=Path("storage/evaluations"))
    args = parser.parse_args()
    root = args.result_root.resolve()
    final = json.loads((root / "20261023_calibrated/results.json").read_text(encoding="utf-8"))
    planned = len(final["dataset"]["cases"])*len(final["variants"])*final["repeats"]
    assert "completed_at" in final and len(final["rows"]) == planned
    assert all(r["status"] == "ok" and r["judge"]["status"] == "ok" for r in final["rows"])
    assert len(final["calibration"]) == 4 and all(c["passed"] for c in final["calibration"])
    cases = {case["id"]: case for case in final["dataset"]["cases"]}
    for row in final["rows"]:
        assert row["model_calls"]
        for call in row["model_calls"]:
            returned = call["returned_model"]
            assert returned == row["model"] or returned.startswith(row["model"] + "-")
    groups = verify_fair_inputs(final["rows"], final["variants"])
    import chromadb
    from chromadb.config import Settings
    verified_candidates, indexes = {}, []
    for source in final["sources"]:
        folder = root / source["run_id"]
        assert file_digest(folder / "results.json") == source["sha256"]
        raw = json.loads((folder / "results.json").read_text(encoding="utf-8"))
        corpus = json.loads((folder / "full_corpus.json").read_text(encoding="utf-8"))
        assert digest(corpus) == final["corpus_sha256"]
        for model in raw["embedding_summary"]:
            model_folder = folder / "embeddings" / model
            manifest = json.loads((model_folder / "manifest.json").read_text(encoding="utf-8"))
            assert manifest["completed"]
            assert file_digest(model_folder / "vectors.npz") == manifest["vectors_sha256"]
            client = chromadb.PersistentClient(path=str(model_folder / "index"), settings=Settings(anonymized_telemetry=False))
            collection = client.get_collection("evaluation_documents", embedding_function=None)
            indexed = export_store(collection)
            assert set(indexed) == set(manifest["document_ids"])
            assert collection.metadata["embedding_model"] == model
            for case in cases.values():
                eligible = {k:v for k,v in corpus["documents"].items() if v["metadata"]["item_id"] == case["item_id"]}
                actual = {k:v for k,v in indexed.items() if v["metadata"]["item_id"] == case["item_id"]}
                assert digest(eligible) == digest(actual)
                verified_candidates[case["item_id"]] = digest(actual)
            indexes.append({"model": model, "indexed_documents": len(indexed), "dimension": manifest["dimension"]})
        for retrieval in raw["retrieval"]:
            for k, metrics in retrieval["metrics"].items():
                expected = ranking_metrics(retrieval["ranked_ids"], cases[retrieval["case_id"]]["relevant_external_ids"], int(k))
                assert metrics == expected
    audit = {"status": "passed", "answers": planned, "successful_judgments": planned,
             "calibration_examples": 4, "identical_model_input_groups": groups,
             "indexes": indexes, "identical_query_candidate_sha256": verified_candidates,
             "checks": ["source_corpus_hashes", "saved_vectors_hashes", "requested_model_identity",
                        "same_candidates_per_item", "ranking_metric_recalculation", "same_prompts_per_model_pair"]}
    (root / "20261023_calibrated/verification.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(audit, ensure_ascii=False))


if __name__ == "__main__":
    main()
