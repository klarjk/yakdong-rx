# 설치본에 묶이는 제3자 부품의 라이선스 조사 (011-N3)

> **법률 자문이 아니다.** 각 부품이 스스로 밝힌 라이선스(패키지 메타데이터·동봉 원문)를 읽어 정리한 조사 메모다. 조사일 2026-11-29.
> 조사 기준: `uv.lock`(파이썬)·`frontend/package-lock.json`(화면) 잠금 판. 윈도우 설치본 기준이며 개발 의존(`dev` 추가 묶음·`devDependencies`)은 뺐다.

## 조사 방법과 한계

- 묶임 판정: `pyproject.toml`의 `dependencies` + `desktop` 추가 묶음(pywebview)에서 출발해 `uv.lock`의 의존 관계를 **윈도우(win32) 조건으로 따라간** 닫힘(closure)이다. `dev`(pytest·httpx2)는 설치본에 묶이지 않는다(`packaging/yakdong-rx.spec`는 `desktop.py`에서 출발하는 정적 분석이고 `tkinter`만 제외한다). `build` 추가 묶음(PyInstaller 계열)은 도구이지 묶음의 일부가 아니다.
- 라이선스 값: 잠긴 **그 판**의 PyPI 판별 메타데이터(`/pypi/<이름>/<판>/json`)를 썼고, 맥 `.venv`의 `dist-info/METADATA`와 대조했다(둘이 어긋난 곳 없음). 맥에 안 깔리는 윈도우 전용 부품(`pythonnet`·`clr-loader`)과 `tzdata`는 PyPI 기록과 윈도우 휠(내려받아 열어 봄)로 확인했다.
- 휠 안에 정적으로 묶인 바깥 라이브러리는 **윈도우 휠**을 내려받아 동봉 라이선스 문서로 확인했다(numpy·lxml·cryptography·pandas·pydantic-core·watchfiles).
- **실제 묶음 목록은 아직 못 봤다.** 이 저장소에서 PyInstaller를 로컬로 돌리지 않는 규칙이라(CLAUDE.md) 산출 폴더(`packaging/dist/yakdong-rx`)를 열어 보지 못했다. 아래 표는 잠금 파일의 닫힘이고, `uvicorn[standard]`의 선택 부품(`httptools`·`python-dotenv`·`pyyaml`·`watchfiles`·`websockets`)은 `hiddenimports=collect_submodules("uvicorn")`가 그 부품을 불러오는 모듈까지 싣기 때문에 묶이는 쪽으로 잡았다. 011-N7이 윈도우 빌드에서 산출 폴더 목록과 한 번 대조해야 한다(미확인 ①).

## 1. 파이썬 런타임 부품 (윈도우 설치본 기준 34개)

의존 관계의 뿌리: `cryptography`·`fastapi`·`lxml`·`openpyxl`·`pandas`·`uvicorn[standard]`·`pywebview`. 「고지」 열: 이진 배포에 원문·저작권 표시를 넣어야 하는 조건이면 ○(MIT·BSD·Apache·PSF 모두 해당 — 아래 3절).

