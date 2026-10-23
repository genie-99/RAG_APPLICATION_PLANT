"""타임아웃, 호스트별 호출 간격, 제한된 재시도와 Retry-After 처리."""
import math
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from threading import Lock
import time
from urllib.parse import urlsplit

import requests


class CollectionError(RuntimeError):
    """URL 쿼리·응답 본문·인증정보를 포함하지 않는 수집 오류."""


class HttpClient:
    def __init__(self, settings, user_agent, *, session=None, sleep=time.sleep, clock=time.monotonic):
        config = settings.get("http", {})
        self.timeout = config.get("timeout_seconds", 15)
        self.retries = config.get("max_retries", 3)
        self.interval = config.get("min_interval_seconds", 1)
        for name, value in (("timeout_seconds", self.timeout), ("min_interval_seconds", self.interval)):
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError(f"{name}는 0 이상의 유한한 숫자여야 합니다.")
        if self.timeout == 0 or type(self.retries) is not int or not 0 <= self.retries <= 5:
            raise ValueError("timeout_seconds는 양수, max_retries는 0~5의 정수여야 합니다.")
        if not isinstance(user_agent, str) or not user_agent.strip() or "\n" in user_agent or "\r" in user_agent:
            raise ValueError("HTTP_USER_AGENT에 애플리케이션 이름과 출처가 요구하는 연락 정보를 설정하세요.")
        self.session = session if session is not None else requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept": "application/json"})
        self.sleep, self.clock = sleep, clock
        self.last_request = {}
        self.lock = Lock()

    def get(self, url, *, params=None):
        host = urlsplit(url).hostname
        if urlsplit(url).scheme != "https" or not host:
            raise ValueError("외부 수집에는 HTTPS 주소가 필요합니다.")
        for attempt in range(self.retries + 1):
            with self.lock:
                wait = self.interval - (self.clock() - self.last_request.get(host, -float("inf")))
                if wait > 0:
                    self.sleep(wait)
                self.last_request[host] = self.clock()
            try:
                response = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException:
                if attempt == self.retries:
                    raise CollectionError("문서 출처에 연결하지 못했습니다. 잠시 후 다시 시도하세요.") from None
                self.sleep(min(2 ** attempt, 30))
                continue
            status = response.status_code
            if 200 <= status < 300:
                return response
            retryable = status == 429 or 500 <= status < 600
            if not retryable or attempt == self.retries:
                response.close()
                raise CollectionError(f"문서 수집 요청이 실패했습니다(HTTP {status}).")
            delay = float(2 ** attempt)
            header = response.headers.get("Retry-After", "")
            if header:
                try:
                    delay = max(delay, float(header))
                except ValueError:
                    try:
                        deadline = parsedate_to_datetime(header)
                        delay = max(delay, (deadline - datetime.now(timezone.utc)).total_seconds())
                    except (ValueError, TypeError, OverflowError):
                        pass
            response.close()
            if not math.isfinite(delay) or delay > 60:
                raise CollectionError("출처에서 긴 대기 시간을 요청했습니다. 나중에 다시 시도하세요.")
            self.sleep(max(0, delay))

    def get_json(self, url, *, params=None):
        response = self.get(url, params=params)
        try:
            return response.json()
        except ValueError:
            raise CollectionError("출처에서 올바른 JSON을 반환하지 않았습니다.") from None
        finally:
            response.close()


def create_http_client(settings: dict, user_agent: str) -> HttpClient:
    return HttpClient(settings, user_agent)
