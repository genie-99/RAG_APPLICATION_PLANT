"""F2010: 선택한 식물의 환경에 맞는 근거 기반 관리 가이드."""
from src.services.chat import answer_question
from src.services.runtime import Runtime, validate_question


def run_domain_feature(item_id: str, request: str, *, context=None, progress=None):
    context = context if context is not None else Runtime()
    request = validate_question(request)
    if not context.domain.get("feature_instruction", "").strip():
        raise ValueError("도메인 설정에 식물 관리 가이드의 지시문이 필요합니다.")
    return answer_question(item_id, request, [], context=context, progress=progress,
                           template="domain_feature.txt")
