"""수집한 출처와 이용 조건 확인 위치를 CSV에 기록한다. 인증정보는 저장하지 않는다."""
import csv
from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile

from src.collectors.cache import fingerprint
from src.source_utils import source_location

FIELDS = ["source_id", "source_type", "title", "url_or_path", "license",
          "usage_conditions", "attribution", "accessed_at"]


def record_sources(path: Path, documents) -> None:
    rows = []
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = [{field: row.get(field, "") for field in FIELDS} for row in csv.DictReader(handle)]
    existing = {(row["source_type"], row["url_or_path"]) for row in rows}
    for document in documents:
        source = document.source
        uri = source_location(source.uri)
        identity = (source.source_type, uri)
        if identity in existing:
            continue
        existing.add(identity)
        rows.append({
            "source_id": fingerprint([source.source_type, uri])[:16],
            "source_type": source.source_type, "title": source.title, "url_or_path": uri,
            "license": "원문 라이선스 확인 필요", "usage_conditions": "배포 전 원문 이용 조건 확인",
            "attribution": source.title, "accessed_at": datetime.now(timezone.utc).date().isoformat(),
        })
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                         dir=path.parent, suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
