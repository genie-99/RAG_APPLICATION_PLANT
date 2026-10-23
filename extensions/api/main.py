"""F2013: Streamlit과 같은 서비스를 사용하는 로컬 FastAPI 서버."""
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.services.chat import answer_question
from src.services.discovery import discover_items
from src.services.domain_feature import run_domain_feature
from src.services.errors import public_error
from src.services.runtime import Runtime
from src.source_utils import source_location
from src.vectorstore.indexing import index_items


class HistoryMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(max_length=20000)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str = Field(min_length=1, max_length=200)
    question: str = Field(min_length=1, max_length=6000)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=100)


class DiscoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conditions: str = Field(min_length=1, max_length=6000)


class FeatureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str = Field(min_length=1, max_length=200)
    request: str = Field(min_length=1, max_length=6000)


def public_response(response):
    return {
        "answer": response.answer, "notices": response.notices,
        "cited_evidence": [{
            "number": entry.number, "title": entry.chunk.source.title,
            "source_type": entry.chunk.source.source_type,
            "uri": source_location(entry.chunk.source.uri),
            "page": entry.chunk.source.page, "text": entry.chunk.text,
        } for entry in response.cited_evidence],
    }


def create_app(context=None):
    from fastapi import FastAPI, HTTPException
    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import FileResponse, JSONResponse
    from fastapi.staticfiles import StaticFiles

    app = FastAPI(title="식물 지식 도우미")
    app.state.runtime = context if context is not None else Runtime()

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        return JSONResponse(status_code=422, content={"detail": "요청의 입력 형식과 길이를 확인하세요."})

    def execute(action):
        try:
            return action()
        except Exception as error:
            status = 404 if isinstance(error, LookupError) else 400 if isinstance(error, ValueError) else 503
            raise HTTPException(status_code=status, detail=public_error(error)) from None

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/items")
    def items():
        def action():
            values = []
            for item in app.state.runtime.items:
                value = asdict(item)
                value["source"]["uri"] = source_location(value["source"]["uri"])
                values.append(value)
            return {"items": values, "feature_name": app.state.runtime.domain["feature_name"],
                    "disclaimer": app.state.runtime.domain.get("disclaimer", "")}
        return execute(action)

    @app.post("/chat")
    def chat(body: ChatRequest):
        return execute(lambda: public_response(answer_question(
            body.item_id, body.question, [message.model_dump() for message in body.history],
            context=app.state.runtime)))

    @app.post("/discover")
    def discover(body: DiscoveryRequest):
        def action():
            matches = discover_items(body.conditions, context=app.state.runtime)
            return {"items": [{"item_id": item.item_id, "title": item.title,
                               "attributes": item.attributes} for item in matches]}
        return execute(action)

    @app.post("/feature")
    def feature(body: FeatureRequest):
        return execute(lambda: public_response(run_domain_feature(
            body.item_id, body.request, context=app.state.runtime)))

    @app.post("/prepare")
    def prepare():
        def action():
            runtime = app.state.runtime
            with runtime.lock:
                count = index_items(runtime.items, runtime.stores[0], runtime.domain)
            return {"indexed_items": count}
        return execute(action)

    frontend = Path(__file__).resolve().parents[1] / "frontend"
    app.mount("/static", StaticFiles(directory=frontend), name="static")

    @app.get("/", include_in_schema=False)
    def homepage():
        return FileResponse(frontend / "index.html")

    return app