| 부품 | 잠금 판 | 라이선스 | 어디서 들어옴 | 동봉 원문(휠 안) | 비고 |
|---|---|---|---|---|---|
| annotated-doc | 0.0.5 | MIT | fastapi | LICENSE | |
| annotated-types | 0.8.0 | MIT | pydantic | LICENSE | |
| anyio | 4.14.2 | MIT | starlette·watchfiles | LICENSE | |
| bottle | 0.13.4 | MIT | pywebview | LICENSE | |
| cffi | 2.1.1 | MIT-0 | cryptography·clr-loader | LICENSE | MIT-0은 고지 의무 없음(그래도 같이 싣는 쪽이 단순) |
| click | 8.5.0 | BSD-3-Clause | uvicorn | LICENSE.txt | |
| clr-loader | 0.3.1 | MIT(저장소 기준) | pythonnet | licenses/ | PyPI 메타데이터의 라이선스 칸이 비어 있다 — 휠 안 원문으로 확인(미확인 ② 참고) |
| cryptography | 46.0.7 | Apache-2.0 OR BSD-3-Clause | 직접 | LICENSE·LICENSE.APACHE·LICENSE.BSD | 윈도우 휠에 OpenSSL이 정적으로 묶임(4절) |
| et-xmlfile | 2.0.0 | MIT | openpyxl | LICENCE.rst | |
| fastapi | 0.141.1 | MIT | 직접 | LICENSE | |
| h11 | 0.16.0 | MIT | uvicorn | LICENSE.txt | |
| httptools | 0.8.0 | MIT | uvicorn[standard] | LICENSE + vendor/llhttp·http-parser | 정적으로 묶인 llhttp·http-parser도 MIT |
| idna | 3.19 | BSD-3-Clause | anyio | LICENSE.md | |
| lxml | 6.1.2 | BSD-3-Clause | 직접 | LICENSE.txt·LICENSES.txt | **윈도우 휠에 iconv(LGPL-2.1)가 묶임 — 4절** |
| numpy | 2.5.2 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | pandas | LICENSE.txt(묶인 라이브러리 원문 포함) | 윈도우 휠에 OpenBLAS·LAPACK·GCC 런타임이 묶임(4절) |
| openpyxl | 3.1.5 | MIT | 직접 | LICENCE.rst | |
| pandas | 3.0.5 | BSD-3-Clause | 직접 | LICENSE | 윈도우 휠에 `msvcp140.dll`(MS 재배포 부품)이 묶임 |
| proxy-tools | 0.1.0 | MIT | pywebview | **없음** | 메타데이터만 MIT이고 휠에 원문 파일이 없다 — 고지 파일에 MIT 표준 원문 + 저작권자는 상류에서 확인해 넣어야 함(미확인 ③) |
| pycparser | 3.0 | BSD-3-Clause | cffi | LICENSE | |
| pydantic | 2.13.5 | MIT | fastapi | LICENSE | |
| pydantic-core | 2.46.5 | MIT | pydantic | LICENSE | 러스트 크레이트 묶음(4절) |
| python-dateutil | 2.9.0.post0 | Apache-2.0 OR BSD-3-Clause (이중) | pandas | LICENSE | |
| python-dotenv | 1.2.3 | BSD-3-Clause | uvicorn[standard] | LICENSE | |
| pythonnet | 3.2.0 | MIT | pywebview | LICENSE·AUTHORS.md | 윈도우 전용 |
| pywebview | 6.2.1 | BSD-3-Clause | 직접(desktop) | LICENSE | **휠 안에 MS WebView2 SDK 라이브러리가 동봉됨 — 4절** |
| pyyaml | 6.0.3 | MIT | uvicorn[standard] | LICENSE | |
| six | 1.17.0 | MIT | python-dateutil | LICENSE | |
| starlette | 1.6.0 | BSD-3-Clause | fastapi | LICENSE.md | |
| typing-extensions | 4.16.0 | PSF-2.0 | 여럿 | LICENSE | |
| typing-inspection | 0.4.4 | MIT | pydantic | LICENSE | |
| tzdata | 2026.3 | Apache-2.0 | pandas | LICENSE·licenses/LICENSE_APACHE | 윈도우에서만 필요한 시간대 자료. Apache-2.0은 사본 동봉(+NOTICE가 있으면 유지) |
| uvicorn | 0.52.4 | BSD-3-Clause | 직접 | LICENSE.md | |
| watchfiles | 1.2.0 | MIT | uvicorn[standard] | LICENSE | 러스트 크레이트 묶음(4절) |
| websockets | 17.1 | BSD-3-Clause | uvicorn[standard] | LICENSE | |

