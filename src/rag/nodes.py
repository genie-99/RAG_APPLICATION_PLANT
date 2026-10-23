"""검색 → 생성 노드. 모델/저장소는 그래프를 만들 때 주입한다."""
import json
from dataclasses import asdict

from src.config import project_path
from src.llm import ModelOutputError, invoke_checked
from src.rag.citations import CitationError, select_cited_evidence
from src.rag.prompts import render_prompt
from src.rag.retrieval import retrieve_evidence
from src.rag.state import RAGState
from src.services.runtime import Runtime, progress_update

UNKNOWN_ANSWER = "제공된 문서에서 확인되지 않습니다."

def load_skill(state):
    path=project_path(
        "skills/beginner-plant-care/SKILL.md"
    )

    instructions = path.read_text(encoding="utf-8-sig")

    return {
        "skill_instructions": instructions
    }

def retrieve(state: RAGState, *, context=None, progress=None) -> dict:
    context = context if context is not None else Runtime()
    progress_update(progress, "선택한 식물의 근거 검색")
    evidence = retrieve_evidence(state["item_id"], state["question"], context.settings, stores=context.stores)
    notices = list(state.get("notices", []))
    if len(evidence) == 1:
        notices.append("외부 문서 근거가 없어 식물 기본 정보만 참고합니다.")
    return {"evidence": evidence, "notices": notices}


def generate(state: RAGState, *, context=None, progress=None, template="answer_generation.txt") -> dict:
    context = context if context is not None else Runtime()
    notices = list(state.get("notices", []))
    evidence = state.get("evidence", [])
    if not evidence:
        return {"answer": UNKNOWN_ANSWER, "cited_evidence": [],
                "notices": notices + ["답변에 사용할 근거가 없습니다."]}
    progress_update(progress, "근거를 바탕으로 답변 생성")
    item = context.item(state["item_id"])
    prompt = render_prompt(
        template, expert_role=context.domain["expert_role"],
        item=json.dumps(asdict(item), ensure_ascii=False),
        question=state["question"], request=state["question"],
        feature_instruction=context.domain.get("feature_instruction", ""),
        skill_instructions=state.get("skill_instructions", ""),
        history=json.dumps(state.get("history", []), ensure_ascii=False),
        evidence=json.dumps([asdict(entry) for entry in evidence], ensure_ascii=False),
    )
    def validate(answer):
        try:
            cited = select_cited_evidence(answer, evidence)
        except CitationError:
            raise ModelOutputError("유효한 번호 하나씩 [근거 1][근거 2] 형식으로 인용하세요. 번호를 한 괄호에 묶지 마세요.") from None
        if not cited and answer != UNKNOWN_ANSWER:
            raise ModelOutputError("근거가 있는 사실에는 [근거 N] 인용이 필요합니다. 확인할 수 없다면 지정된 확인 불가 문장만 출력하세요.")
        return answer, cited

    try:
        answer, cited = invoke_checked(context.model, prompt, validate)
    except ModelOutputError:
        answer, cited = UNKNOWN_ANSWER, []
        notices.append("재시도한 답변도 근거 번호를 검증하지 못해 답변을 보류했습니다.")
    if not cited:
        answer = UNKNOWN_ANSWER
        notices.append("확인 가능한 인용이 없어 답변을 제공하지 못했습니다.")
    return {"answer": answer, "cited_evidence": cited, "notices": notices}
