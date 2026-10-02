# 데스크톱 패키징 방식 조사 (001-N13)

조사일 2026-10-02. 전제는 DEV_PLAN-001 `## 목표` 표 — 윈도우만 배포 · setup.exe · GitHub 윈도우
러너 빌드 · 코드 서명 없음. 안쪽은 지금의 FastAPI 서버(`127.0.0.1` 고정)를 그대로 둔다.
출처 표기는 1차(공식 문서·릴리스·소스 저장소·패키지 레지스트리)와 2차(커뮤니티·블로그)를 구분했다.
**윈도우 실기에서 돌려 본 것은 없다**(이 조사는 맥에서 문서·메타데이터만 열람했다). 설치본 크기와
백신 오탐은 실측하지 못해 "미확인"으로 남긴 곳이 있다.

## 1. 후보와 확인한 버전

| 후보 | 구성 | 확인한 버전(날짜) | 출처 |
|---|---|---|---|
| A | pywebview + PyInstaller + Inno Setup | pywebview 6.2.1(2026-04-15) · PyInstaller 6.22.3(2026-09-12) · pythonnet 3.2.0(2026-09-29) · Inno Setup 6.7.3(2026-05-26) | PyPI JSON(`pypi.org/pypi/pywebview/json`, `/pyinstaller/json`, `/pythonnet/json`) · pywebview GitHub 릴리스 API · pyinstaller.org/en/stable/CHANGES.html · jrsoftware.org/isdl.php |
| B | Tauri 2 + 파이썬 서버 동반 실행(PyInstaller로 묶은 실행 파일을 sidecar로) + NSIS | tauri 2.12.1 안정판(2026-09-30). 3.0.0-alpha.4(2026-10-01)가 따로 나오는 중 | crates.io API(`crates.io/api/v1/crates/tauri`) · v2.tauri.app |
| C | Electron + 파이썬 서버 동반 실행 + (electron-builder의 NSIS) | Electron 44.5.1(2026-09-30) · electron-builder 26.17.0(2026-09-26) | GitHub 릴리스 API(electron/electron, electron-userland/electron-builder) |

세 후보 모두 **파이썬 서버를 윈도우 실행 파일로 묶는 단계(PyInstaller류)가 필요하다**는 점이 구조상
핵심이다. A는 창 라이브러리가 같은 파이썬 프로세스 안에 있고, B·C는 창을 띄우는 쪽(Rust·Node)과 서버(파이썬)가
**두 프로세스**가 된다. (B·C에서 파이썬을 PyInstaller 대신 윈도우용 임베디드 파이썬 배포본으로 싣는 길도 있으나
이번에 1차 출처를 확인하지 않았다 — 미확인.)

러너 이미지(`windows-latest` = Windows Server 2025, 이미지 20260922.270.2)에는 Python 3.12.10(기본)·3.14.7,
Node 22.23.2, Rust 1.98.1, **Inno Setup 6.7.1**, WiX 3.14.1이 깔려 있다. **NSIS는 목록에 없다**(출처:
`github.com/actions/runner-images` · `images/windows/Windows2025-Readme.md`). 프로젝트의 `requires-python`은
`>=3.12`라 러너 기본 파이썬과 맞는다.

## 2. 비교 기준 ①~⑨

### ① 파이썬 코어를 고치지 않고 쓰는가

- **A** — 파이썬 안에서 uvicorn을 스레드로 띄우고 같은 프로세스에서 `webview.create_window(url)`을 연다. 코어 코드는
  그대로고 **실행기 파일 하나만 새로 쓴다.** `webview.start()`의 인자에 `http_server`·`private_mode`(기본 `True` — 쿠키·
  로컬 저장소를 남기지 않음)·`storage_path`가 있다(출처: `webview/__init__.py` 소스, r0x0r/pywebview master).
- **B·C** — 서버는 별도 실행 파일로 두고 셸이 띄운다. 코어 코드는 그대로이나 **서버를 단독 실행 파일로 만드는
  진입점**(포트 선택·종료 신호·부모 감시)이 새로 필요하다. 이 진입점은 A에서도 필요한 것의 부분집합이다.