제외한 것(참고): `uvloop`(윈도우 조건에서 빠짐), `colorama`(pytest 쪽 윈도우 의존 — dev), `pytest`·`pluggy`·`iniconfig`·`pygments`·`httpx2` 계열(dev), `pyinstaller`·`pyinstaller-hooks-contrib`·`altgraph`·`pefile`·`pywin32-ctypes`·`setuptools`·`packaging`(build — 도구. 단 `setuptools`·`packaging`은 PyInstaller 훅이 어떤 모듈이 끌어들이면 묶일 수 있다 — 둘 다 MIT·Apache/BSD이므로 고지 파일에 넣어도 해가 없다. 미확인 ①로 같이 닫는다).

## 2. 화면 런타임 부품 (`npm` 19개 — 전부 MIT)

`package.json`의 `dependencies` 6개 + 잠금 파일에서 따라간 전이 의존(`dev` 표시된 것 제외). 라이선스 값은 `package-lock.json`의 `license` 칸.

| 부품 | 판 | 라이선스 |
|---|---|---|
| react | 19.3.0 | MIT |
| react-dom | 19.3.0 | MIT |
| scheduler | 0.28.0 | MIT |
| react-router | 8.4.0 | MIT |
| @remix-run/route-pattern | 0.22.1 | MIT |
| cookie-es | 3.1.1 | MIT |
| @tanstack/react-query | 5.104.1 | MIT |
| @tanstack/query-core | 5.104.1 | MIT |
| openapi-fetch | 0.17.0 | MIT |
| openapi-typescript-helpers | 0.1.0 | MIT |
| @base-ui/react | 1.8.0 | MIT |
| @base-ui/utils | 0.4.0 | MIT |
| @floating-ui/core·dom·react-dom·utils | 1.8.0·1.8.0·2.1.9·0.2.12 | MIT |
| @babel/runtime | 7.29.7 | MIT |
| reselect | 5.3.0 | MIT |
| use-sync-external-store | 1.7.0 | MIT |

- **번들러가 저작권 표시를 지운다.** `src/yakdong_rx/web/assets/*.js`(빌드 산출)에 `@license`·`@preserve`·`Copyright` 표시가 한 줄도 없다(조사 때 열 개 파일 모두 0건). 이 부품들의 MIT 조건(저작권 표시·허가 문구를 사본에 포함)은 산출물이 아니라 **별도 고지 파일**로 채워야 한다.
- 빌드 도구(vite·tailwindcss·typescript·vitest·playwright 등)는 `devDependencies`이고 산출물에 코드가 남지 않는다. Tailwind가 만든 CSS는 생성 결과이며 별도 고지 대상으로 보지 않는다(법 해석 아님 — 미확인 ④로 둔다).
- 같이 묶이는 글꼴: `frontend/public/fonts/PretendardVariable.woff2`(Pretendard, SIL OFL 1.1). 원문 `frontend/public/licenses/Pretendard-OFL.txt`가 이미 `web/licenses/`로 같이 빌드된다 — 글꼴과 라이선스 원문을 함께 두는 OFL 조건은 지금 구조로 채워져 있다.

## 3. 파이썬·화면 밖의 묶임·동봉 요소

