"""Ranking denominators, frozen evidence isolation and fair model comparisons."""
import math
import unittest

from scripts.evaluate_model_embeddings import (
    FrozenDocumentStore, ItemSnapshotStore, paired_comparisons, ranking_metrics, verify_fair_inputs,
)
from scripts.local_evaluation_embeddings import check_lengths


class RankingMetricTests(unittest.TestCase):
    def test_local_model_limit_includes_prefix_and_never_silently_truncates(self):
        check_lengths({"fits": 512}, 512)
        with self.assertRaises(ValueError):
            check_lengths({"fits": 512, "over": 513}, 512)

    def test_two_required_documents_with_one_found(self):
        score = ranking_metrics(["irrelevant", "a", "b"], ["a", "b"], 2)
        self.assertEqual(score["recall"], .5)
        self.assertEqual(score["precision"], .5)
        self.assertEqual(score["hit_rate"], 1)
        self.assertEqual(score["rr"], .5)
        self.assertAlmostEqual(score["ndcg"], (1/math.log2(3))/(1+1/math.log2(3)))

    def test_fewer_than_k_candidates_use_actual_count_for_precision(self):
        score = ranking_metrics(["a", "b"], ["b"], 5)
        self.assertEqual(score["precision"], .5)
        self.assertEqual(score["recall"], 1)

    def test_absent_gold_is_not_perfect_and_empty_results_have_zero_recall(self):
        self.assertTrue(all(v is None for v in ranking_metrics(["a"], [], 1).values()))
        empty = ranking_metrics([], ["a"], 1)
        self.assertEqual(empty["recall"], 0)
        self.assertEqual(empty["ndcg"], 0)
        self.assertIsNone(empty["precision"])

    def test_duplicate_results_cannot_inflate_hits(self):
        with self.assertRaises(ValueError):
            ranking_metrics(["a", "a"], ["a"], 2)


class FrozenEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.records = {"a": {"text": "first", "metadata": {"item_id": "plant"}},
                        "b": {"text": "second", "metadata": {"item_id": "plant"}}}

    def test_order_and_top_k_are_preserved_without_mutating_snapshot(self):
        store = FrozenDocumentStore("question", "plant", ["b", "a"], self.records)
        docs = store.similarity_search("question", k=1, filter={"item_id": "plant"})
        self.assertEqual([doc.page_content for doc in docs], ["second"])
        docs[0].metadata["item_id"] = "changed"
        self.assertEqual(self.records["b"]["metadata"]["item_id"], "plant")

    def test_query_or_scope_change_cannot_reuse_wrong_evidence(self):
        store = FrozenDocumentStore("question", "plant", ["a"], self.records)
        for query, item in (("changed", "plant"), ("question", "other")):
            with self.assertRaises(ValueError):
                store.similarity_search(query, k=1, filter={"item_id": item})
        self.records["a"]["metadata"]["item_id"] = "other"
        with self.assertRaises(ValueError):
            store.similarity_search("question", k=1, filter={"item_id": "plant"})

    def test_exact_item_fetch_does_not_introduce_similarity_search(self):
        data = ItemSnapshotStore(self.records).get(ids=["b"], include=["documents", "metadatas"])
        self.assertEqual(data["ids"], ["b"])
        self.assertEqual(data["documents"], ["second"])


class FairComparisonTests(unittest.TestCase):
    def variants(self):
        return [{"id": key, "model": key, "embedding_model": "same", "retrieval": {"top_k": 1}}
                for key in ("mini", "sol")]

    def row(self, variant, prompt="identical", score=2):
        return {"case_id": "case", "repeat": 1, "variant_id": variant, "status": "ok",
                "evidence": [{"text": "same evidence"}], "skill_sha256": "same skill",
                "model_calls": [{"prompt_sha256": prompt}],
                "judge": {"status": "ok", "scores": {"correctness": score}}}

    def test_different_prompt_cannot_be_reported_as_fair_model_comparison(self):
        rows = [self.row("mini"), self.row("sol")]
        self.assertEqual(verify_fair_inputs(rows, self.variants()), 1)
        rows[1]["model_calls"][0]["prompt_sha256"] = "changed"
        with self.assertRaises(ValueError):
            verify_fair_inputs(rows, self.variants())

    def test_pairwise_uses_same_case_and_repeat_and_excludes_judge_errors(self):
        rows = [self.row("mini", score=1), self.row("sol", score=2)]
        self.assertEqual(paired_comparisons(rows, self.variants())[0]["right_wins"], 1)
        rows[1]["repeat"] = 2
        pair = paired_comparisons(rows, self.variants())[0]
        self.assertEqual(pair["right_wins"] + pair["right_losses"] + pair["ties"], 0)


if __name__ == "__main__":
    unittest.main()