- 현재 서버: `app.py`에 `lifespan`(기동 게이트·기동 백업), `TrustedHostMiddleware`(`config.ALLOWED_HOSTS`), 같은 출처
  검사 미들웨어가 있다. 이 셋은 어느 후보에서도 손대지 않고 쓸 수 있으나 **출처 검사는 창이 서버 주소를 직접 열 때만
  통과한다**(아래 §3 보안).

### ② 윈도우 10·11에서 추가 설치 없이 뜨는가 (WebView2)

- Microsoft: 평가판 런타임은 "Windows 11에 포함될 것"이고, **"대다수 윈도우 10 기기에는 이미 설치돼 있으나 일부는 없다"**,
  앱이 설치 때 확인해 없으면 설치하길 권한다(출처: learn.microsoft.com/microsoft-edge/webview2/concepts/distribution, 문서 갱신 2026-09-14).
  부트스트래퍼는 약 2MB, 인터넷이 필요하다. 오프라인 설치기도 있다. 고정 버전은 250MB 이상(같은 문서).
- **A** — pywebview는 윈도우에서 `edgechromium` → `mshtml` 순으로 고르고, **런타임이 없으면 IE11 기반 MSHTML(deprecated)로
  조용히 떨어진다**(출처: pywebview.flowrl.com/guide/web_engine.html). 따라서 `gui='edgechromium'`을 고정하고 런타임 없음을
  설치 단계에서 막아야 한다. 추가로 pythonnet(.NET Framework 4.6.2)에 기댄다 — 4.6.2는 윈도우 10·11 기본 포함이라는
  것은 학습 지식이며 이번에 출처를 열지 않았다(미확인). pythonnet 3.2.0은 cp311~cp315 휠이 있다(PyPI). pywebview 6.2.1의
  PyPI 분류자는 파이썬 3.13까지 표기한다.
- **B** — Tauri는 WebView2를 쓰고 "윈도우 10 1803 이상·윈도우 11에는 미리 깔려 있다"고 적는다(출처: v2.tauri.app/start/prerequisites).
  설치 프로그램이 `downloadBootstrapper`(기본, 크기 증가 없음)·`embedBootstrapper`(약 +1.8MB)·`offlineInstaller`(약 +127MB)·
  `fixedVersion`(약 +180MB) 중 고른 방식으로 런타임을 설치한다(출처: v2.tauri.app/distribute/windows-installer). 즉 **런타임
  설치가 설치기에 내장돼 있다.**
- **C** — Electron은 자체 Chromium을 싣는다 → WebView2 불필요. 윈도우 10 이상, x64·arm64(출처: electron README v44.5.1).

### ③ 설치본 크기

- **측정하지 못했다(미확인).** 확인된 것만 적는다.
- Electron 44.5.1의 윈도우 x64 런타임 압축 파일이 **약 158MB**(GitHub 릴리스 자산 `electron-v44.5.1-win32-x64.zip`). 설치기는 압축으로
  이보다 작아지나 수치는 미확인.
- Tauri는 시스템 WebView2를 쓰므로 셸 자체는 작다. 문서가 "기본으로 매우 작은 바이너리"라고만 적고 숫자는 없다
  (v2.tauri.app/concept/size, 숫자 미확인).
- 파이썬 서버 묶음은 **세 후보 공통**이며 이 프로젝트에서는 `pandas`·`lxml`·`openpyxl` 때문에 커질 가능성이 높다(추정, 미측정).
  크기 차이를 가르는 것은 셸이 아니라 이 묶음이다 — 001-N18 골격 설치본에서 실측하는 것이 빠르다.

### ④ 서명 없는 실행 파일의 백신 오탐·첫 실행 경고