| 요소 | 라이선스 | 어떻게 설치본에 들어가나 | 조건 |
|---|---|---|---|
| Python 3.12.10 실행기·표준 라이브러리 | PSF License 2.0 (+ 윈도우 배포본에 든 OpenSSL·libffi·zlib·sqlite 등 각자의 허용형 라이선스) | PyInstaller가 `python312.dll`·표준 라이브러리를 산출 폴더에 복사 | 사본·저작권 표시 포함. 윈도우용 Python 배포본의 `LICENSE.txt`가 하위 부품 원문을 모아 둔다 — 고지 파일에 그 문서를 싣는 쪽이 가장 단순 |
| PyInstaller 부트로더(`yakdong-rx.exe` 본체) | GPL-2.0-or-later **+ 부트로더 예외**(PyInstaller 6.22.3 `COPYING.txt`) | `yakdong-rx.exe`에 부트로더가 들어감 | 예외 조항이 부트로더를 임의 라이선스(상용·비공개 포함)의 앱에 포함하는 것을 허용한다고 적고 있다. 앱 코드는 GPL로 옮겨 가지 않는다는 취지 — 이 앱은 MIT이므로 충돌 없음. 앱에 PyInstaller 원문을 동봉할 의무는 예외 문구상 없다고 읽히나, 고지 파일에 한 줄 밝히는 것을 권한다(법 해석 단정 아님) |
| pyinstaller-hooks-contrib | GPL-2.0 / Apache-2.0 이중(훅 모음) | 빌드 때만 쓰임 — 산출물에 들어가지 않는다 | 해당 없음 |
| Microsoft Edge WebView2 **부트스트래퍼**(`MicrosoftEdgeWebview2Setup.exe`) | Microsoft 배포물(원문은 Microsoft 쪽 약관) | 빌드가 Microsoft 링크에서 내려받아 서명 확인 뒤 `.iss`가 `dontcopy`로 설치기 안에 넣음 | Microsoft 문서가 「부트스트래퍼를 내려받아 앱과 함께 묶어 배포」하는 방식을 안내함(`learn.microsoft.com/microsoft-edge/webview2/concepts/distribution`). 설치기가 이것을 돌려 깔리는 **WebView2 런타임**은 우리 설치본에 들어 있지 않고 Microsoft가 내려받아 깐다 — 라이선스 원문은 Microsoft 것이며 우리가 다시 싣지 않는다. 부트스트래퍼 사용 약관 원문은 못 읽음(미확인 ⑤) |
| WebView2 SDK 라이브러리(`Microsoft.Web.WebView2.Core.dll`·`.WinForms.dll`·`runtimes/*/WebView2Loader.dll`) | Microsoft BSD-3 모양 문서(NuGet `LICENSE.txt`, 「Copyright (C) Microsoft Corporation」, 이진 재배포 때 저작권·조건·면책을 재현할 것) | **pywebview 휠 안에** 들어 있고(SDK 1.0.3856.49) 휠에는 이 문서가 들어 있지 않다 | 설치본에 그대로 들어가므로 이진 재배포 조건상 이 문서를 고지 파일에 넣어야 한다. NuGet 패키지 1.0.3856.49의 `LICENSE.txt` 첫머리를 열어 BSD-3 모양임을 확인했다 |
| pywebview 자체 도우미(`WebBrowserInterop.x64/x86.dll`) | pywebview와 같은 BSD-3-Clause | 같은 휠 | 위 pywebview 행의 원문으로 갈음 |
| VC++ 런타임 DLL(`msvcp140*.dll`, `vcruntime140*.dll`, UCRT) | Microsoft 재배포 가능 부품 | numpy·pandas 휠 안(`msvcp140-….dll`)과 PyInstaller가 파이썬 설치에서 복사 | 재배포 약관 원문은 못 읽음(미확인 ⑥). 허용 범위의 재배포라는 것이 통례이나 근거 문서를 011-N7에서 한 번 확인 |
| Inno Setup(설치기 틀·`Korean.isl` 언어 파일) | Inno Setup License(수정 BSD 계열 — 「저작권 표시·웹 주소를 이진에서도 유지」「출처를 속이지 말 것」「변경본은 변경됐다고 표시」) | 빌드 러너의 `ISCC`가 `setup.exe`를 만들 때 틀이 들어감 | 컴파일된 `setup.exe`에 저작권 표시가 그대로 남으므로 따로 할 일은 없다. 상업적 이용도 허용(원문 확인). `Korean.isl`은 공식 `Languages\\` 폴더에 있고 헤더에 번역자 이름(개인 기여)이 적혀 있다 — 별도 라이선스 문구는 못 찾음(미확인 ⑦) |
| 앱 동봉 자료(`처방전.xlsx` 양식, 기본 서식 JSON 2종) | 코드가 아니다 — `LICENSE` 하단이 「소스 코드에만 적용」이라 선을 긋고 `docs/DATA-SOURCES.md`를 따르게 한다 | `collect_data_files("yakdong_rx")` | 이 조사의 범위 밖. 다만 GitHub의 LICENSE 인식 문제(5절)와 이어진다 |

## 4. 약한 카피레프트·특수 조건 (조건을 적는다)

