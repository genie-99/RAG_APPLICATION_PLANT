"""API를 호출하거나 모델을 다운로드하지 않는 로컬 실행 준비 진단."""
import importlib.util
import json
import os
from pathlib import Path

from src.config import load_environment, load_settings, project_path
from src.services.runtime import Runtime


def main():
    load_environment()
    settings = load_settings()
    modules = ("streamlit", "langgraph", "langchain_chroma", "langchain_openai", "fastapi", "uvicorn")
    report = {
        "dependencies": {name: importlib.util.find_spec(name) is not None for name in modules},
        "chat_model_configured": bool(os.getenv("CHAT_MODEL", "").strip()),
        "chat_model": os.getenv("CHAT_MODEL", "").strip(),
        "gms_key_configured": bool(os.getenv("gms_key", "").strip()),
        "openai_key_configured": bool(os.getenv("OPENAI_API_KEY", "").strip()),
        "http_user_agent_configured": bool(os.getenv("HTTP_USER_AGENT", "").strip()),
        "embedding_backend": settings.get("embedding_backend", "api"),
    }
    context = Runtime(settings=settings)
    try:
        items = context.items
        report["item_count"] = len(items)
        report["first_item_id"] = items[0].item_id if items else None
    except Exception as error:
        report["item_load_error"] = type(error).__name__
    directory = project_path(settings["paths"]["vector_store"])
    if (directory / "chroma.sqlite3").is_file():
        import chromadb
        from chromadb.config import Settings
        client = chromadb.PersistentClient(path=str(directory), settings=Settings(anonymized_telemetry=False))
        report["collections"] = [{
            "name": collection.name, "count": collection.count(),
            "embedding_model": (collection.metadata or {}).get("embedding_model"),
        } for collection in client.list_collections()]
    else:
        report["collections"] = []
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