- **서명이 없을 때 윈도우 반응은 후보와 무관하다**(어느 후보든 서명 없는 setup.exe와 그 안의 실행 파일이다).
  - SmartScreen: 서명 없음은 **"Windows protected your PC" 경고, 사용자가 「Run anyway」를 눌러야 실행**되고, 기업 정책이
    계속 진행 자체를 막을 수 있다. 서명하지 않은 파일은 **새 판마다 평판이 0에서 다시 쌓인다.** EV 인증서도 더는 SmartScreen을
    우회하지 못한다(출처: learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation, 갱신 2026-08-17).
  - **Smart App Control(윈도우 11)** — "서명이 없거나 서명이 잘못된 앱은 신뢰할 수 없다고 보고 차단한다", **앱별로 예외를 둘 방법이
    없다**, 끄는 것만 가능(출처: support.microsoft.com Smart App Control FAQ). SmartScreen 문서도 "서명 없는 파일은 긍정 평판이
    없으면 차단하며 인터넷에서 받지 않은 모든 실행 파일에 적용된다"고 적는다. **켜져 있는 PC에서는 「추가 정보 → 실행」 안내가 통하지 않는다.**
    새 윈도우 11 설치에서 기본으로 켜지는지 여부는 FAQ에서 명확히 확인하지 못했다(미확인). 이 PC가 켜져 있는지는 원장님 PC에서 보면 안다.
  - 서명 비용: Microsoft Artifact Signing(구 Trusted Signing) 월 $9.99부터, GitHub Actions 연동, 신원 검증 필요(같은 SmartScreen 문서). 개인·한국 거주
    사업자 신청 가능 여부는 미확인.
