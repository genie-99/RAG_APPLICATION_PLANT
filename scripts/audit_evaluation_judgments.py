"""Preserve explicit AI-assisted review notes for the recorded pilot's disputed judgments.

This does not overwrite model scores or claim independent human review.
"""
import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--directory", type=Path, default=Path("storage/evaluations/20261023_calibrated"))
args = parser.parse_args()
data = json.loads((args.directory / "results.json").read_text(encoding="utf-8"))
notes = {
    "seasonal_watering": "여름·겨울 핵심 사실을 충족했다고 채점 이유에서 인정하면서, 실제 검색 자료에 있는 1~2주 간격을 추가했다는 이유로 정답성을 감점했다. v2 기준은 근거 있는 추가 설명과 핵심 정답성을 구분한다. 주기의 적용 맥락은 별도 검토할 수 있지만 자료 밖 정보로 단정할 수 없다.",
    "followup_winter": "겨울 물주기의 핵심 사실을 정확하게 포함했다고 인정하면서 온도·습도 등의 부연 때문에 정답성을 감점했다. v2 기준상 관련성·명확성과 정답성을 분리해야 한다. 일부 결과는 이유에서 정답성 2점이라고 서술하면서 실제 점수는 1점이다.",
}
flags = []
for row in data["rows"]:
    if (row["top_k"] == 5 and row["model"] == "gpt-5-mini" and row["case_id"] in notes
            and row["judge"]["scores"]["correctness"] < 2):
        quotes = [e["chunk"]["text"] for e in row["evidence"]
                  if "1-2주" in e["chunk"]["text"] or "1~2주" in e["chunk"]["text"]]
        flags.append({"case_id": row["case_id"], "variant_id": row["variant_id"],
                      "answer": row["answer"], "judge_scores": row["judge"]["scores"],
                      "review_note": notes[row["case_id"]], "supporting_texts": quotes})
audit = {"reviewer": "AI-assisted review; not an independent human or domain expert",
         "status": "quality_ranking_provisional", "scores_overridden": False,
         "scope": "Recorded top_k=5 correctness deductions for seasonal_watering and followup_winter",
         "flagged_count": len(flags), "flags": flags,
         "conclusion": "기준 위반 의심 판정이 남아 정답성 점수만으로 두 생성 모델의 최종 우열을 확정하지 않는다. 사람 검수나 독립 채점 검증이 필요하다."}
(args.directory / "judge_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
lines = ["# 채점 결과 검토", "", audit["conclusion"], "",
         "AI 보조 검토이며 사람·식물 전문가의 검증이 아니다. 원래 점수는 수정하지 않았다.", "",
         f"검토 대상: k=5의 정답성 감점 중 2개 질문 유형, {len(flags)}개 응답. 전체 판정의 신뢰성이 입증되었다는 뜻은 아니다.", ""]
for row in flags:
    lines += [f"## {row['case_id']} / {row['variant_id']}", "", row["answer"], "",
              f"자동 정답성: {row['judge_scores']['correctness']}/2", "",
              "자동 채점 이유: " + row["judge_scores"]["reason"], "",
              "검토 의견: " + row["review_note"], ""]
(args.directory / "judge_audit.md").write_text("\n".join(lines), encoding="utf-8")
report = args.directory / "report.md"
text = report.read_text(encoding="utf-8")
notice = f"**채점 검토:** 정답성과 문체·범위를 혼동한 것으로 보이는 판정 {len(flags)}건이 남아 있습니다. 아래 자동 점수는 잠정 결과입니다. [채점 검토](judge_audit.md)를 함께 읽으세요.\n\n"
if "**채점 검토:**" not in text:
    title, rest = text.split("\n\n", 1)
    report.write_text(title + "\n\n" + notice + rest, encoding="utf-8")
print(json.dumps({"status": audit["status"], "flagged_count": len(flags)}, ensure_ascii=False))
