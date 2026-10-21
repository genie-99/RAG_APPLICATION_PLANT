"""plants.json의 각 사이트에서 PDF 다운로드 버튼이 제공하는 파일을 저장한다.

실행: python -m scripts.download_plant_pdfs
사전 확인: python -m scripts.download_plant_pdfs --check

Playwright와 PC에 설치된 Chrome을 사용한다. 웹페이지를 PDF로 변환하지 않는다.
다운로드 API 참고: https://playwright.dev/python/docs/downloads
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from src.config import load_settings, project_path


def load_targets(path: Path) -> list[dict]:
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("다운로드할 문서 목록이 비어 있습니다.")
    seen: set[str] = set()
    targets = []
    for row in rows:
        item_id, document_id = row["item_id"], row["document_id"]
        if not all(re.fullmatch(r"[A-Za-z0-9_-]+", value) for value in (item_id, document_id)):
            raise ValueError("파일명으로 사용할 수 없는 항목/문서 ID입니다.")
        uri = row["source"]["uri"]
        parsed = urlsplit(uri)
        if parsed.scheme != "https" or parsed.hostname not in {"nongsaro.go.kr", "www.nongsaro.go.kr"}:
            raise ValueError(f"농사로 HTTPS 주소가 아닙니다: {item_id}")
        filename = f"{item_id}_{document_id}.pdf"
        if filename in seen:
            raise ValueError(f"중복된 저장 파일명: {filename}")
        seen.add(filename)
        targets.append({"item_id": item_id, "document_id": document_id,
                        "source_uri": uri, "filename": filename})
    return targets


def inspect_pdf(path: Path) -> dict:
    """오류 HTML이나 미완료 파일을 PDF 성공으로 기록하지 않는다."""
    data = path.read_bytes()
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-4096:]:
        raise ValueError("다운로드 결과에 PDF 헤더 또는 종료 표식이 없습니다.")
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def find_pdf_button(page, selector: str | None = None):
    """버튼의 표시 문구, 툴팁, 접근성 이름, 이미지 대체 텍스트를 확인한다."""
    controls = 'button, a, [role="button"], input[type="button"], input[type="submit"], [onclick]'
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        candidates = []
        for frame in page.frames:
            if selector:
                matches = frame.locator(selector)
                for index in range(matches.count()):
                    if matches.nth(index).is_visible():
                        return matches.nth(index)
                continue
            elements = frame.locator(controls)
            descriptions = elements.evaluate_all("""elements => elements.map((el, index) => {
                const rect = el.getBoundingClientRect();
                const style = getComputedStyle(el);
                const label = [el.innerText || el.textContent, el.title,
                    el.getAttribute('aria-label'), el.value,
                    ...Array.from(el.querySelectorAll('img[alt]'), img => img.alt)
                ].filter(Boolean).join(' ').replace(/\\s+/g, ' ').trim();
                return {index, label, x: rect.x, y: rect.y,
                    visible: rect.width > 0 && rect.height > 0 &&
                        style.display !== 'none' && style.visibility !== 'hidden'};
            })""")
            for candidate in descriptions:
                label = candidate["label"]
                if not candidate["visible"] or len(label) > 200 or not re.search(r"pdf", label, re.I):
                    continue
                if re.search(r"뷰어|viewer", label, re.I):
                    continue
                # 같은 문구가 여러 곳에 있으면 페이지 위쪽, 오른쪽을 먼저 확인한다.
                score = 2 if re.search(r"다운로드|내려받기|저장|download", label, re.I) else 1
                candidates.append((-score, candidate["y"], -candidate["x"],
                                   elements.nth(candidate["index"])))
        if candidates:
            candidates.sort(key=lambda entry: entry[:3])
            return candidates[0][3]
        page.wait_for_timeout(300)
    raise RuntimeError("PDF 다운로드 버튼을 찾지 못했습니다. --headed로 실제 화면을 확인하세요.")


def write_manifest(path: Path, records: dict) -> None:
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(list(records.values()), ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="주소 목록만 확인하고 다운로드하지 않음")
    parser.add_argument("--limit", type=int, help="앞에서부터 지정한 개수만 처리")
    parser.add_argument("--headed", action="store_true", help="진행 중인 브라우저 화면 표시")
    parser.add_argument("--browser", choices=["chrome", "msedge"], default="chrome")
    parser.add_argument("--selector", help="필요한 경우 PDF 버튼의 CSS 선택자를 직접 지정")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit는 1 이상이어야 합니다.")

    settings = load_settings()
    bundle = project_path(settings["paths"]["processed_documents"]) / "plants.json"
    targets = load_targets(bundle)
    if args.limit is not None:
        targets = targets[:args.limit]
    destination = project_path(settings["paths"]["raw_documents"])
    print(f"대상: {len(targets)}건 / 저장 위치: {destination}", flush=True)
    if args.check:
        print("주소와 파일명 확인 완료. 다운로드는 실행하지 않았습니다.")
        return 0

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright 설치가 필요합니다: python -m pip install -r requirements-pdf.txt")
        return 1

    destination.mkdir(parents=True, exist_ok=True)
    manifest = destination / "pdf_download_manifest.json"
    previous = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else []
    records = {row["filename"]: row for row in previous}
    saved, skipped, failed = 0, 0, 0
    consecutive_failures = 0
    with sync_playwright() as playwright:
        # 별도 자동화 프로필을 사용하며 사용자의 기존 브라우저 세션을 건드리지 않는다.
        browser = playwright.chromium.launch(channel=args.browser, headless=not args.headed,
                                             chromium_sandbox=True)
        try:
            context = browser.new_context(accept_downloads=True, locale="ko-KR",
                                          viewport={"width": 1440, "height": 1000})
            for index, target in enumerate(targets, 1):
                output = destination / target["filename"]
                record = records.get(target["filename"], {})
                if output.exists():
                    try:
                        info = inspect_pdf(output)
                        if record.get("status") != "saved" or record.get("source_uri") != target["source_uri"] or record.get("sha256") != info["sha256"]:
                            raise ValueError("기존 파일의 다운로드 기록 또는 해시가 일치하지 않습니다.")
                    except ValueError as error:
                        print(f"기존 파일을 보존하고 중단합니다: {output.name} / {error}")
                        return 1
                    skipped += 1
                    print(f"[{index}/{len(targets)}] 이미 저장됨: {output.name}", flush=True)
                    continue

                page = context.new_page()
                try:
                    response = page.goto(target["source_uri"], wait_until="load", timeout=60000)
                    if response is not None and not response.ok:
                        raise RuntimeError(f"페이지 HTTP 상태: {response.status}")
                    button = find_pdf_button(page, args.selector)
                    with page.expect_download(timeout=90000) as event:
                        button.click(timeout=15000)
                    download = event.value
                    # 다운로드 원본 바이트를 검사한 뒤 그대로 옮긴다. PDF 변환은 하지 않는다.
                    with tempfile.TemporaryDirectory(prefix="plant-pdf-") as temporary:
                        downloaded = Path(temporary) / "download.pdf"
                        download.save_as(downloaded)
                        info = inspect_pdf(downloaded)
                        # 'xb'로 기존 파일을 실수로 덮어쓰지 않는다.
                        with output.open("xb") as writer:
                            writer.write(downloaded.read_bytes())
                    records[target["filename"]] = {
                        **target, **info, "status": "saved",
                        "download_url": download.url,
                        "original_filename": download.suggested_filename,
                        "downloaded_at": datetime.now(timezone.utc).isoformat(),
                    }
                    saved += 1
                    consecutive_failures = 0
                    print(f"[{index}/{len(targets)}] 저장: {output.name}", flush=True)
                except Exception as error:
                    failed += 1
                    consecutive_failures += 1
                    records[target["filename"]] = {**target, "status": "failed", "error": str(error)}
                    print(f"[{index}/{len(targets)}] 실패: {target['item_id']} / {error}", flush=True)
                finally:
                    page.close()
                    write_manifest(manifest, records)
                if consecutive_failures >= 3:
                    print("3건 연속 실패하여 중단했습니다. 기록을 확인한 뒤 다시 실행하세요.")
                    break
                time.sleep(max(1.0, float(settings["http"]["min_interval_seconds"])))
        finally:
            browser.close()
    print(f"새 저장 {saved}건 / 기존 파일 {skipped}건 / 실패 {failed}건 / 미처리 {len(targets)-saved-skipped-failed}건")
    return 1 if failed or saved + skipped != len(targets) else 0


if __name__ == "__main__":
    raise SystemExit(main())