- **PyInstaller 오탐** — 1차 문서(6.22.3 변경 이력)에 "백신 간섭"으로 인한 빌드 실패 재시도·DLL 잠김 완화가 있을 뿐
  오탐 대응 지침은 찾지 못했다. 2차 출처(pythonguis.com FAQ, GitHub 이슈 #6754·토론 #5877)는 **onefile이 임시 폴더에 풀어 실행하는 방식이
  악성코드 패턴과 비슷해 오탐이 많고, onedir 사용·최신 부트로더·서명이 완화책**이라고 한다. 이번 조사에서 **PyInstaller 실행 파일이 실제로 어느 백신에 걸리는지는
  재현하지 못했다(미확인).** onefile은 6.22.x에서 부모 프로세스 검증이 추가돼 동작이 바뀐 구간이 있다(변경 이력).
- **Tauri·Electron의 오탐 실태**는 1차 출처를 찾지 못했다(미확인). Rust 바이너리·Electron 모두 서명 없는 설치기는 SmartScreen·SAC에서 같은 취급이다.
  단 B의 sidecar는 PyInstaller 산출물이라 **B는 A의 오탐 위험을 그대로 포함하고 서명 없는 실행 파일이 하나 더 많다.**

### ⑤ GitHub 윈도우 러너에서 빌드가 끝나는가

- 러너에 Python 3.12·Node·Rust·Inno Setup이 이미 있다(위 §1). **A**: `uv`/pip → PyInstaller → `ISCC.exe`(Inno Setup 컴파일러) — 러너 기본 도구만으로 가능해 보이나
  **실제로 돌려 본 적은 없다(미확인).** **B**: Rust·Node·PyInstaller·Tauri CLI, NSIS는 러너 목록에 없어 Tauri 번들러가 가져와야 하는데 그 동작은
  이번에 확인하지 않았다(미확인). 다만 문서가 "NSIS는 다른 OS에서도 교차 컴파일되지만 MSI는 윈도우에서만"이라 적는다. **C**: Node만으로 가능, electron-builder가 NSIS를 직접 받아 쓴다(미확인).
- 빌드 단계 수: A < C < B(B는 Rust 빌드가 얹힘).

### ⑥ 두 번 실행 막기 · 창을 닫으면 서버도 끝나기

- **A** — 창 닫기와 서버 종료가 **같은 프로세스**라 `webview.start()`가 반환되면 uvicorn 스레드를 멈추고 끝내면 된다. 서버 고아 프로세스 문제가 구조상 없다.
  두 번 실행 막기는 pywebview에 내장 기능이 있는지 이번에 확인하지 못했다(미확인). **직접 만들어야 한다** — 윈도우 이름 있는 뮤텍스(ctypes) 또는
  고정 포트 점유로 판정하고 기존 창을 앞으로 올리는 방식(설계 사항, 검증 안 함).
- **B** — 단일 인스턴스 플러그인이 윈도우 지원이다. **둘째 실행 시 첫 창을 앞으로** 올리는 콜백(공식 문서는 윈도우 동작 상세는 안 적음; 플러그인은 가장 먼저 등록해야 함,
  v2.tauri.app/plugin/single-instance). **창을 닫을 때 PyInstaller sidecar가 안 죽는 문제가 알려져 있다** — onefile PyInstaller는 부모·자식 두 프로세스를 만들고 `child.kill()`이
  한쪽만 죽인다(tauri 이슈 #11686, 2024-11-14, tauri-plugin-shell 2.0.2, **"not planned"로 닫힘**). 우회로는 서버가 부모 PID를 감시해 스스로 종료하는 스레드, 프로세스 트리 종료, 윈도우 Job Object(2차 출처: 이슈 #14360·토론 #3273).
  Tauri 문서는 sidecar 종료 방법을 다루지 않는다(v2.tauri.app/develop/sidecar).
- **C** — `app.requestSingleInstanceLock()`와 `second-instance` 이벤트가 공식 API다(electronjs.org/docs/latest/api/app). 윈도우에서 시스템 종료·로그오프로 닫힐 때는 이벤트가 안 나온다. 자식 프로세스 종료는 Node `child_process`로 직접
  처리하며 PyInstaller onefile이면 B와 같은 이중 프로세스 문제가 생길 수 있다(추정; onedir로 피할 수 있음).

### ⑦ 발행한 xlsx를 엑셀로 여는 경로

- 파이썬 서버가 `os.startfile(path)`를 부르면 윈도우 연결 프로그램으로 열린다(윈도우 전용, 비동기; docs.python.org/3/library/os.html#os.startfile). **세 후보 공통으로 코어 쪽에서 쓸 수 있다**
  — 이 경로는 후보와 무관하고, `CLAUDE.md`의 "OS 명령 직접 호출 금지(브라우저는 `webbrowser`)" 규약은 xlsx 열기에 맞는 표준 함수가 없어 ADR-002가 예외·분기를 문서화해야 한다.
- Tauri·Electron이 셸 쪽에서 여는 API(opener 플러그인·`shell.openPath`)는 이번에 1차 출처를 열지 않았다(미확인). 코어에서 `os.startfile` 하면 필요 없다.
- 맥 개발 실행에서는 `os.startfile`이 없으므로(`AttributeError`) 개발용 분기가 필요하다 — 맥은 개발·시험용 실행만이라는 전제와 맞춘다.

### ⑧ 설치 프로그램 도구와 제거해도 자료 폴더가 남는 설정

| 도구 | 확인한 것 | 자료 폴더 보존 |
|---|---|---|
| **Inno Setup 6.7.3** (A) | 러너에 6.7.1 사전 설치. 라이선스 본문은 "상업 목적 포함 누구나 어떤 목적으로든 사용 허가"(github.com/jrsoftware/issrc license.txt). 홈페이지는 상업 사용자에게 라이선스 구매를 "요청"하는 문구(isinfo.php). Inno Setup 7이 별도로 언급되나 조건은 미확인. | 제거 시 삭제는 설치기가 설치한 파일과 `[UninstallDelete]`로 적은 것뿐이라 **자료 폴더를 설치 폴더 밖(예: 사용자 문서·앱데이터)에 두면 남는다**(학습 지식, 이번에 문서로 재확인 안 함 — 미확인). |
| **NSIS (Tauri 번들)** (B) | Tauri가 `-setup.exe`를 만든다. 설치 범위 `currentUser`(관리자 권한 불필요)·`perMachine`·`both`. | 제거 화면에 **"애플리케이션 데이터 삭제하기" 체크박스**가 있고, 체크할 때만 `$APPDATA\<식별자>`·`$LOCALAPPDATA\<식별자>`를 지운다(소스 `installer.nsi`, Korean.nsh의 `deleteAppData`). 체크하지 않으면 남는다. 지우는 위치가 이 두 폴더로 고정이라 자료 폴더를 그 밖에 두면 체크해도 안 지워진다. |
| **electron-builder NSIS** (C) | 26.17.0. NSIS 옵션(`deleteAppDataOnUninstall` 등) 1차 문서를 열지 못했다 | 미확인 |
| **MSIX** | 서명이 필요하다. 자체 서명이면 **사용자가 인증서를 신뢰 저장소에 넣어야** 설치된다(learn.microsoft.com/windows/msix/package/create-certificate-package-signing). 서명 없는 배포와 맞지 않는다. | — (후보에서 제외) |
| **WiX/MSI** (Tauri 선택지) | 윈도우에서만 빌드, WiX 3. 러너에 WiX 3.14 있음. | 미확인 |

### ⑨ 한국어 설치 화면

- **Inno Setup** — `Korean.isl`이 **공식 번역 목록에 있다**(6.5.0 이상, 번역자 VenusGirl; jrsoftware.org/files/istrans 및 issrc 저장소 `Files/Languages/Korean.isl` 438줄). 6.7.x에 쓸 수 있다고 적힌 것은 "6.5.0+"까지이며 6.7.3에서 동작한 것은 실행해 보지 않았다.
- **Tauri NSIS** — 번들러가 `Korean.nsh`를 내장한다(`nsis/mod.rs`의 `"korean"`). 설정 `languages: ["Korean"]`·`displayLanguageSelector`로 지정한다. 운영체제 언어를 따르되 목록에 없으면 첫 언어를 쓴다(v2.tauri.app/reference/config).
- **electron-builder** — 설치기 메시지 파일에 `ko` 문구가 일부 있다(`messages.yml`). 설치 화면 전체의 한국어 지원 수준은 미확인.

## 3. 후보별 보안·구조 메모 (ADR-002가 쓸 재료)

- **출처(Origin) 검사와 앱 창.** `app.py`의 쓰기 검사는 `Sec-Fetch-Site: same-origin` 또는 `Origin == 자기 자신`일 때만 통과한다. 창이 `http://127.0.0.1:<포트>`를 직접 열면(A) 통과한다.
  B에서 창이 Tauri 기본 출처(자체 스킴)로 화면을 열고 서버를 부르면 **교차 출처로 막힌다** — 창이 서버 주소를 열거나 미들웨어를 바꿔야 한다(추론, 실행 확인 안 함). C도 `loadURL('http://127.0.0.1:…')`면 A와 같다.
- **같은 PC의 다른 프로그램이 API를 두드리는 경로.** 세 후보 모두 로컬 포트를 연다는 점이 같다. 임의 포트 + 실행마다 만드는 토큰을 서버·창이 공유하는 방식은 A에서 가장 단순하다(같은 프로세스). B·C는 sidecar 인자·환경 변수로 전달해야 한다(설계 사항).
- **파이썬 서버의 윈도우 파일 잠금**(001-N3이 당겨 놓은 윈도우 분기)은 후보와 무관하다.
- **서버 묶음 형태.** onedir를 권한다 — onefile은 임시 폴더 풀기 때문에 시작이 느리고 백신 오탐이 많다는 2차 보고가 있으며 B·C에서는 이중 프로세스 문제를 만든다(출처: PyInstaller 6.22.3 변경 이력의 onefile 부모 검증 · 2차 보고, `pyinstaller.org/en/stable/operating-mode.html`은 429로 못 열었다 — 미확인).
- **유지 비용.** B는 Rust 도구 사슬이 새로 들어와 이 저장소의 언어가 셋(Python·TS·Rust)이 된다. C는 Node 런타임이 앱에 실린다.

## 4. 한눈에

| 기준 | A pywebview+PyInstaller+Inno | B Tauri+sidecar+NSIS | C Electron+서버+NSIS |
|---|---|---|---|
| ① 코어 무수정 | 예(실행기 1개 추가) | 예(서버 진입점 추가) | 예(서버 진입점 추가) |
| ② 추가 설치 | WebView2 필요, 설치기에서 처리 직접 구현, 없으면 IE11로 추락 → 고정 필요 | 설치기가 처리(옵션 내장) | 불필요(Chromium 동봉) |
| ③ 크기 | 미실측(서버 묶음이 지배) | 미실측(셸 작음 + 서버 묶음) | 셸 약 158MB(zip) + 서버 묶음 |
| ④ 서명 없는 경고 | 공통(SmartScreen·SAC) + PyInstaller 오탐 위험 | 공통 + PyInstaller 오탐 위험 | 공통(PyInstaller를 쓰면 같은 위험) |
| ⑤ 러너 빌드 | 러너 기본 도구로 가능해 보임(미실행) | Rust·NSIS 단계 추가(미실행) | Node만(미실행) |
| ⑥ 이중 실행·종료 | 이중 실행 막기 직접 구현, 종료는 단일 프로세스라 단순 | 이중 실행 플러그인 있음, sidecar 종료 문제 알려져 있음 | 이중 실행 API 있음, 자식 종료는 직접 |
| ⑦ xlsx 열기 | `os.startfile` | `os.startfile`(코어) | `os.startfile`(코어) |
| ⑧ 제거 시 자료 | 자료를 설치 폴더 밖에 두면 보존 | 체크박스 선택식, 위치 고정 | 미확인 |
| ⑨ 한국어 | 공식 번역 파일 | 번들러 내장 | 부분 확인 |

## 5. 권고

**권고안 — A: pywebview + PyInstaller(onedir) + Inno Setup.**

- 창과 서버가 한 프로세스라 ⑥의 가장 어려운 부분(서버 고아·이중 프로세스)이 구조에서 사라지고, 기존 `app.py` 출처 검사가 그대로 통한다. 언어가 파이썬·TS 둘로 유지된다(Rust·Node 런타임 동봉 없음).
- 러너에 Python 3.12와 Inno Setup이 미리 깔려 있고, 한국어 설치 화면 파일이 공식 번역에 있다.
- 약점은 둘이며 둘 다 막을 수 있다. WebView2가 없을 때 IE11로 떨어지는 것(`gui` 고정 + 설치기에서 2MB 부트스트래퍼 확인·설치), 이중 실행 막기를 직접 만들어야 하는 것.

**차선 — B: Tauri 2 + sidecar + NSIS.** 설치기가 WebView2·한국어·제거 시 자료 삭제 선택을 내장해 설치 쪽은 가장 낫다. 반면 sidecar 종료 문제가 "not planned"로 닫혀 있고 Rust 사슬이 추가된다. A의 WebView2·이중 실행 직접 구현이 부담으로 드러나면 갈아탈 후보다.

C(Electron)는 WebView2가 필요 없다는 한 가지 이점이 있으나 설치본이 가장 크고(셸만 약 158MB zip) 서버는 어차피 따로 묶어야 한다.

## 6. ADR-002(001-N16)에서 정해야 할 미결 사항

1. **서명 없는 배포 전제 재검토.** Smart App Control이 켜진 윈도우 11 PC는 「추가 정보 → 실행」이 없고 서명 없는 설치본·실행 파일이 막힌다. 원장님 PC의 SAC 상태 확인, 막히면 서명(Artifact Signing 월 $9.99~, 신청 자격 미확인)을 할지, 사용자에게 SAC 해제 안내를 줄지.
2. 서버 포트 — 고정/임의, 실행마다 토큰을 둘지(같은 PC 다른 프로그램 방어 범위).
3. 두 번 실행 막기 방식(이름 있는 뮤텍스 vs 포트 점유)과 둘째 실행 때 기존 창을 앞으로 올리는 방법.
4. 창 닫을 때 종료 순서 — 서버 종료 → 종료 백업 시점(001-N3 백업과의 관계).
5. WebView2 없음 처리 — 설치기에서 확인·설치(부트스트래퍼 동봉 vs 내려받기), 앱 기동 시 재확인, 설치 없이 IE11 대체로 안 떨어지게 `gui` 고정.
6. 자료 폴더 위치(설치 폴더 밖: 사용자 문서 vs 앱 데이터)와 제거 시 보존. Inno Setup 쪽 제거 동작을 문서로 재확인(이번에 미확인).
7. 설치 범위(현재 사용자 / 모든 사용자) — 관리자 권한 유무와 새 판 덮어쓰기 때 실행 중 앱 처리.
8. 스키마 파일·정적 화면 파일을 PyInstaller 묶음에 싣는 방법(`add-data`), onedir 폴더 구조.
9. 파이썬 버전 고정(러너 기본 3.12.10 vs 3.14.x). pywebview 6.2.1의 분류자는 3.13까지다.
10. 개발용 맥 실행에서 `os.startfile` 부재 처리와 `CLAUDE.md`의 "운영체제 명령 직접 호출 금지" 문구 갱신.
11. PyInstaller 오탐 실측 계획 — 골격 설치본(001-N18)을 윈도우 Defender에 통과시켜 보는 항목을 001-N19에 넣을지.
12. 설치본 크기 실측 기준(pandas 제거 가능성 포함) — 크기가 문제면 의존성 정리를 고려.

## 출처 목록

- https://pypi.org/pypi/pywebview/json · https://pypi.org/pypi/pyinstaller/json · https://pypi.org/pypi/pythonnet/json
- https://api.github.com/repos/r0x0r/pywebview/releases · https://raw.githubusercontent.com/r0x0r/pywebview/master/webview/__init__.py
- https://pywebview.flowrl.com/guide/web_engine.html · /guide/freezing.html · /guide/installation.html
- https://pyinstaller.org/en/stable/CHANGES.html
- https://crates.io/api/v1/crates/tauri · https://api.github.com/repos/tauri-apps/tauri/releases
- https://v2.tauri.app/distribute/windows-installer/ · /develop/sidecar/ · /plugin/single-instance/ · /reference/config/ · /start/prerequisites/ · /concept/size/
- https://raw.githubusercontent.com/tauri-apps/tauri/dev/crates/tauri-bundler/src/bundle/windows/nsis/installer.nsi · `.../languages/Korean.nsh` · `.../nsis/mod.rs`
- https://github.com/tauri-apps/tauri/issues/11686 (2차 참고: #14360, 토론 #3273)
- https://api.github.com/repos/electron/electron/releases/latest · https://raw.githubusercontent.com/electron/electron/main/README.md · https://www.electronjs.org/docs/latest/api/app
- https://api.github.com/repos/electron-userland/electron-builder/releases/latest · `templates/nsis/messages.yml`
- https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution
- https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation
- https://support.microsoft.com/en-us/windows/security/threat-malware-protection/smart-app-control-frequently-asked-questions
- https://learn.microsoft.com/en-us/windows/msix/package/create-certificate-package-signing
- https://jrsoftware.org/isdl.php · https://jrsoftware.org/files/istrans/ · https://raw.githubusercontent.com/jrsoftware/issrc/main/license.txt · `Files/Languages/Korean.isl`
- https://github.com/actions/runner-images · https://raw.githubusercontent.com/actions/runner-images/main/images/windows/Windows2025-Readme.md
- https://docs.python.org/3/library/os.html#os.startfile
- 2차(오탐): https://www.pythonguis.com/faq/problems-with-antivirus-software-and-pyinstaller/ · https://github.com/pyinstaller/pyinstaller/issues/6754
