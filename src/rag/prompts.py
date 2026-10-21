"""외부 txt 프롬프트 로딩. 중괄호 JSON 예시와 충돌하지 않도록 $변수를 사용한다."""

from string import Template

from src.config import project_path


def render_prompt(name: str, **values: str) -> str:
    """name은 코드가 지정하는 파일명이다. 사용자 입력을 파일명으로 사용하지 않는다."""
    path = project_path("prompts") / name
    return Template(path.read_text(encoding="utf-8-sig")).substitute(values)