설치본에 **강한 카피레프트(GPL 전염)는 없다.** 약한 카피레프트·예외 조건부가 아래 다섯 건이다.

1. **lxml 윈도우 휠 속 iconv — LGPL-2.1.** `lxml`의 `LICENSES.txt`가 「공식 이진 휠에는 zlib·iconv·libxml2·libxslt·libexslt의 번들 판이 들어 있다」고 적고, iconv는 LGPL 2.1, libxml2·libxslt는 MIT, zlib는 zlib 라이선스다. 정적으로 `.pyd`에 연결됐는지 동적인지는 휠 문서만으로는 못 가렸다(미확인 ⑧).
   - 이 앱의 구조상 `lxml`의 `.pyd`는 산출 폴더(onedir)에 **별도 파일**로 남는다(`packaging/yakdong-rx.spec` 주석 「onedir」). LGPL이 요구하는 「사용자가 라이브러리를 바꿔 끼워 다시 쓸 수 있을 것」은 사용자가 `lxml`을 자기가 빌드한 것으로 교체할 수 있다는 점으로 충족되는 쪽이다(법 해석은 단정하지 않는다).
   - 조건으로 적어 둘 것: ① LGPL-2.1 전문과 iconv 저작권 표시를 고지 파일에 싣는다 ② iconv의 소스를 받을 곳(GNU libiconv 배포 주소)을 고지 파일에 적고, `lxml` 소스·빌드 레시피 위치(상류 저장소)를 함께 밝힌다 ③ 이 앱이 `lxml`을 수정하지 않은 상류 휠 그대로임을 적는다 ④ 이 앱의 MIT는 `lxml`·iconv 부분에는 미치지 않음을 한 줄 적는다.
2. **numpy 윈도우 휠 속 GCC 런타임 — GPL-3.0-or-later WITH GCC-exception-3.1.** `libscipy_openblas*.dll`(OpenBLAS·LAPACK 포함, BSD-3)에 GCC 런타임 라이브러리가 들어 있고 `numpy` `LICENSE.txt`가 그 원문을 싣는다. 「GCC 런타임 라이브러리 예외」는 GPL 호환 여부와 무관하게 이 런타임을 링크한 프로그램을 임의 라이선스로 배포하는 것을 허용한다. 조건: 원문(`LICENSE.txt`의 해당 절)을 고지에 싣는다. 맥 휠에만 있는 `libquadmath`(LGPL-2.1+)는 **윈도우 휠의 `LICENSE.txt`에는 없다**(조사 때 이름 목록 대조) — 윈도우 설치본 해당 없음.
3. **pydantic-core·watchfiles — 러스트 크레이트 묶음.** 휠의 CycloneDX 자료 목록상 대다수가 MIT·Apache-2.0·Unicode-3.0 등 허용형이고, pydantic-core에 `MIT OR Apache-2.0 OR LGPL-2.1-or-later`로 표기된 크레이트 1개가 있다. 이중 이상 선택형이므로 MIT/Apache 쪽을 고르면 LGPL 조건은 걸리지 않는다. 고지는 휠이 내부 정리한 문서(`licenses/LICENSE` 등)에 따르되, 크레이트별 원문이 휠에 다 들어 있지는 않다 — 011-N7이 고지 파일에 「이 부품은 러스트 크레이트를 포함하며 목록은 해당 휠의 `sboms/` 자료에 있다」고 적는 정도가 현실적(미확인 ⑨).
4. **cryptography 윈도우 휠 속 OpenSSL.** 휠은 OpenSSL을 정적으로 묶는다(`cryptography/hazmat/bindings/_rust.pyd`). OpenSSL 3.x는 Apache-2.0이다. 휠 자체의 `LICENSE.APACHE`·`LICENSE.BSD`가 같이 오지만 OpenSSL의 별도 표시는 휠에 없다 — 고지 파일에 「OpenSSL(Apache-2.0)을 포함」을 한 줄 넣는다.
5. **PyInstaller 부트로더 예외** — 3절 표 참고(GPL-2.0-or-later + 예외).

