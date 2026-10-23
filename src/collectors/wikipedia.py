"""한국어 위키백과 검색과 본문 수집. API 키 없이 명시한 User-Agent를 사용한다."""
from datetime import datetime, timezone
from html import unescape
import re

from src.collectors.http import CollectionError
from src.models import DocumentCandidate, SourceDocument, SourceRef

API_URL = "https://ko.wikipedia.org/w/api.php"


class WikipediaCollector:
    def __init__(self, client=None, *, settings=None, user_agent=None):
        if client is None:
            import os
            from src.config import load_environment, load_settings
            from src.collectors.http import create_http_client
            load_environment()
            client = create_http_client(settings if settings is not None else load_settings(),
                                        user_agent if user_agent is not None else os.getenv("HTTP_USER_AGENT", ""))
        self.client = client

    def _query(self, **params):
        value = self.client.get_json(API_URL, params={
            "action": "query", "format": "json", "formatversion": 2, **params,
        })
        if not isinstance(value, dict) or "error" in value or not isinstance(value.get("query"), dict):
            raise CollectionError("위키백과 검색 응답을 해석할 수 없습니다.")
        return value["query"]

    def search(self, query: str, item_id: str) -> list[DocumentCandidate]:
        direct = self._query(titles=query, redirects=1, prop="info", inprop="url").get("pages", [])
        results = self._query(list="search", srsearch=query, srnamespace=0, srlimit=10).get("search", [])
        candidates = {}
        for primary, pages in ((True, direct), (False, results)):
            for page in pages:
                if "missing" in page or not isinstance(page.get("pageid"), int) or page["pageid"] < 1:
                    continue
                title = page["title"]
                candidate_id = f"wikipedia:ko:{page['pageid']}"
                uri = f"https://ko.wikipedia.org/w/index.php?curid={page['pageid']}"
                summary = unescape(re.sub(r"<[^>]+>", "", page.get("snippet", "")))
                candidates.setdefault(candidate_id, DocumentCandidate(
                    candidate_id, title, summary, SourceRef("wikipedia", title, uri), primary))
        return list(candidates.values())

    def fetch(self, candidate: DocumentCandidate, item_id: str, query: str) -> SourceDocument:
        match = re.fullmatch(r"wikipedia:ko:([1-9][0-9]*)", candidate.candidate_id)
        if not match:
            raise ValueError("위키백과 후보 ID가 올바르지 않습니다.")
        pages = self._query(pageids=match.group(1), prop="extracts|info",
                            explaintext=1, inprop="url").get("pages", [])
        if not pages or "missing" in pages[0] or not pages[0].get("extract", "").strip():
            raise CollectionError("선택한 위키백과 문서의 본문을 가져오지 못했습니다.")
        page = pages[0]
        return SourceDocument(
            document_id=candidate.candidate_id, item_id=item_id, content=page["extract"],
            source=SourceRef("wikipedia", page["title"], candidate.source.uri),
            query=query, collected_at=datetime.now(timezone.utc).isoformat(),
            is_primary=candidate.is_primary,
        )
