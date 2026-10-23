"""선택 실행: headless Edge로 HTML/JS와 FastAPI 전체 연결을 검증한다.

외부 모델은 테스트 응답으로 대체하고 브라우저 요청은 TestClient로 전달한다.
실행: python -X utf8 -m unittest discover -s tests/browser -v
"""
from dataclasses import replace
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from app_fixtures import ITEM, runtime
from extensions.api.main import create_app
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright


class FrontendBrowserTests(unittest.TestCase):
    def test_chat_discovery_guide_errors_and_mobile_layout(self):
        second = replace(ITEM, item_id="plant-2", title="몬스테라")
        outputs = [
            "간접광에서 관리하세요. [근거 1]",
            '{"item_ids":["plant-2"],"constraints":[{"field":"light","operator":"eq","value":"간접광"}]}',
            "간접광을 유지하세요. [근거 1]",
        ]
        with TemporaryDirectory() as directory:
            context = runtime(Path(directory), outputs, items=[ITEM, second])
            with TestClient(create_app(context)) as client, sync_playwright() as playwright:
                channel = os.getenv("PLAYWRIGHT_BROWSER_CHANNEL", "msedge" if os.name == "nt" else "chromium")
                browser = playwright.chromium.launch(channel=channel, headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 1080})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))

                def respond(route):
                    request = route.request
                    parts = urlsplit(request.url)
                    response = client.request(request.method, parts.path + ("?" + parts.query if parts.query else ""),
                                              content=request.post_data,
                                              headers={"content-type": "application/json"})
                    route.fulfill(status=response.status_code, body=response.content,
                                  headers={"content-type": response.headers.get("content-type", "text/plain")})

                page.route("**/*", respond)
                page.goto("http://plant.test/")
                expect(page.locator("#title")).to_have_text(ITEM.title)
                page.locator("#question").fill("빛은 어떻게 관리하나요?")
                page.get_by_role("button", name="질문 보내기").click()
                expect(page.locator("#conversation .message")).to_have_count(2)
                expect(page.locator("#conversation details")).to_have_count(1)
                page.locator("#conversation summary").click()
                expect(page.locator("#conversation .evidence-text")).to_be_visible()
                screenshots = Path("docs/screenshots")
                screenshots.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshots / "frontend_desktop.png"), full_page=True)

                page.locator("#plant").select_option(second.item_id)
                expect(page.locator("#conversation .message")).to_have_count(0)
                page.locator("#plant").select_option(ITEM.item_id)
                expect(page.locator("#conversation .message")).to_have_count(2)
                page.get_by_role("button", name="조건으로 찾기", exact=True).click()
                page.locator("#conditions").fill("간접광에서 키우는 식물")
                page.get_by_role("button", name="식물 찾기", exact=True).click()
                expect(page.locator("#matches .result")).to_have_count(1)
                page.get_by_role("button", name="이 식물로 대화하기", exact=True).click()
                expect(page.locator("#title")).to_have_text(second.title)
                expect(page.locator("#chat")).to_be_visible()

                page.get_by_role("button", name="관리 가이드", exact=True).click()
                page.locator("#request").fill("북향 창가에서 관리하려고 합니다.")
                page.get_by_role("button", name="관리 가이드 만들기", exact=True).click()
                expect(page.locator("#guide details")).to_have_count(1)
                page.locator("#guide summary").click()
                page.set_viewport_size({"width": 390, "height": 844})
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
                page.screenshot(path=str(screenshots / "frontend_mobile.png"), full_page=True)

                page.get_by_role("button", name="질문하기", exact=True).click()
                context.model.invoke.side_effect = RuntimeError("do-not-expose-secret")
                page.locator("#question").fill("실패 검사")
                page.get_by_role("button", name="질문 보내기").click()
                expect(page.locator("#status")).to_have_class("error")
                self.assertNotIn("do-not-expose-secret", page.locator("body").inner_text())
                expect(page.get_by_role("button", name="질문 보내기")).to_be_enabled()
                self.assertEqual(errors, [])
                browser.close()


if __name__ == "__main__":
    unittest.main()
