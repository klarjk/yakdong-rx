---
title: 엑셀 처방전 가져오기 — 파일 받기 경로 조사 (002-N1)
created: 2026-10-06
project: yakdong-rx
tags: [research, dev-plan-002]
---

# 파일 받기 경로 조사 (002-N1)

조사 대상: 샘플 템플릿용 샘플 1장과, 나머지 xlsx 폴더·여러 파일을 화면(React)이 어떻게 받는가.
기준 판: pywebview 6.2.1(설치본 `.venv` 소스로 직접 확인). 윈도우 WebView2·맥 WebKit.

## 결론 (먼저)

1. **끌어다 놓기의 실제 경로는 얻을 수 있다. 단 화면(JS)이 아니라 파이썬 쪽이 받는다.**
   pywebview 5.0.1부터 `window.dom.document.events.drop` 처리기(파이썬)에 오는 사건 사전의
   `dataTransfer.files[i].pywebviewFullPath`에 전체 경로가 붙는다. 화면의 `File` 객체에는 붙지 않는다.
   6.2.1 소스에서 윈도우(WebView2)·맥(Cocoa) 모두 이 경로를 채우는 코드가 있다.
2. **폴더 드롭은 폴더 경로 한 개만 온다(맥은 소스상 확인, 윈도우는 미확인).** 하위 파일 목록은 pywebview가 주지 않는다 —
   서버(또는 다리)가 폴더를 직접 걸어 `*.xlsx`를 모으는 수밖에 없다.
3. **경로 고르기는 더할 수 있다.** `create_file_dialog(FileDialog.OPEN, allow_multiple=True, file_types=...)`는 6.2.1의
   윈도우·맥 구현 모두 다중 선택을 지원하고 취소하면 `None`, 고르면 튜플을 준다. `choose_folder`와 같은 모양의
   `choose_files` 다리 메서드로 본뜰 수 있다.
4. **맥 개발 실행(브라우저+Vite)에는 창 다리가 없어 경로를 못 얻는다.** 이때는 파일 내용 업로드가 유일한 길이다.
   업로드 방식은 창 다리가 필요 없어 윈도우·맥에서 같은 코드로 돌지만, `python-multipart`가 의도적으로 삭제돼 있어
   (001-N18) 파일 하나씩 원본 바이트 POST로 받는 설계가 의존성을 안 늘린다.
5. **권고: 경로 방식을 주(윈도우 설치본), 업로드 방식을 보조(맥 개발·창 다리 없음)로 두되, 둘 다 서버의 같은
   「파일 하나 읽기」 입구로 합친다.** 근거와 대안은 아래.

## 확인한 사실 (출처 포함)

### A. 드롭 경로