LGPL을 정적 연결로 보느냐 동적 연결로 보느냐에 따라 고지의 세부가 달라질 수 있으니, 011-N7이 고지 파일을 만들 때 위 ①의 조건 네 가지를 문장으로 싣고 확신이 서지 않으면 사용자가 교체할 수 있는 구조(onedir)라는 사실을 함께 적는다.

## 5. 고지 의무 정리 (011-N7 입력)

| 라이선스 | 이진 배포 때 의무 |
|---|---|
| MIT·MIT-0·BSD-3-Clause·BSD-2-Clause | 저작권 표시와 허가·조건 문구를 사본(문서 또는 같이 오는 자료)에 포함. BSD-3은 이진 재배포 때 「문서 및/또는 함께 제공되는 자료」에 재현을 명시. MIT-0은 의무 없음 |
| Apache-2.0 (tzdata·cryptography 선택지·dateutil 선택지) | 라이선스 사본 동봉, 변경 표시, NOTICE 파일이 있으면 유지 |
| PSF-2.0 (typing-extensions·Python) | 라이선스 사본·저작권 표시 포함 |
| OFL-1.1 (Pretendard) | 글꼴과 함께 원문 동봉(이미 `web/licenses/Pretendard-OFL.txt`) |
| LGPL-2.1 (lxml 속 iconv) | 4절 ① |
| GPL-3.0+ GCC 예외 (numpy 속 런타임) | 4절 ② — 원문 동봉 |
| GPL-2.0+ 부트로더 예외 (PyInstaller) | 예외 조항에 따라 앱은 MIT 유지. 고지에 한 줄 |
| Inno Setup License | `setup.exe`에 표시가 남아 있으면 충족 |

### 011-N7이 고지 파일을 만드는 길 (제안)

- **빌드 때 생성**한다 — 손으로 베끼지 않는다는 노드 지시대로. 윈도우 빌드의 `uv sync --locked ...` 직후 러너 환경에는 윈도우 휠이 실제로 깔려 있으므로, **그 환경의 `importlib.metadata`로 `dependencies`+`desktop` 닫힘만** 돌며 각 `dist-info`의 `License-File` 원문을 이어 붙이면 이 문서의 표와 동일한 윈도우 닫힘을 얻는다(`uv export --locked --no-dev --extra desktop --no-emit-project`로 닫힘 목록을 뽑아 대조). 맥 `.venv`는 윈도우 전용 부품(`pythonnet`·`clr-loader`·`tzdata`)이 없으므로 맥에서 만들면 안 된다.
- **원문이 없는 부품**(`proxy-tools`)과 **휠 밖에서 오는 것**(WebView2 SDK의 `LICENSE.txt`, Inno·PyInstaller 문구, iconv·OpenSSL 한 줄)은 저장소에 고정 문서(고정 조각 파일)로 두고 생성기가 이어 붙인다.
- **화면 부품**은 `npm ls --omit=dev --all`로 닫힘을 뽑아 `node_modules/<이름>/LICENSE*` 원문을 이어 붙인다(`package-lock.json`의 `license` 칸으로 표와 대조).
- 결과 파일은 `packaging/dist/yakdong-rx` 안(예: `licenses/THIRD_PARTY_NOTICES.txt`)과 설정 화면의 안내에서 열 수 있게 한다. `.iss`에는 `[Files]`로 싣기만 하고 자료 폴더 규칙(`[InstallDelete]` 등 금지)을 지킨다.
- `tools/public_scan.py`·`tools/installer_scan.py`와 충돌하는지 만든 뒤 돌려 확인한다.

## 6. GitHub가 `LICENSE`를 MIT가 아닌 「기타」로 읽는 원인

**확인된 사실** (`gh api repos/klarjk/yakdong-rx/license`):

```
license: { key: "other", name: "Other", spdx_id: "NOASSERTION" }   path: LICENSE, size: 1237
```

**원인(가장 유력):** `LICENSE` 끝에 MIT 원문과 별개인 한국어 문단이 붙어 있다.

