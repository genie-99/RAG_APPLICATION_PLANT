"""F2001, NF2005: 도메인 설정에 따라 항목 하나를 하나의 검색 텍스트로 구성."""

from src.models import DomainItem


FIELD_LABELS = {
    "title": "식물명",
    "summary": "설명",
    "scientific_name": "학명",
    "category": "분류",
    "light": "광량",
    "watering": "물주기",
    "temperature": "적정 온도",
    "humidity": "습도",
    "toxicity": "반려동물 독성",
}

# 임베딩을 위한 JSON -> text
def _format_value(value: object) -> str:
    """값을 문자열로 바꾸고, 확인되지 않은 값은 정보 없음으로 표시한다."""
    if value is None:
        return "정보 없음"

    text = str(value).strip()
    return text if text else "정보 없음"


def build_item_text(item: DomainItem, domain_config: dict) -> str:
    """title, summary, 도메인 속성을 설정 순서대로 포함한다. 항목은 추가 청킹하지 않는다."""
    fields = domain_config.get(
        "item_text_fields",
        ["title", "summary", "attributes"],
    )

    lines: list[str] = []

    for field in fields:
        if field == "attributes":
            # 광량, 물주기, 학명 등의 속성을 한 줄씩 추가한다.
            for name, value in item.attributes.items():
                label = FIELD_LABELS.get(name, name)
                lines.append(f"{label}: {_format_value(value)}")

        elif field in ("title", "summary"):
            value = getattr(item, field)

            # 설명이 없는 항목은 설명 줄을 생략한다.
            if field == "summary" and not value.strip():
                continue

            label = FIELD_LABELS[field]
            lines.append(f"{label}: {_format_value(value)}")

        else:
            raise ValueError(f"지원하지 않는 텍스트 필드입니다: {field}")

    return "\n".join(lines)


if __name__ == "__main__":
    from src.config import load_domain, project_path
    from src.data.loader import load_items

    items = load_items(project_path("data/raw/items.json"))
    domain_config = load_domain()

    texts = [build_item_text(item, domain_config) for item in items]

    print(f"변환한 식물 수: {len(texts)}")
    print(texts[0])