- 기능 도입: 변경 이력에 "Full path support for file drag n drop… `event['domTransfer']['files'][0]['pywebviewFullPath']`
  value in the `drop` event caught on the Python side… `window.dom.document.events.drop += on_drop`", 판 5.0.1.
  (출처: https://pywebview.flowrl.com/changelog — WebFetch 요약본이라 문구가 의역일 수 있음. 속성명은 아래 소스로 교차 확인.)
- 공식 API 문서: "The file path information is stored in `event['dataTransfer']['files'][0]['pywebviewFullPath']`
  property of the event object." (출처: https://pywebview.flowrl.com/api/ — WebFetch 요약)
- 공식 예제(6.2.1 태그): `window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)`,
  `on_drop(e)`에서 `file.get('pywebviewFullPath')` 출력.
  (출처: https://raw.githubusercontent.com/r0x0r/pywebview/6.2.1/examples/drag_drop.py)
- 설치본 소스(근거 1순위):
  - `webview/util.py:288-300` — `pywebviewEventHandler`가 `drop` 사건에서 `dataTransfer.files`의 `name`을
    `_dnd_state['paths']`의 (이름, 경로) 쌍과 맞춰 `file['pywebviewFullPath']`를 달고, 그 사건 사전을 **파이썬 처리기에
    넘긴다**(`util.py:302-304`, 처리기마다 새 스레드). **이름으로 짝을 짓는다** — 같은 이름 파일이 둘이면 앞의 것부터 소모.
  - `webview/dom/element.py:368-413` — `.on()`이 `addEventListener`를 심고 `drop`이면 `_dnd_state['num_listeners']`를 올린다.
    **파이썬 `drop` 처리기가 하나도 없으면 경로 수집 자체를 하지 않는다**(아래 두 플랫폼 코드가 `num_listeners`를 본다).
  - 윈도우: `webview/js/api.js:90-101`이 `edgechromium`일 때 `chrome.webview.postMessageWithAdditionalObjects('FilesDropped', files)`를
    쏘고, `webview/platforms/edgechromium.py:229-242`가 `CoreWebView2File`만 골라 `(basename, Path)`를 쌓는다.
  - 맥: `webview/platforms/cocoa.py:417-446` `WebKitHost.performDragOperation_`이 드래그 판(pasteboard)에서 파일 URL만 읽어
    (`NSPasteboardURLReadingFileURLsOnlyKey`) `(이름, 경로)`를 쌓는다. `draggingSource() is None`(앱 밖에서 끌어온 것)일 때만.
  - 같은 구조가 GTK·Qt에도 있으나 이 앱은 쓰지 않는다.
- 화면(JS)에서 `pywebviewFullPath`를 읽을 수 없는 이유: 경로는 파이썬 `_dnd_state`에만 있고, JS의 `File` 객체에는 붙지 않는다
  (`util.py:299`가 파이썬 쪽 사전에 단다). 경로를 화면에 돌려주려면 파이썬 처리기가 `window.evaluate_js`나 다리의 가져가기 메서드로 넘겨야 한다.

### B. 폴더 드롭

- 맥: `cocoa.py:428-442`가 폴더면 이름을 `basename(dirname(경로))`로 만든다. 폴더 URL이 끝에 `/`를 달고 오므로
  결과는 폴더 이름이고, 경로는 끝 슬래시가 붙은 폴더 경로다. **하위 파일은 열거하지 않는다.**
- 윈도우: `edgechromium.py:236-240`은 `CoreWebView2File` 타입 객체만 받는다. 폴더 드롭 때 WebView2가 폴더를 `CoreWebView2File`로
  넘기는지는 소스·문서만으로 확인하지 못했다 → **윈도우 폴더 드롭은 미확인(N6 또는 구현 노드에서 실기 시험 필요)**.
  여러 파일을 한꺼번에 놓는 경우는 같은 코드 경로의 정상 사례다.
- 공식 예제는 "파일과 폴더를 구분하지 않고 `files`를 돈다"는 수준이며 폴더 하위 열거는 문서화돼 있지 않다.
- 따라서 폴더 처리는 pywebview 밖에서 한다: 서버가 받은 폴더 경로를 `os.walk`/`Path.rglob`로 걸어 `*.xlsx`를 모으고
  `~$` 임시 파일을 거른다(002-N2의 영역). **심볼릭 링크·접근 불가 폴더·수천 파일의 상한**은 서버 쪽 규칙으로 정해야 한다.

### C. 여러 파일 고르기 대화창

- API: `window.create_file_dialog(dialog_type=FileDialog.OPEN, directory='', allow_multiple=False, save_filename='', file_types=())`,
  "Return a tuple of selected files, None if cancelled", `file_types`는 `"Description (*.ext1;*.ext2...)"` 형식 문자열 튜플.
  (출처: https://pywebview.flowrl.com/api/)
- 윈도우 구현: `webview/platforms/winforms.py:879-895` — `OpenFileDialog.Multiselect = allow_multiple`, `FileNames`를 튜플로 돌려줌.
  `file_types=("엑셀 파일 (*.xlsx)",)`로 확장자 필터를 줄 수 있다.
- 맥 구현: `webview/platforms/cocoa.py:944-957` — `NSOpenPanel.setAllowsMultipleSelection_(allow_multiple)`,
  `file_filter`로 허용 확장자 지정(`file_types`의 `*.xlsx` → `xlsx`).
- `FileDialog` 열거형 이름은 6.2.1에서 `OPEN`·`FOLDER`·`SAVE`(`webview/__init__.py:112-115`). 기존 `desktop.py`가 이미
  `webview.FileDialog.FOLDER`를 쓴다.
- 기존 `choose_folder` 모양(`desktop.py:422-461, 581-584`): 다리 클래스에 공개 메서드 하나 + `make_bridge` 안에서 현재 주소가
  자기 서버 출처일 때만 실행 + `pick_*` 함수가 창을 연다. 인자를 받지 않는다. `choose_files`를 같은 모양으로 더하는 데 구조적 장애는 없다.
  현재 다리 독스트링은 "공개 메서드 셋뿐"이라고 선언하므로 넷이 되면 그 문구·`frontend/src/api/bridge.ts` 주석("메서드는 셋뿐")·
  관련 시험이 함께 바뀐다(구현 노드의 몫).

### D. 업로드 방식(창 다리 없이)

- 화면은 `<input type="file" multiple accept=".xlsx">` 또는 `webkitdirectory`, 혹은 `DataTransferItem.webkitGetAsEntry()`로 폴더를
  재귀로 읽어 `File` 객체를 얻는다(표준 브라우저 API, 맥 크롬·WebView2·WKWebView 공통). 이 경로엔 디스크 경로가 없다 —
  (출처: MDN, 본 조사에서 별도 열람하지 않은 일반 지식. 구현 전 확인 필요.)
  `readEntries`는 호출당 100개 상한이라 반복 호출이 필요하다는 점이 알려진 함정이다.
- 서버 쪽: `python-multipart`는 001-N18에서 의도적으로 삭제됐다(`docs/dev/plan/nodes/001-N18.md` 계획 묶음 1). 멀티파트 업로드는
  의존성을 되살려야 한다. 대안은 `Content-Type: application/octet-stream`으로 파일 하나씩 본문 바이트를 POST(파일명은
  인코딩한 헤더 또는 순번) — 의존성 불필요하나 파일 수만큼 요청이 나간다. 이 앱의 토큰은 `x-yakdong-token` 헤더
  (`app.py:43`)이므로 `fetch`로 그대로 실을 수 있다.
- 크기 감각: 처방 xlsx 한 장은 보통 수십 KB 규모(가정 — 실제 표본 없음). 수백 개면 수 MB~수십 MB, 루프백이라 전송 시간은 무시할 만하다.
  병목은 전송이 아니라 **서버 메모리·압축 해제 상한**이다(002-N2의 50MB 상한 재사용). 파일마다 순차 처리·진행 표시가 자연스럽다.

## 후보별 장단

| | 가. 드롭 경로(파이썬 처리기) | 나. 여러 파일 고르기 대화창 | 다. 업로드(HTTP) |
|---|---|---|---|
| 윈도우 설치본 | 가능(WebView2 소스 확인). 폴더 드롭은 미확인 | 가능, 소스 확인 | 가능 |
| 맥 개발(Vite+브라우저) | 불가(창 다리·pywebview 없음) | 불가 | 가능 — 같은 코드 |
| 맥 pywebview 창 | 가능(소스 확인) | 가능 | 가능 |
| 폴더 하위 열거 | 서버가 걷기 | 해당 없음(파일 고르기). 폴더는 기존 `FOLDER` 대화창 재사용 | 화면이 재귀 읽기(`webkitGetAsEntry`) |
| 대량(수백) | 경로만 오가 가볍다 | 같음 | 파일 수만큼 요청·메모리 |
| 새 공개 표면 | 다리 또는 파이썬 처리기가 경로를 건넴 | 다리 메서드 1개 | 서버에 업로드 입구(파일 쓰기 아닌 메모리 읽기로 처리 가능) |
| 약점 | 이름 짝짓기(같은 이름 충돌 가능성), 파이썬 처리기가 화면으로 값을 돌려줄 길을 따로 만들어야 함, 윈도우 폴더 미확인 | 폴더 한 번에 못 고름(폴더는 `FOLDER`로 따로) | 디스크 경로가 없어 결과 표시는 파일명뿐, 폴더 구조 무시, 대량 시 느림 |

## CLAUDE.md 규칙과의 충돌 지점

1. **「토큰은 창 다리로만」**: 경로 방식은 토큰과 무관하게 다리에 메서드가 늘 뿐이라 직접 충돌은 없다. 다만 다리 독스트링의
   "공개 메서드 셋" 선언, `bridge.ts` 주석, 다리 시험이 갱신 대상이다. 드롭 처리기는 `js_api` 다리가 아니라 `window.dom` 이벤트라서
   pywebview 쪽 별도 입구가 생긴다 — 이 처리기도 **현재 주소가 자기 서버 출처일 때만** 경로를 받아야 한다
   (`is_own_origin` 재사용. 안 지키면 창이 남의 페이지로 이동한 뒤의 드롭 경로가 새 나갈 수 있다).
2. **「토큰 없이 열리는 경로는 `/health`·`/`·정적 파일뿐」**: 업로드·경로 읽기 모두 `/api` 아래에 두고 토큰을 요구하면 충돌 없음.
   토큰을 URL·쿼리에 싣지 않는다(헤더만).
3. **「여는 경로는 서버가 만든 경로만」·「opener.py 하나만 OS 명령」**: 이 규칙은 OS로 파일을 *여는*(`os.startfile`·`open`) 것에 관한 것이다.
   가져오기는 파일을 *읽을 뿐*이므로 직접 충돌하지 않는다. 그러나 **화면이 보낸 경로(드롭·고르기 결과)를 서버가 읽는 입구가 새로 생긴다**
   — 기존 `choose_folder`는 값을 칸에 채우고 저장 때 서버 검증을 거치는 선례다. 같은 정신으로: 서버는 확장자 `.xlsx`·상위 폴더 걷기
   깊이·파일 수·크기 상한·심볼릭 링크 불추적을 검증하고, 이 경로를 `opener.py`로 넘기지 않는다. 또 가져오기 때문에 `subprocess`·`os.system`을
   다른 모듈에 들이지 않는다(폴더 걷기는 `pathlib`/`os.walk`로 충분하다).
   더 엄격히 가려면 경로를 화면에 돌려주지 않고 파이썬이 쥔 채 불투명 id만 건네는 방안이 있다(아래 권고 B안).
4. **로그에 파일명·경로 금지**: 드롭 처리기는 별 스레드에서 돌고 pywebview는 처리기 예외를 `logger.error(traceback...)`로 남긴다
   (`util.py:259`). 경로·파일명이 예외 메시지나 처리기 인자에 실리면 로그에 샌다 → 처리기는 경로를 예외로 던지지 않게 감싸야 한다
   (구현 노드 주의). 화면에만 둔다는 성공 조건 10과 같은 문제.
5. **윈도우·맥 분기**: 드롭 처리기·대화창은 `desktop.py`에만 두고(윈도우 전용 ctypes 호출은 아님) pywebview가 두 플랫폼을 흡수하므로
   분기 코드는 늘지 않는다. 업로드 방식은 분기 자체가 없다.
6. **맥 개발 실행 대체**: 브라우저로 Vite를 열면 `window.pywebview`가 없다(`bridge.ts:28`의 `ready` 판정이 이 경우를 이미 다룸).
   화면은 `isBridgeAvailable` 같은 판정으로 다리가 있으면 경로 방식, 없으면 파일 입력·드롭의 업로드 방식으로 갈라야 한다.
   `bridge.ts:80`의 `choose_folder` 존재 검사와 같은 모양이다.

## 권고안

**권고(조사자 의견, 결정은 N3):**

- **A안(권고) — 두 입구, 한 처리기.** 윈도우 설치본·맥 pywebview 창: 다리에 `choose_files`(여러 xlsx 고르기)를 더하고, 폴더는
  기존 `choose_folder`를 재사용한다. 끌어다 놓기는 파이썬 `drop` 처리기로 경로를 받는다. 맥 개발 실행(다리 없음): 파일 입력/드롭의
  업로드로 대체. 서버는 「경로 목록」과 「업로드 바이트」를 같은 내부 읽기 함수로 합친다(파일 하나 = 바이트 스트림 + 표시 이름).
  장점: 수백 개 처리가 가볍고 폴더 걷기가 서버 한 곳, 맥에서도 전 과정 시험 가능. 단점: 입구 두 개를 시험해야 한다.
- **B안 — 경로를 화면에 돌려주지 않는다.** 파이썬 처리기·대화창이 경로를 서버가 쥔 목록에 넣고 화면엔 불투명 id·개수만 준다.
  화면이 임의 경로를 서버에 보낼 수 없어 「화면이 보낸 경로 읽기」 우려가 사라진다. 대신 다리·서버 사이 상태 공유가 생긴다(같은 프로세스라 가능).
  A안의 변형이며 N3에서 택일.
- **C안 — 업로드만.** 구현 단일화·보안 표면이 가장 작다. 대신 대량에서 느리고, 폴더 드롭을 화면이 직접 재귀 읽어야 하며,
  폴더 선택이 파일 입력의 `webkitdirectory` 의존. 윈도우 폴더 드롭 미확인 위험이 사라진다는 이점은 있다.

가장 먼저 실기로 확인할 것: **윈도우 WebView2에서 폴더를 끌어다 놓았을 때 `pywebviewFullPath`가 오는가**(실패하면 폴더는 `FOLDER` 대화창,
드롭은 파일 여러 개만 지원하는 쪽으로 좁힌다).

## 미확인·한계

- 윈도우 폴더 드롭 경로 도착 여부: 코드·문서로 확정 못 함. 실기 시험 필요.
- 같은 이름 파일 여러 개를 한 번에 놓을 때의 짝짓기: 이름으로만 짝을 지으므로(`util.py:291-295`) 서로 다른 폴더의 같은 이름이
  한 드롭에 섞이면 어긋날 수 있다. 한 드롭의 파일은 보통 같은 폴더라 실제 위험은 낮다고 추정(검증 안 함).
- 변경 이력·공식 API 문서는 WebFetch 요약으로 읽어 의역 가능성이 있다(`agent-browser`로 원문 확인은 하지 않음). 소스는 설치본 6.2.1을 직접 읽었다.
- 맥 pywebview 창에서 드롭 시 실제 `pywebviewFullPath` 도착은 소스상 확인만, 실행 시험은 하지 않았다(저장소 코드를 고치지 않는 조건).
- `webkitGetAsEntry`·`readEntries` 동작은 MDN 일반 지식이며 본 조사에서 1차 출처를 열지 않았다.
- 업로드 방식의 요청 본문 상한·`Content-Length` 처리(uvicorn/starlette 기본값)는 확인하지 않았다.

## 출처

- pywebview 변경 이력: https://pywebview.flowrl.com/changelog
- pywebview API(create_file_dialog·드롭 경로): https://pywebview.flowrl.com/api/
- 공식 예제 6.2.1: https://raw.githubusercontent.com/r0x0r/pywebview/6.2.1/examples/drag_drop.py
- 예제 목록 6.2.1: https://github.com/r0x0r/pywebview/tree/6.2.1/examples
- 설치본 소스(`/Users/klar/Projects/yakdong-rx/.venv/lib/python3.12/site-packages/webview/`): `util.py`, `js/api.js`,
  `dom/__init__.py`, `dom/element.py`, `platforms/edgechromium.py`, `platforms/cocoa.py`, `platforms/winforms.py`, `__init__.py`
- 이 저장소: `src/yakdong_rx/desktop.py`(다리·`choose_folder`), `src/yakdong_rx/app.py:43`(토큰 헤더),
  `frontend/src/api/bridge.ts`, `docs/dev/plan/nodes/001-N18.md`(`python-multipart` 삭제)
