# RAG2 PDF 문서와 청킹

RAG2 청킹의 입력은 `data/raw/documents/`에 저장된 원본 PDF다.
`plants.json`은 다운로드할 사이트 주소 목록으로만 사용한다. 그 안의 요약 본문은
PDF 로딩과 청킹에서 읽지 않는다. RAG1의 기본 메타데이터는 `data/raw/items.json`에 있다.

## 실행

프로젝트 루트의 Git Bash에서 실행한다.

```bash
./.venv/Scripts/python.exe -X utf8 -m src.vectorstore.chunking
```

처리 순서는 다음과 같다.

1. 실제 저장된 PDF 목록과 `pdf_download_manifest.json`의 다운로드 기록을 읽는다.
2. 식물 ID, 문서 ID, 원문 URL, 다운로드 시각을 연결하고 PDF의 해시를 검사한다.
3. 페이지별 텍스트를 추출한다. 글자가 이미지인 페이지는 한국어 로컬 OCR로 읽는다.
4. 각 페이지를 `chunk_size=1000`, `chunk_overlap=200` 설정에 따라 나눈다.
5. 결과를 `data/processed/documents/pdf_chunks.json`에 저장한다.

다운로드된 PDF만 처리하므로 100건이 전부 준비되어야 실행할 수 있는 것은 아니다.
다운로드가 끝난 뒤 다시 실행하면 새 PDF도 포함된다. 기존 출력은 모든 입력 처리와
청크 ID 검사가 끝난 후에 교체한다. PDF가 없거나 글자 추출에 실패하면 성공으로 기록하지 않는다.

## 입력과 출처

| 파일/폴더 | 역할 |
| --- | --- |
| `data/raw/documents/*.pdf` | 사이트의 PDF 다운로드 버튼으로 받은 원본 |
| `data/raw/documents/pdf_download_manifest.json` | 파일명, 식물 ID, 문서 ID, 원문 URL, 해시, 다운로드 시각 |
| `storage/cache/pdf_text/` | PDF 내용 해시별로 저장한 페이지 텍스트와 추출 방식 |
| `data/processed/documents/pdf_chunks.json` | 임베딩에 전달할 청크와 출처 |

청크의 `source.source_type`은 `pdf`이고 `source.page`는 1부터 시작하는 원본 쪽 번호다.
빈 페이지를 건너뛰어도 뒤 페이지의 쪽 번호를 앞당기지 않는다.
다운로드 기록이 있는 문서의 `source.uri`는 농사로 원문 페이지 주소다.
기록 없이 직접 넣은 PDF는 `plant-0001_문서명.pdf` 형식으로 식물 ID를 지정하며,
이 경우 출처는 로컬 파일 URI, 수집 시각은 파일 수정 시각으로 기록한다.

청크 ID 예시는 `plant-0001:nongsaro-garden-12938:page-2:0`이다.
식물 ID, 문서 ID, 쪽 번호를 포함하므로 각 페이지의 첫 청크 번호가 0이어도 충돌하지 않는다.
다운로드 문서에는 LLM이 생성한 검색어가 없으므로 `query`는 빈 문자열이다.

## PDF 글자 추출

`src/collectors/pdf_text.py`가 텍스트 레이어를 먼저 읽는다.
`pypdf`가 설치되어 있으면 이를 사용하고, 없으면 PC의 `pdftotext`를 사용한다.
현재 PC에서는 Git for Windows에 포함된 `pdftotext`를 사용할 수 있다.
다른 환경에서 텍스트 추출 라이브러리가 필요하면 `python -m pip install pypdf`로 설치한다.

이미지 페이지는 `src/collectors/windows_pdf_ocr.cs`가 Windows의 PDF 렌더링과 한국어 OCR을
사용해 읽는다. 이 보조 프로그램은 처음 사용할 때 PC의 .NET 컴파일러로
`storage/cache/pdf_ocr/`에 빌드한다. PowerShell 실행 정책을 변경하지 않는다.
Windows의 한국어 OCR 언어와 .NET/WinRT 구성 요소가 필요하다.
GMS나 다른 외부 AI API를 호출하지 않는다.

OCR 결과는 페이지 안의 위치를 기준으로 줄을 정렬해 표의 항목명과 값을 함께 보존한다.
다만 실제 확인에서도 일부 한글과 숫자에 오인식이 있었다. 최종 답변의 근거로 쓰기 전
원본 PDF의 해당 쪽과 대조해야 한다. OCR은 원본 파일을 수정하지 않으며,
PDF 또는 OCR 구현이 바뀌면 캐시를 재생성한다.

추출 방식 참고: [pypdf 텍스트 추출](https://pypdf.readthedocs.io/en/stable/user/extract-text.html),
[Windows OCR](https://learn.microsoft.com/en-us/uwp/api/windows.media.ocr.ocrengine),
[Windows PDF 렌더링](https://learn.microsoft.com/en-us/uwp/api/windows.data.pdf.pdfpage.rendertostreamasync).

## 구현 범위

현재 연결한 범위는 PDF 로딩, 필요한 페이지의 OCR, 출처 보존, 청킹, 결과 JSON 저장이다.
임베딩과 벡터 DB 색인은 아직 연결하지 않았다.

회귀 검사는 다음 명령으로 실행한다.

```bash
./.venv/Scripts/python.exe -X utf8 -m unittest discover -s tests/unit -p "test_pdf_chunking.py"
```

