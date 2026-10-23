"""F2008: [근거 N]을 검증하고 실제로 인용한 근거만 반환한다."""
import re
from src.models import Evidence


class CitationError(ValueError):
    """존재하지 않거나 형식이 잘못된 인용."""


def select_cited_evidence(answer: str, evidence: list[Evidence]) -> list[Evidence]:
    if not isinstance(answer, str):
        raise CitationError("답변은 문자열이어야 합니다.")
    by_number = {entry.number: entry for entry in evidence}
    if len(by_number) != len(evidence) or any(type(n) is not int or n < 1 for n in by_number):
        raise CitationError("근거 번호는 중복되지 않는 양의 정수여야 합니다.")
    cited, seen = [], set()
    for match in re.finditer(r"\[\s*근거\s*([^\]]*)\]", answer):
        token = match.group(1).strip()
        if not re.fullmatch(r"[1-9][0-9]*", token) or int(token) not in by_number:
            raise CitationError("답변에 유효하지 않은 근거 번호가 있습니다.")
        number = int(token)
        if number not in seen:
            cited.append(by_number[number])
            seen.add(number)
    return cited
