"""서비스 공통 자원. 모델/DB는 필요할 때 준비하고 대화 기록은 보관하지 않는다."""
from __future__ import annotations

import json
from threading import RLock

from src.config import load_settings, project_path
from src.data.loader import load_items
from src.llm import create_chat_model


class Runtime:
    def __init__(self, *, settings=None, domain=None, items=None, stores=None, model=None, collector=None):
        self.settings = settings if settings is not None else load_settings()
        self.domain = domain if domain is not None else json.loads(
            project_path(self.settings["domain_file"]).read_text(encoding="utf-8-sig"))
        self._items, self._stores, self._model = items, stores, model
        self.collector = collector
        self.keyword_cache = {}
        self.lock = RLock()

    @property
    def backend(self):
        value = self.settings.get("embedding_backend", "api")
        if value not in ("api", "bge-m3", "e5-base"):
            raise ValueError("embedding_backend는 api, bge-m3, e5-base 중 하나여야 합니다.")
        return value

    @property
    def items(self):
        with self.lock:
            if self._items is None:
                self._items = load_items(project_path(self.settings["paths"]["items"]),
                                         minimum_items=self.domain.get("minimum_items", 100))
            return self._items

    def item(self, item_id):
        for item in self.items:
            if item.item_id == item_id:
                return item
        raise LookupError("선택한 식물을 찾을 수 없습니다. 항목 목록을 다시 확인하세요.")

    @property
    def stores(self):
        with self.lock:
            if self._stores is None:
                if self.backend == "bge-m3":
                    from src.vectorstore.store_bge_m3 import create_stores
                elif self.backend == "e5-base":
                    from src.vectorstore.store_e5_base import create_stores
                else:
                    from src.vectorstore.store import create_stores
                self._stores = create_stores(self.settings)
            return self._stores

    @property
    def model(self):
        with self.lock:
            if self._model is None:
                self._model = create_chat_model()
            return self._model


def validate_question(question: str) -> str:
    if not isinstance(question, str) or not question.strip() or len(question) > 6000:
        raise ValueError("질문은 공백을 제외해 1자 이상, 전체 6000자 이하로 입력하세요.")
    return question.strip()


def validate_history(history) -> list[dict[str, str]]:
    if not isinstance(history, list):
        raise ValueError("대화 기록은 목록이어야 합니다.")
    for message in history:
        if (not isinstance(message, dict) or message.get("role") not in ("user", "assistant")
                or not isinstance(message.get("content"), str) or len(message["content"]) > 20000):
            raise ValueError("대화 기록의 역할 또는 내용이 올바르지 않습니다.")
    return [{"role": m["role"], "content": m["content"]} for m in history[-20:]]


def progress_update(callback, message):
    if callback is not None:
        callback(message)
