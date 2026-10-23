"""Metric denominators, label isolation, and the real skill-to-prompt connection."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.compare_evaluations import (
    build_trial_graph, graph_input, lexical_metrics, summarize, usage_total, validate_judgment,
)


class EvaluationMetricTests(unittest.TestCase):
    def setUp(self):
        self.case = {"id": "case", "item_id": "plant-1", "question": "질문",
                     "answerable": True, "reference_answer": "정답 누출 금지",
                     "source_quotes": [], "relevant_external_ids": ["external-1", "external-2"],
                     "fact_patterns": ["정답"], "history": []}

    def test_reference_answers_never_enter_graph_input(self):
        value = graph_input(self.case)
        self.assertEqual(set(value), {"item_id", "question", "history", "notices"})
        value["history"].append({"role": "user", "content": "changed"})
        self.assertEqual(self.case["history"], [])

    def test_no_retrieved_documents_is_zero_recall_not_zero_denominator_precision(self):
        score = lexical_metrics(self.case, "정답", [])
        self.assertEqual(score["external_recall"], 0)
        self.assertIsNone(score["external_precision"])

    def test_metadata_is_not_counted_as_retrieved_external_evidence(self):
        evidence = [{"chunk": {"chunk_id": "plant-1", "item_id": "plant-1",
                                "source": {"source_type": "item_metadata"}}},
                    {"chunk": {"chunk_id": "external-2", "item_id": "plant-1",
                                "source": {"source_type": "pdf"}}}]
        score = lexical_metrics(self.case, "정답", evidence)
        self.assertEqual(score["external_count"], 1)
        self.assertEqual(score["external_recall"], .5)
        self.assertEqual(score["external_precision"], 1)
        self.assertEqual(score["external_reciprocal_rank"], 1)

    def test_unanswerable_without_gold_does_not_inflate_recall(self):
        self.case["relevant_external_ids"] = []
        self.assertIsNone(lexical_metrics(self.case, "", [])["external_recall"])

    def test_missing_usage_is_unknown_not_zero_cost(self):
        self.assertIsNone(usage_total([], "total_tokens"))
        self.assertIsNone(usage_total([{"total_tokens": 5}, {}], "total_tokens"))
        self.assertEqual(usage_total([{"total_tokens": 5}, {"total_tokens": 3}], "total_tokens"), 8)

    def test_judge_rejects_boolean_scores_and_inappropriate_abstention(self):
        scores = {"correctness": 2, "groundedness": 2, "relevance": 2, "clarity": 2,
                  "citation_support": None, "abstention_correct": None, "reason": "이유"}
        self.assertEqual(validate_judgment(scores, self.case), scores)
        bad = deepcopy(scores)
        bad["correctness"] = True
        with self.assertRaises(ValueError):
            validate_judgment(bad, self.case)
        self.case["answerable"] = False
        with self.assertRaises(ValueError):
            validate_judgment(scores, self.case)

    def test_failures_keep_denominator_and_do_not_become_quality_zero(self):
        variant = {"id": "baseline", "label": "기준", "resolved_model": "test"}
        row = {"variant_id": "baseline", "case_id": "case", "repeat": 1,
               "status": "error", "error": {"type": "ModelError"}}
        summary = summarize([row], [variant], 2, "baseline")["baseline"]
        self.assertEqual(summary["planned"], 2)
        self.assertEqual(summary["success_rate"], 0)
        self.assertEqual(summary["judge_count"], 0)
        self.assertIsNone(summary["judge_means_0_to_2"]["correctness"])


class SkillGraphTests(unittest.TestCase):
    def test_actual_service_graph_passes_skill_text_to_model(self):
        from app_fixtures import ITEM, runtime
        from src.config import project_path
        from src.rag.graph import build_graph
        with TemporaryDirectory() as directory:
            context = runtime(Path(directory), ["간접광입니다. [근거 1]"])
            state = build_graph(context=context).invoke({"item_id": ITEM.item_id, "question": "빛은?", "history": [], "notices": []})
            skill = project_path("skills/beginner-plant-care/SKILL.md").read_text(encoding="utf-8-sig")
            self.assertEqual(state["skill_instructions"], skill)
            self.assertIn(skill, context.model.invoke.call_args.args[0][1][1])
            self.assertEqual(state["answer"], "간접광입니다. [근거 1]")

    def test_skill_off_keeps_real_retrieval_and_generation_but_omits_instruction(self):
        from app_fixtures import ITEM, runtime
        from src.config import project_path
        with TemporaryDirectory() as directory:
            context = runtime(Path(directory), ["간접광입니다. [근거 1]"])
            timings = {}
            graph = build_trial_graph(context, False, timings)
            state = graph.invoke({"item_id": ITEM.item_id, "question": "빛은?", "history": [], "notices": []})
            skill = project_path("skills/beginner-plant-care/SKILL.md").read_text(encoding="utf-8-sig")
            self.assertNotIn(skill, context.model.invoke.call_args.args[0][1][1])
            self.assertNotIn("skill_instructions", state)
            self.assertEqual(set(timings), {"retrieve", "generate"})
            self.assertEqual(len(state["evidence"]), 1)


if __name__ == "__main__":
    unittest.main()
