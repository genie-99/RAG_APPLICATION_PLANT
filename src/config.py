"""설정과 프로젝트 기준 경로. API 키는 .env 또는 환경변수에서만 읽는다."""

import json
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def project_path(relative_path: str) -> Path:
    """실행 위치와 무관하게 프로젝트 기준 경로를 반환한다."""
    return PROJECT_ROOT / relative_path


def load_settings() -> dict:
    return json.loads(project_path("config/settings.json").read_text(encoding="utf-8-sig"))


def load_domain() -> dict:
    path = project_path(load_settings()["domain_file"])
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_environment() -> None:
    """클라이언트 생성 전에 호출한다. 기존 환경변수는 덮어쓰지 않는다."""
    from dotenv import load_dotenv

    load_dotenv(project_path(".env"), override=False)