```
...SOFTWARE.

---

이 라이선스는 **소스 코드에만** 적용됩니다. 함께 배포되는 처방 데이터의 출처와
이용 조건은 `docs/DATA-SOURCES.md`를 따릅니다.
```

- GitHub의 라이선스 인식 도구(licensee)는 파일 본문을 표준 라이선스 원문과 대조한다. 표준 MIT 원문에 덧붙은 이 구분선·한국어 문단이 원문과 어긋나는 글자 수를 만들어, 일치 기준(약 98% 유사도·길이 차 한도)을 넘는 것으로 보인다. 위쪽 MIT 원문 자체는 표준 문안과 같다(저작권 줄 `Copyright (c) 2026 klarjk`).
- 이 조사에서 **licensee를 직접 돌려 재현하지는 못했다**(로컬에 없음). 확정을 위한 검증 절차는 아래 「고치는 법」 뒤의 확인이다.
- `pyproject.toml`의 `license = { file = "LICENSE" }`·분류자 `License :: OSI Approved :: MIT License`는 GitHub 인식과 무관하다(웹의 「라이선스」 표시는 `LICENSE` 파일 본문으로만 정해진다).

**고치는 법(제안 — 이 노드는 고치지 않는다):**

1. `LICENSE`를 **표준 MIT 원문만** 남긴다(저작권 줄만 이 저장소 것).
2. 「소스 코드에만 적용」 문단은 `README.md` 「라이선스」 절(현재 `코드는 MIT입니다` 한 줄)과 `docs/DATA-SOURCES.md` 머리에 옮긴다. 처방 데이터(기본 서식)와 양식의 이용 조건이 MIT가 아니라는 사실은 그대로 문서에 남긴다.
3. 푸시한 뒤 `gh api repos/klarjk/yakdong-rx/license --jq .license`로 `mit`/`MIT`로 바뀌었는지 본다(반영에 수 분~지연이 있을 수 있다).
4. 그래도 「기타」면 원인이 이 문단이 아니라 다른 것(파일 앞의 보이지 않는 글자·줄바꿈 형식 등)이므로 `LICENSE`의 바이트를 표준 MIT 원문과 `diff`로 대조한다. 지금 MIT 본문은 표준 문안과 같게 읽힌다(바이트 대조는 하지 않았다).

## 7. 미확인 항목

| # | 항목 | 닫는 법 |
|---|---|---|
| ① | 실제 묶인 파이썬 부품 목록(산출 폴더) — 선택 부품·`setuptools`·`packaging` 등 | 윈도우 빌드 산출 폴더 목록을 011-N7에서 한 번 대조 |
| ② | `clr-loader` 라이선스 — PyPI 칸이 비어 있어 휠 `licenses/`와 저장소로 확인 | 011-N7 생성기가 휠 안 원문을 그대로 싣게 한다 |
| ③ | `proxy-tools` 원문 | 상류 저장소의 저작권자 줄 확인 후 고정 조각으로 |
| ④ | Tailwind 생성 CSS의 고지 필요 여부 | 일반적으로 생성 결과는 대상 아님 — 확정은 안 함 |
| ⑤ | WebView2 부트스트래퍼 사용 약관 원문 | Microsoft 약관 페이지 확인(재배포 허용 문구) |
| ⑥ | VC++ 런타임 재배포 약관 원문 | 같은 방식 |
| ⑦ | `Korean.isl` 번역 파일 별도 라이선스 | Inno Setup 패키지 배포 문서 확인 — 없으면 Inno 본 라이선스로 읽음 |
| ⑧ | lxml 윈도우 휠의 iconv 연결 방식(정적/동적) | 휠 안 DLL 목록·빌드 로그 — 지금은 번들이라는 문구까지 |
| ⑨ | 러스트 크레이트 개별 고지 | 각 휠 `sboms/*.cyclonedx.json`을 고지 파일에 첨부 |
| ⑩ | GitHub `LICENSE` 인식 원인의 재현 | 6절 고치기 뒤 `gh api`로 확인 |
