"""외부 API 없이 서비스 전체 흐름을 검증하는 테스트 자원."""
from types import SimpleNamespace
from unittest.mock import Mock
from src.models import DomainItem, SourceRef
from src.services.runtime import Runtime
from src.vectorstore.indexing import index_items
from test_indexing import MemoryStore

ITEM = DomainItem("plant-1", "스킨답서스", "실내 식물",
                  {"light": "간접광", "toxicity": False}, SourceRef("item_metadata", "식물 목록", "items.json"))


class SearchStore(MemoryStore):
    def __init__(self):
        super().__init__()
        self._collection = SimpleNamespace(id="collection-1", metadata={"embedding_model": "offline"})
        self.search_calls = []

    def get(self, ids=None, where=None, include=None):
        if where and "$and" not in where:
            where = {"$and": [{key: value} for key, value in where.items()]}
        return super().get(ids=ids, where=where, include=include)

    def similarity_search(self, query, k=5, filter=None, **kwargs):
        self.search_calls.append((query, k, filter))
        values = self.get(where=filter)
        return [SimpleNamespace(page_content=text, metadata=metadata)
                for text, metadata in zip(values["documents"], values["metadatas"])][:k]

    max_marginal_relevance_search = similarity_search


def runtime(directory, responses=(), *, source="none", items=None, collector=None):
    items = items if items is not None else [ITEM]
    stores = (SearchStore(), SearchStore())
    domain = {"expert_role": "식물 전문가", "feature_instruction": "관리 체크리스트를 작성하세요.",
              "minimum_items": 1, "requires_disclaimer": False, "feature_name": "관리 가이드"}
    index_items(items, stores[0], {})
    model = Mock()
    model.invoke.side_effect = [SimpleNamespace(content=value) for value in responses]
    return Runtime(settings={
        "paths": {"collection_cache": str(directory), "raw_documents": str(directory),
                  "processed_documents": str(directory)},
        "collections": {"items": "test_items", "documents": "test_documents"},
        "chunking": {"chunk_size": 16, "chunk_overlap": 4},
        "retrieval": {"top_k": 3, "search_type": "similarity"}, "ingestion": {"source": source},
    }, domain=domain, items=items, stores=stores, model=model, collector=collector)
