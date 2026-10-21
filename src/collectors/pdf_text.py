"""PDF 텍스트 추출과 이미지 페이지의 로컬 OCR. 원본 PDF는 수정하지 않는다."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

from src.config import load_settings, project_path


CACHE_VERSION = 1


def _run(command: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    result = subprocess.run(command, capture_output=True, timeout=timeout,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        detail = (result.stderr or result.stdout).decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"PDF 처리 실패: {detail[:1500]}")
    return result


def _read_text_layer(path: Path) -> list[dict] | None:
    try:
        from pypdf import PdfReader
    except ImportError:
        PdfReader = None
    if PdfReader is not None:
        reader = PdfReader(path)
        return [{"page": index, "text": page.extract_text() or "", "method": "pypdf"}
                for index, page in enumerate(reader.pages, start=1)]

    # Git for Windows에도 포함되는 pdftotext를 사용할 수 있다.
    executable = shutil.which("pdftotext")
    if not executable and os.name == "nt":
        candidate = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/ucrt64/bin/pdftotext.exe"
        if candidate.is_file():
            executable = str(candidate)
    if not executable:
        return None
    result = _run([executable, "-layout", "-enc", "UTF-8", str(path), "-"])
    pages = result.stdout.decode("utf-8").split("\f")
    if pages and not pages[-1].strip():
        pages.pop()  # pdftotext의 마지막 페이지 구분자만 제거한다.
    return [{"page": index, "text": text, "method": "pdftotext"}
            for index, text in enumerate(pages, start=1)]


def _windows_ocr(path: Path, page_numbers: list[int] | None, cache_dir: Path) -> list[dict]:
    if os.name != "nt":
        raise RuntimeError("이미지 PDF의 글자 인식이 필요합니다. 현재 로컬 OCR은 Windows 한국어 OCR을 사용합니다.")
    source = Path(__file__).with_name("windows_pdf_ocr.cs")
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()[:16]
    executable = cache_dir / "pdf_ocr" / f"windows_pdf_ocr-{source_hash}.exe"
    if not executable.is_file():
        windows = Path(os.environ.get("WINDIR", "C:/Windows"))
        framework = windows / "Microsoft.NET/Framework64/v4.0.30319"
        if not (framework / "csc.exe").is_file():
            framework = windows / "Microsoft.NET/Framework/v4.0.30319"
        runtime = framework / "System.Runtime.dll"
        if not runtime.is_file():
            runtime = framework / "Facades/System.Runtime.dll"
        references = [framework / "System.Runtime.WindowsRuntime.dll",
                      framework / "System.Web.Extensions.dll", runtime]
        references.extend(windows / "System32/WinMetadata" / f"Windows.{name}.winmd"
                          for name in ("Foundation", "Data", "Storage", "Graphics", "Media", "Globalization"))
        if not (framework / "csc.exe").is_file() or not all(ref.is_file() for ref in references):
            raise RuntimeError("Windows 로컬 OCR 실행에 필요한 .NET/Windows 구성 요소를 찾지 못했습니다.")
        executable.parent.mkdir(parents=True, exist_ok=True)
        _run([str(framework / "csc.exe"), "/nologo", "/target:exe", f"/out:{executable}"] +
             [f"/reference:{reference}" for reference in references] + [str(source)])
    selected = ",".join(map(str, page_numbers)) if page_numbers is not None else ""
    result = _run([str(executable), str(path), selected],
                  timeout=max(180, 30 * len(page_numbers or [])))
    data = json.loads(result.stdout.decode("utf-8-sig"))
    pages = data["pages"]
    expected = page_numbers if page_numbers is not None else list(range(1, data["page_count"] + 1))
    if [page["page"] for page in pages] != expected:
        raise ValueError("OCR 결과의 쪽 번호가 원본과 일치하지 않습니다.")
    return pages


def extract_pdf_pages(path: Path, cache_dir: Path | None = None) -> list[dict]:
    """텍스트가 없는 페이지에 OCR을 적용하고, 내용 해시가 같은 PDF는 캐시를 재사용한다."""
    path = path.resolve(strict=True)
    if path.suffix.lower() != ".pdf":
        raise ValueError(f"PDF 파일이 아닙니다: {path.name}")
    pdf_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    if cache_dir is None:
        cache_dir = project_path(load_settings()["paths"]["collection_cache"])
    cache_dir = cache_dir.resolve()
    source_hash = hashlib.sha256(Path(__file__).with_name("windows_pdf_ocr.cs").read_bytes()).hexdigest()
    cache_path = cache_dir / "pdf_text" / f"{pdf_hash}.json"
    if cache_path.is_file():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if (cached.get("version") == CACHE_VERSION and cached.get("pdf_sha256") == pdf_hash
                and cached.get("ocr_source_sha256") == source_hash):
            return cached["pages"]

    pages = _read_text_layer(path)
    if pages is None:
        pages = _windows_ocr(path, None, cache_dir)
    else:
        missing = [page["page"] for page in pages if not page["text"].strip()]
        if missing:
            recognized = {page["page"]: page for page in _windows_ocr(path, missing, cache_dir)}
            pages = [recognized.get(page["page"], page) for page in pages]
    if not pages or not any(page["text"].strip() for page in pages):
        raise ValueError(f"PDF에서 글자를 추출하지 못했습니다: {path.name}")
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = cache_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps({"version": CACHE_VERSION, "pdf_sha256": pdf_hash,
                                    "ocr_source_sha256": source_hash, "pages": pages},
                                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(cache_path)
    return pages
