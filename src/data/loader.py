"""F2001: JSON 항목 로드, 필수 필드·고유 ID·최소 건수 검증."""
import json
from pathlib import Path

from src.models import DomainItem, SourceRef

#load_items는 json파일에 있는 값을 읽어서 records에 저장해 두는 것
def load_items(path: Path, minimum_items: int = 100) -> list[DomainItem]:
    """data/raw/items.example.json의 계약에 맞게 읽는다. 예시는 실데이터로 세지 않는다."""
    # JSON 파일 읽기
    with path.open("r", encoding="utf-8-sig") as file:
        records = json.load(file)

    if not isinstance(records, list):
        raise ValueError("JSON의 최상위 구조는 배열이어야 합니다.")

    items: list[DomainItem] = []
    seen_ids:set[str] = set()
    # 데이터 형식 검증
    for index, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            raise ValueError(f"{index}번째 항목은 객체여야 합니다.")

        # 현재 식물 JSON의 필드명도 읽을 수 있도록 변환합니다.
        item_id = record.get("item_id", record.get("plant_id"))
        title = record.get("title",record.get("name"))

        if not isinstance(item_id, str) or not item_id.strip():
            raise ValueError(f"{index}번째 항목에 유효한 ID가 없습니다.")

        if not isinstance(title, str) or not title.strip():
            raise ValueError(f"{index}번째 항목에 유효한 이름가 없습니다.")

        item_id = item_id.strip()

        if item_id in  seen_ids:
            raise ValueError("중복된 ID입니다")

        summary = record.get("summary","")
        if not isinstance(summary, str):
            raise ValueError(f"{item_id}: summary는 문자열이어야 합니다.")

        attributes = record.get("attributes", {})
        if not isinstance(attributes, dict):
            raise ValueError(f"{item_id}: attributes는 객체여야 합니다.")

        attributes = attributes.copy()
# 학명과 분류도 검색에 사용할 속성으로 모읍니다.
        for field in ("scientific_name", "category"):
            if field in record:
                attributes[field] = record[field]

        source_data = record.get("source")
        if not isinstance(source_data, dict):
            raise ValueError(f"{item_id}: source 정보가 필요합니다.")

        for field in ("source_type", "title", "uri"):
            value = source_data.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{item_id}: source.{field}가 필요합니다.")

        source = SourceRef(
            source_type=source_data["source_type"],
            title=source_data["title"],
            uri=source_data["uri"],
            page=source_data.get("page"),
        )

        items.append(
            DomainItem(
                item_id=item_id,
                title=title.strip(),
                summary=summary,
                attributes=attributes,
                source=source,
            )
        )
        seen_ids.add(item_id)

    # 3. 필요한 데이터 건수를 확인합니다.
    if len(items) < minimum_items:
        raise ValueError(
            f"최소 {minimum_items}건이 필요합니다. 현재 {len(items)}건입니다."
        )

    return items


# 프로젝트 루트에서 실행: python -m src.data.loader
if __name__ == "__main__":
    project_root = Path(__file__).resolve().parents[2]
    example_path = project_root / "data" / "raw" / "items.example.json"

    # 예시 1건으로 읽기·변환만 확인합니다.
    # 실제 데이터 준비 완료 여부는 기본값인 100건으로 검사합니다.
    plants = load_items(example_path, minimum_items=1)

    for plant in plants:
        print(f"ID: {plant.item_id}")
        print(f"이름: {plant.title}")
        print(f"속성: {plant.attributes}")
        print(f"출처: {plant.source.uri}")
