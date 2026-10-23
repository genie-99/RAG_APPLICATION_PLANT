"""F2011: 의미 검색으로 후보를 찾고 실제 속성으로 조건을 재검증한다."""
from dataclasses import asdict
import json
import math

from src.llm import ModelOutputError, invoke_checked, parse_json, selected_ids
from src.rag.prompts import render_prompt
from src.services.runtime import Runtime, validate_question


def matches_constraints(item, constraints):
    """모르는 값(None/빈 값)은 어떤 조건도 충족했다고 판단하지 않는다."""
    for condition in constraints:
        field, operator, expected = condition["field"], condition["operator"], condition["value"]
        actual = getattr(item, field) if field in ("title", "summary") else item.attributes.get(field)
        if actual is None or actual == "" or actual == [] or actual == {}:
            return False
        if operator == "eq":
            if type(actual) is not type(expected) or actual != expected:
                return False
        elif operator == "contains":
            if not isinstance(actual, str) or expected.casefold() not in actual.casefold():
                return False
        elif operator in ("gte", "lte"):
            if type(actual) not in (int, float) or not math.isfinite(actual):
                return False
            if (operator == "gte" and actual < expected) or (operator == "lte" and actual > expected):
                return False
    return True


def discover_items(conditions: str, *, context=None):
    context = context if context is not None else Runtime()
    conditions = validate_question(conditions)
    documents = context.stores[0].similarity_search(conditions, k=min(30, len(context.items)))
    candidate_ids = {doc.metadata.get("item_id") for doc in documents}
    candidates = [item for item in context.items if item.item_id in candidate_ids]
    if not candidates:
        return []
    prompt = render_prompt("condition_filter.txt", expert_role=context.domain["expert_role"],
                           conditions=conditions,
                           candidates=json.dumps([asdict(item) for item in candidates], ensure_ascii=False))
    return invoke_checked(context.model, prompt,
                          lambda output: _filter_candidates(parse_json(output), candidates))


def _filter_candidates(result, candidates):
    ids = selected_ids(result, "item_ids", {item.item_id for item in candidates})
    constraints = result.get("constraints")
    if not isinstance(constraints, list) or not constraints:
        if not ids and constraints == []:
            return []
        raise ModelOutputError("조건을 실제 속성으로 검증할 수 없어 탐색 결과를 보류했습니다.")
    fields = {"title", "summary"} | {key for item in candidates for key in item.attributes}
    for condition in constraints:
        if not isinstance(condition, dict):
            raise ModelOutputError("조건 검증 형식이 올바르지 않습니다.")
        field, operator, value = condition.get("field"), condition.get("operator"), condition.get("value")
        if not isinstance(field, str) or field not in fields or operator not in ("eq", "contains", "gte", "lte"):
            raise ModelOutputError("지원하지 않는 속성 또는 비교 연산입니다.")
        if value is None or (operator == "contains" and (not isinstance(value, str) or not value.strip())):
            raise ModelOutputError("검증할 조건 값이 필요합니다.")
        if operator in ("gte", "lte") and (type(value) not in (int, float) or not math.isfinite(value)):
            raise ModelOutputError("범위 조건에는 유한한 숫자가 필요합니다.")
    by_id = {item.item_id: item for item in candidates}
    return [by_id[key] for key in ids if matches_constraints(by_id[key], constraints)]
