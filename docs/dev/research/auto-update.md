---
title: 자동 업데이트 조사 — 서명 없는 설치본의 무인 갱신·검증 방식
status: research
created: 2026-11-25
project: yakdong-rx
tags: [research, auto-update, DEV_PLAN-006]
---

# 자동 업데이트 조사 (006-N6)

확인일은 모두 2026-11-25다. 1차 출처(공식 문서·저장소·릴리스 노트)로 확인한 것만 사실로 적고, 그렇지 못한 것은 "확인 못 함"이라 표시했다. 이 문서는 사실과 근거를 모은 것이고 무엇을 채택할지는 정하지 않는다(006-N8 몫).

## 결론 먼저

1. **무인 덮어 설치 자체는 문서상 가능하다.** Inno Setup은 /VERYSILENT`} /SUPPRESSMSGBOXES 등으로 창 없이 돌고, PrivilegesRequired=lowest면 관리자 권한 요청(UAC)을 하지 않는다. 단 AppMutex가 걸린 상태(앱이 떠 있음)에서 무인 모드가 어떻게 끝나는지는 문서에 없다 — 실측 대상이다(006-N7).
2. **현재 설치 스크립트에 문서와 어긋난 부분이 하나 있다.** ADR-002 7-5는 "CloseApplications는 쓰지 않는다"고 하지만 .iss에 그 지시어가 없고 기본값은 yes다. 문서상 무인 모드의 기본 동작은 "파일을 쓰는 프로그램을 늘 닫고 다시 시작"이다. 명령행 /NOCLOSEAPPLICATIONS /NORESTARTAPPLICATIONS로 끌 수 있다(`1).
3. **SmartScreen은 앱이 직접 받은 파일에는 걸리지 않을 가능성이 크지만, Smart App Control(SAC)은 별개다.** 출처 표시(Mark of the Web, MotW)는 받는 프로그램이 직접 붙여야 생기고, 붙어 있어도 cmd.exe·PowerShell 같은 셸 밖 실행은 검사를 건너뛴다는 것이 Microsoft 소속 보안 엔지니어의 글이다(2차). 반면 SAC는 MotW와 무관하게 모든 실행 코드의 신뢰·서명을 본다(Microsoft 1차 문서). 서명 없는 새 판은 판마다 평판이 0이라 SAC가 켜진 PC에서는 막힐 수 있고, **GitHub 러너는 윈도우 서버라 이것을 재현할 수 없다**(`2).
4. **GitHub 릴리스는 인증 없이 읽을 수 있다.** 다만 REST API는 IP당 시간당 60회다. 고정 이름의 작은 판 정보 파일을 releases/latest/download/〈파일명〉 주소로 읽으면 API 한도를 쓰지 않는 길이 있다(`3). 현재 빌드 워크플로는 릴리스를 만들지 않고 Actions 산출물만 올리므로 릴리스 게시 단계가 새로 필요하다.
5. **검증 방식은 "게시 계정이 뚫렸을 때"가 갈림길이다.** 체크섬만은 계정이 뚫리면 같이 바뀌어 막는 것이 없다. GitHub 산출물 증명은 "이 저장소의 워크플로가 만든 파일"을 보증하지, 워크플로를 고칠 수 있는 공격자는 못 막는다. 계정 밖에 보관한 열쇠로 서명하는 방식(앱에 심은 공개 열쇠 서명, TUF)만 계정 탈취만으로는 위조가 안 된다. 비교는 `4.
6. **기성 부품은 이 구성에 그대로 맞는 것이 없다.** WinSparkle은 살아 있고 Ed25519를 쓰지만 화면 창이 뜨는 구조다. tufup은 Inno 설치기를 거치지 않고 파일을 덮어쓰는 방식이고 의존 라이브러리 판이 낡았다(`5).
7. **실측이 필요한 갈래는 `7**에 모았다.

## 1. Inno Setup 무인 인자와 PrivilegesRequired=lowest·AppMutex

현재 상태: packaging/yakdong-rx.iss는 PrivilegesRequired=lowest, AppMutex=yakdong-rx-single-instance, 고정 AppId, DisableDirPage=yes, [Run] ... postinstall skipifsilent다. 러너의 Inno Setup은 6.7.1이다(러너 이미지 목록). Inno 6의 최신은 6.7.4(2026-10-28), Inno 7은 7.1.1(2026-10-28)이 "권장"으로 올라 있다 — 판을 올릴지는 이 조사 범위 밖이다.

| 항목 | 문서가 말하는 것 | 이 프로젝트에 닿는 점 |
|---|---|---|
| /SILENT vs /VERYSILENT | 둘 다 마법사 창이 없다. /SILENT는 진행 창을 보이고 /VERYSILENT는 진행 창도 숨긴다. 오류 메시지 상자와 시작 확인(/SP-로 끔)은 그대로다 | 사람 손이 없으려면 /VERYSILENT /SP- + 아래 /SUPPRESSMSGBOXES |
| /SUPPRESSMSGBOXES | 무인 모드에서만 유효. 기본 응답: 덮어쓰기 확인 아니오, 중단/재시도는 중단(Abort), 재시도/취소는 취소 등. **억제할 수 없는 상자**가 있다 — 명령행을 읽기 전의 오류, [Code]의 MsgBox·TaskDialogMsgBox(억제 가능한 SuppressibleMsgBox를 써야 한다) | 현재 .iss는 SuppressibleMsgBox를 쓴다(WebView2 설치 실패 알림) — 맞는 선택 |
| /NORESTART · /NOCANCEL · /LOG="경로" | 재시작 안 함, 취소 단추 막음, 지정한 경로에 기록(있으면 덮어쓰고, 못 만들면 중단) | 로그 경로는 사용자 폴더 밖 임시 자리가 안전. 로그 내용에 환자 정보는 없으나 형식은 "기계가 읽도록 설계되지 않음"(문서) |
| /CLOSEAPPLICATIONS · /NOCLOSEAPPLICATIONS · /RESTARTAPPLICATIONS · /NORESTARTAPPLICATIONS | 존재한다. CloseApplications 지시어는 기본 yes이고 "무인 모드면 닫고 다시 시작하되, 명령행으로 막지 않았을 때"다(Restart Manager 사용) | **.iss에 CloseApplications가 없어 기본 yes다.** ADR-002 7-5와 어긋난다(`6). 명령행에 /NOCLOSEAPPLICATIONS /NORESTARTAPPLICATIONS를 명시하는 길이 문서에 있다 |
| 종료 코드 | 0 성공, 1 초기화 실패, 2 시작 전 취소, 3·4 치명 오류, 5 설치 중 취소/Abort, 7 "설치 준비 단계가 진행 불가로 판단", 8 같은 이유+재시작 필요. 앞으로 코드가 늘 수 있어 "0이 아니면 완료 아님"으로 처리하라고 한다 | 실패 처분(성공 조건 11)은 "0이 아님 = 실패"로 모으면 된다 |
| PrivilegesRequired=lowest | 관리자 권한을 요청하지 않고 "항상 비관리자 설치 모드"로 돈다(관리자 계정에서 시작해도) | 무인 갱신에 UAC 창이 없다는 것의 근거 |
| UsePreviousAppDir · UsePreviousTasks | 둘 다 기본 yes — 같은 앱이 이미 있으면 이전 설치 폴더·작업 선택(바탕화면 아이콘)을 기본값으로 쓴다 | 덮어 설치가 같은 폴더로 가고 바탕화면 아이콘 선택이 유지될 것으로 읽힌다. 무인에서 실제로 그런지는 실측(`7) |
| AppMutex | 설치·제거 시작 때 이름 있는 뮤텍스를 확인해 있으면 "앱을 닫고 확인을 누르세요"를 보인다. 이름 비교는 대소문자를 구분. 뮤텍스는 프로세스가 끝나면 OS가 푼다 | **무인 모드에서 이 상자가 어떻게 되는지 문서에 없다.** /SUPPRESSMSGBOXES의 기본 응답 목록에 AppMutex 상자가 없다 → 실측(`7) |
| [Run] ... skipifsilent | 무인 설치에서는 설치 후 앱 실행 항목이 건너뛰어진다(postinstall skipifsilent 지정) | 새 판을 띄우는 일은 설치기가 아니라 앱 쪽 몫이다 |

출처: https://jrsoftware.org/ishelp/topic_setupcmdline.htm · https://jrsoftware.org/ishelp/topic_setupexitcodes.htm · https://jrsoftware.org/ishelp/topic_setup_appmutex.htm · https://jrsoftware.org/ishelp/topic_setup_privilegesrequired.htm · https://jrsoftware.org/ishelp/topic_setup_closeapplications.htm · https://jrsoftware.org/ishelp/topic_setup_usepreviousappdir.htm · https://jrsoftware.org/ishelp/topic_setup_useprevioustasks.htm · 개정 이력 https://jrsoftware.org/files/is6-whatsnew.htm · 내려받기 https://jrsoftware.org/isdl.php · 러너 이미지 https://github.com/actions/runner-images/blob/main/images/windows/Windows2025-Readme.md (모두 2026-11-25 확인)

개정 이력에서 이 조사와 직접 닿는 항목: 6.7.4가 RedirectionGuard 완화책이 자식 프로세스에 상속되는 문제를 고쳤고, 관리자 권한을 요청하지 않는 경우(PrivilegesRequired=lowest 포함)에는 상속이 남아 Inno 7에서 다룰 예정이라고 적혀 있다. 설치기가 띄우는 자식 프로그램(예: [Run]의 앱)에 영향을 줄 수 있으나, 무인 설치에서는 앱 실행이 건너뛰어져 직접 닿지는 않는다.

## 2. 받은 파일의 출처 표시, SmartScreen, Smart App Control

### 사실(1차)
- SmartScreen은 두 신호를 본다: 게시자 평판(서명 여부·인증서)과 파일 해시 평판. **서명이 없으면 새 판마다 평판이 0에서 다시 쌓인다.** 서명 없음과 **자체 서명 인증서는 같은 취급**이다("Windows protected your PC" 경고, 사용자가 "Run anyway"를 눌러야 하고 기업 정책이 계속 진행 자체를 막을 수 있다). 평판은 "몇 주, 수백 번의 정상 설치"가 걸릴 수 있고 임계치는 공개돼 있지 않다. EV 인증서도 더는 우회가 아니다. (출처: https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation — 문서 갱신 2026-08-17)
- 같은 문서: "Windows 11에서 SAC가 SmartScreen 평판을 대체할 수 있다. SAC는 **긍정 평판이 없는 서명 없는 파일의 실행을 막는다. 서명 검사는 인터넷에서 받은 파일만이 아니라 모든 실행 파일에 적용된다.**"
- SAC FAQ: 클라우드 지능 서비스가 안전하다고 확신하면 실행, 악성이면 차단, **확신하지 못하면 유효한 서명이 있는지 보고, 서명이 없거나 잘못되면 신뢰하지 않는 것으로 보고 차단**한다. **앱별 예외를 두는 방법은 없다**(끄기만 가능). (출처: https://support.microsoft.com/en-us/topic/what-is-smart-app-control-285ea03d-fa88-4d56-882e-6698afdb7003)
- **정정할 것이 하나 있다.** SAC FAQ는 "최근 윈도우 업데이트는 SAC를 **클린 설치 없이** 다시 켤 수 있게 한다"고 적는다. ADR-002의 "SAC는 한 번 끄면 다시 켜려면 윈도우 재설치가 필요하다고 알려져 있다(미확인)"(1103행)는 현재 1차 문서와 다르다. SAC가 켜진 PC에서 사용자가 SAC를 끄고 쓰는 안내의 부담이 그 전제보다 작다.
- MotW는 받는 프로그램이 붙인다: "브라우저·메일·채팅 프로그램은 IAttachmentExecute(권장) 또는 대체 데이터 스트림(Zone.Identifier) 직접 쓰기로 참여한다". (출처: https://textslashplain.com/2016/04/04/downloads-and-the-mark-of-the-web/ — Microsoft 보안 엔지니어 개인 글, 2026-09-01 갱신. **2차 출처** — IAttachmentExecute 자체의 1차 문서는 https://learn.microsoft.com/en-us/windows/win32/api/shobjidl_core/nn-shobjidl_core-iattachmentexecute 이나 이 쪽에는 "누가 붙이는가"의 서술이 짧다)
- 같은 글: 셸(탐색기·ShellExecute)이 MotW가 붙은 실행 파일을 열면 SmartScreen 평판 평가·백신 검사·실행 확인이 뜨고, **"셸이 아닌 방법(cmd.exe·PowerShell 등)으로 MotW 파일을 부르면 보안 검사나 확인 창이 뜨지 않는다."** 또 SAC는 SmartScreen과 달리 진입 프로그램만이 아니라 로더가 읽는 모든 코드(DLL·스크립트)의 신뢰·서명을 평가한다.

### 이 프로젝트에 닿는 해석(분석 — 1차로 닫히지 않음)
- 앱이 urllib 등으로 받은 파일에는 앱이 일부러 쓰지 않는 한 MotW가 붙지 않는다고 읽힌다(표준 라이브러리 HTTP 클라이언트가 자동으로 붙인다는 문서는 찾지 못했다 — **확인 못 함**, 러너에서 Get-Content -Stream Zone.Identifier로 확인 가능, `7-1).
- 설치기 실행을 opener.py가 윈도우에서 os.startfile(=셸 실행)로 하면 MotW 유무에 따라 SmartScreen 경로가 열릴 수 있고, 프로세스 생성 호출(CreateProcess 계열)은 셸 경로가 아니다. 어느 쪽이 무인에 맞는지는 `7-1에서 재야 한다. 단 CLAUDE.md 규칙상 운영체제 명령은 opener.py 한 곳이다.
- SAC가 켜진 PC는 MotW 없이도 새 판 설치기·그것이 풀어 놓는 실행 파일을 막을 수 있다(서명 없음 + 새 판의 평판 0). 다만 SAC가 켜진 PC는 처음 설치부터 막혔을 것이라 "업데이트만 막히는" 경우는 SAC를 껐다가 다시 켠 PC 정도다.
- 이 사실의 비대칭: **러너에서 SAC를 재현할 수 없다**(러너는 윈도우 서버 이미지 — SAC는 윈도우 11 기능이라는 점은 SAC FAQ의 "Applies To: Windows 11"로 확인, 러너 이미지가 SAC를 지원하지 않는다는 문장은 못 찾았다 → 러너에서 SAC 상태를 직접 조회해 확인, `7-2).
- 자체 서명 열쇠(계획서 D1)의 두 가지 뜻을 구분해야 한다. ① 앱에 심은 공개 열쇠로 받은 파일의 서명을 앱이 검증(`4 후보 B) — 윈도우의 SmartScreen·SAC와 무관하게 앱이 정하는 검증. ② 설치기에 Authenticode 서명을 자체 서명 인증서로 붙이기 — SmartScreen에서 "서명 없음과 같은 취급"이 1차 문서로 확인됐고, SAC에서 어떤 반응인지는 FAQ가 "유효한 서명"의 기준을 Microsoft 신뢰 루트 프로그램에 두는 것으로 읽히나 자체 서명 인증서에 대한 직접 문장은 **확인 못 함**.

## 3. GitHub 릴리스를 인증 없이 읽을 때

- REST API: **인증 없는 요청은 IP당 시간당 60회**, 인증하면 5,000회. 병원 한 곳의 여러 PC는 같은 공인 IP를 쓸 수 있어 PC가 많으면 합쳐서 센다. 2차 한도(동시 100개 요청 등)도 있다. (출처: https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) 직접 확인: api.github.com/repos/〈공개 저장소〉/releases/latest 응답에 x-ratelimit-limit: 60이 실렸다.
- 최신 릴리스 주소: 저장소 주소 뒤에 /releases/latest, **직접 내려받기는 /releases/latest/download/〈자산 이름〉**(손으로 올린 자산 기준). 따라서 **자산 이름이 판마다 바뀌면(yakdong-rx-setup-〈판〉.exe) 이 주소로는 못 가리킨다** — 고정 이름의 판 정보 파일(예: JSON)을 두는 것이 자연스럽다. 직접 확인: 이 주소는 302로 releases/download/〈태그〉/〈파일〉에 넘어갔다. (출처: https://docs.github.com/en/repositories/releasing-projects-on-github/linking-to-releases)
- "최신"의 뜻: 초안(draft)·시험판(prerelease)은 최신으로 지정할 수 없다. 기본은 새로 게시한 릴리스가 최신이고 legacy 값은 생성일·높은 시맨틱 판으로 정한다. (출처: https://docs.github.com/en/rest/releases/releases) — 시험용 게시 자리를 시험판으로 두면 latest에 안 잡힌다는 뜻이다.
- **웹 주소(github.com/.../releases/download/...)의 호출 한도는 문서에서 찾지 못했다 — 확인 못 함.** 위 REST 한도 문서는 REST API를 다룬다.
- 릴리스 자산 응답에는 digest(문자열 또는 null) 필드가 있다(REST 문서의 응답 스키마). 이 값은 GitHub가 매기는 값이라 계정을 뚫은 쪽이 올린 자산에도 맞게 붙는다.
- **공개 전에는 비공개 저장소라 인증 없이는 404**다(공개 저장소만 인증 없는 읽기 대상 — 계획서의 "공개 전에는 실제 게시 자리를 읽을 수 없다"와 같다). 시험용 게시 자리를 다른 곳에 두는 것은 006-N8 몫.
- 현재 빌드(.github/workflows/windows-build.yml)는 permissions: contents: read, 설치기와 .sha256를 **Actions 산출물**로만 올린다(릴리스 아님). Actions 산출물은 로그인한 사용자만 내려받는다 — 자동 업데이트의 읽는 자리가 되려면 릴리스 게시 단계(쓰기 권한 포함)가 새로 필요하다 → 006-N11.
- TLS: 파이썬의 ssl.create_default_context()는 윈도우에서 윈도우 인증서 저장소를 읽는다(load_default_certs, enum_certificates). (출처: https://docs.python.org/3.12/library/ssl.html) 별도 인증서 묶음을 동봉할 필요는 문서상 없다.

## 4. 갱신 파일 검증 방식 후보와 "게시 계정이 뚫렸을 때"

가정한 위협: 공격자가 **저장소 쓰기 권한이 있는 GitHub 계정(또는 토큰)을 얻는다**. 할 수 있는 일: 커밋·워크플로 수정, 릴리스 만들기, 자산 올리기·바꾸기·지우기(불변 릴리스 아닐 때), 저장소 설정 변경. 막으려는 것: 사용자 PC에 공격자의 실행 파일이 깔리는 것.

| 후보 | 앱이 검증하는 것 | 계정이 뚫렸을 때 막는 범위 | 못 막는 것 | 앱·빌드 쪽 부담 |
|---|---|---|---|---|
| A. 체크섬만(같은 릴리스의 .sha256) | 받은 파일 해시가 같은 곳의 해시 파일과 같은가 | **없음.** 공격자가 파일과 해시를 함께 바꾼다. 막는 것은 전송 중 손상·부분 내려받기뿐이다(TLS가 중간자는 이미 막는다) | 계정 탈취 전부 | 가장 작다 |
| B. 앱에 심은 공개 열쇠 서명(예: Ed25519). **비밀 열쇠는 GitHub 밖(오프라인)에 둠** | 판 정보(판 번호·파일 이름·크기·해시)와 파일에 대한 서명을 앱에 내장한 공개 열쇠로 검증 | **서명 위조를 막는다.** 공격자가 새 파일·새 판 정보를 올려도 서명이 맞지 않아 앱이 거부한다 | 비밀 열쇠 유출, **롤백(옛 서명본 재게시 — 서명이 판 번호를 포함하고 앱이 현재 판보다 높을 때만 받으면 막음, 이 부분은 설계 몫)**, 갱신 막기(게시를 지우거나 숨김), 열쇠 교체 길 | 서명 도구와 보관 절차(006-N10), 파이썬에 Ed25519 검증 필요 — **표준 라이브러리에 없는 것으로 알고 있고(1차 확인 못 함), 이 저장소 uv.lock에 cryptography·PyNaCl이 없다**(확인) → 새 의존성이 PyInstaller 묶음에 들어온다 |
| B′. 같은 서명을 **GitHub 시크릿에 둔 열쇠로 워크플로가** 함 | B와 같음 | **거의 없음.** 계정을 얻으면 워크플로를 고쳐 시크릿을 꺼내거나 서명 단계를 쓸 수 있다. 환경 보호·승인자를 걸어도 소유자 계정이면 승인할 수 있는 구성이 흔하다(이 줄의 환경 보호 동작은 이번에 문서를 열지 않음 — 확인 못 함) | 계정 탈취 대부분 | 자동화는 편함 |
| C. GitHub 산출물 증명(artifact attestation) | 증명 묶음의 서명(Sigstore)·인증서의 저장소·워크플로·커밋 정보를 확인 | **"이 저장소의 이 워크플로가 만든 파일인가"를 보증한다.** 릴리스 자산을 사후에 바꿔치기하거나 로컬에서 만든 파일을 올리는 경우를 막는다 | **워크플로·소스를 고칠 수 있는 공격자**(그 워크플로로 만든 악성 빌드도 유효한 증명을 받는다). 문서도 "증명은 안전하다는 보증이 아니라 소스·빌드 지시로의 연결"이라고 경고한다 | 공개 저장소는 Sigstore 공개 인스턴스(투명성 기록 있음), **비공개 저장소는 GitHub 자체 인스턴스(투명성 기록 없음, 신뢰 루트가 다름)** → 공개 전 시험과 공개 후가 같은 신뢰 루트가 아니다. 오프라인 검증에는 gh CLI 또는 Sigstore 클라이언트와 **신뢰 루트 파일**이 필요하고 루트는 "몇 번/년 회전"해 앱이 갱신 길을 가져야 한다. 앱 내 검증용으로 sigstore-python(v4.6.0, 파이썬 3.11+)이 있으나 GitHub 증명 묶음을 검증하는지는 **확인 못 함** |
| C′. 불변 릴리스(immutable releases) | (앱 검증이 아니라 저장소 설정) | 게시 뒤 자산 수정·삭제와 태그 이동을 막고 **릴리스 증명**을 자동 생성. 저장소 삭제 후 같은 이름 재생성(부활) 공격에서 태그 재사용도 막는다 | 새 릴리스를 새 태그로 올리는 것(공격자가 계정으로 그냥 새 판을 게시) | 설정 한 번. 앱이 이 증명을 검증하려면 C와 같은 부담 |
| D. TUF 계열(예: tufup) | 역할별 서명된 메타데이터(root·targets·snapshot·timestamp)로 파일·판·신선도 확인 | B보다 넓다: 서명 위조, **롤백, 오래된 메타 재생(freeze), 섞어 내기**까지 설계로 다룬다. 단 **targets·root 열쇠를 오프라인**에 두어야 위조가 막히고, timestamp·snapshot을 온라인(CI)에 두면 freeze만 남는다 | 오프라인 열쇠 유출, 의존 라이브러리 취약 | 가장 크다. tufup은 설치기 대신 파일 덮어쓰기 방식(`5) |
| E. 설치기 Authenticode 서명(자체 서명) | 윈도우 API로 서명자 지문 고정 검증 | 앱 쪽 검증으로만 쓰면 B와 비슷한 효과이나 **SmartScreen엔 도움 없음**(`2). 윈도우 API로 자체 서명 인증서 연쇄 검증이 어떻게 끝나는지·지문 고정을 어떻게 하는지는 **이번에 확인 못 함** | — | 빌드에 서명 도구 단계가 추가됨 |

비교 메모(분석): 서명을 **파일 바이트만이 아니라 "판 정보 묶음"에 걸면** 롤백(옛 서명 파일을 새 판 이름으로 올리기)에 강해진다. 이 항목은 Sparkle 계열이 파일 서명만 쓰는 것과 대비되는 설계 선택이라 006-N8이 정한다.

## 5. 기성 갱신 부품 현황

| 부품 | 상태(확인한 것) | 이 프로젝트에 닿는 점 |
|---|---|---|
| WinSparkle | v0.9.4(2026-07-21), 저장소 최근 갱신 2026-11-24, MIT, 별 약 1.5천. 갱신 서명은 **EdDSA(Ed25519)**, 공개 열쇠를 앱에 넣고 appcast 항목에 서명을 붙인다. DSA는 폐기 예정. Inno의 무인 인자를 appcast의 sparkle:installerArguments로 지정하는 예가 문서에 있다(/SILENT /SP- /NOICONS) | C API의 DLL을 로드해 쓰는 구조. **문서는 "WinSparkle가 초기화 직후 UI를 띄울 수 있다"고 하며**, 확인 창 없는 완전 자동 모드는 이번에 읽은 문서에서 찾지 못했다(**확인 못 함**). 파이썬 바인딩 pywinsparkle은 마지막 배포가 2019-04(PyPI)로 낡았다 → ctypes 직접 호출이 필요. 서명 대상은 설치 파일(appcast 항목)이고 판 정보 묶음 서명 아님 |
| tufup | 0.10.0(2025-10-03/04), 저장소 마지막 푸시 2025-10-04, MIT. 의존: tuf==4.0.*, securesystemslib, cryptography>=38.0.3 등. python-tuf 최신은 v7.0.1(2026-09-01)이라 **tufup이 고정한 판과 한참 벌어졌다** | 갱신 적용은 "새 파일을 앱 설치 폴더에 복사하고 현재 프로세스를 끝낸다"(윈도우는 새 프로세스의 스크립트). **Inno 설치기를 건너뛰므로** 제거 정보의 판 번호·설치 목록과 어긋난다(분석). 패치(bsdiff)·메타데이터 호스팅이 필요 |
| python-tuf | v7.0.1(2026-09-01), Apache-2.0, 활발 | 낮은 층 라이브러리. 직접 쓰면 설계량이 큼 |
| sigstore-python | v4.6.0(2026-11-22), 파이썬 3.11+, 의존 13개(PyPI 메타데이터) | 증명 검증 후보의 부품. GitHub 증명 호환은 확인 못 함 |
| minisign | 0.12(2025-01-15), ISC | Ed25519 서명 도구(서명·검증 도구와 형식). 파이썬 검증 라이브러리는 이번에 조사하지 않음 |
| Velopack | 1.2.161(2026-09-29), MIT, 활발 | 설치기 자체를 바꾸는 방식이라 현재 Inno 구성과 맞지 않는다. 상세 문서는 이번에 읽지 않음(**확인 못 함**) |
| Squirrel.Windows | 마지막 릴리스 2.0.1(2020-09-27) | 사실상 정체 |
| PyUpdater | tufup README가 "보관되어 더는 유지되지 않는다"고 적음 | 후보 아님 |

출처: https://winsparkle.org/guides/integrating-winsparkle/ · https://winsparkle.org/guides/publishing-updates/ · https://github.com/vslavik/winsparkle · https://github.com/dennisvang/tufup (README·client.py) · https://pypi.org/project/tufup/ · https://pypi.org/project/pywinsparkle/ · https://github.com/theupdateframework/python-tuf · https://github.com/sigstore/sigstore-python · https://github.com/jedisct1/minisign · https://github.com/velopack/velopack · https://github.com/Squirrel/Squirrel.Windows (저장소 메타데이터·릴리스 API, 2026-11-25 확인)

## 6. 이 저장소 구성과의 접점 및 발견한 불일치(고치지 않음)

- **CloseApplications 불일치**: ADR-002 7-5는 "CloseApplications(재시작 관리자로 앱을 대신 닫기)는 쓰지 않는다"인데 packaging/yakdong-rx.iss에 해당 지시어가 없다. Inno 문서상 기본값은 yes이고, 무인 모드에서는 "닫고 다시 시작"이다. 단 AppMutex 검사가 먼저 시작 단계에서 도는 것으로 읽혀(순서는 문서에 없음) 앱이 떠 있으면 파일 잠금 전에 멈출 수 있다 → 실측(`7-3). **범위 밖 결함 후보로 보고만 한다.**
- ADR-002 1103행의 SAC 재설치 주장은 현재 1차 문서와 다르다(`2).
- 설치기는 자료 폴더를 모른다는 규칙: /LOG 경로·내려받은 설치 파일의 보관 자리를 자료 폴더 안에 둘지는 006-N8이 정할 일이다. .iss에 지우는 절·{localappdata}를 넣지 않는 규칙은 갱신 설계가 .iss를 건드릴 때도 그대로다(빌드가 검사한다).
- 현재 설치 확인 틀(frontend/installed/support/install.ps1, 워크플로의 "Install silently")이 이미 낮은 판→무인 설치 흐름의 뼈대다 — 006-N7이 이것을 확장하면 된다(내용은 이번에 읽지 않았다).
- 법적 표기: docs/dev/research/legal-positioning.md의 "이 판 기준 + 예외(업데이트 확인, 사용자가 연결한 확장)를 같은 자리에" 문구가 이미 있다. 자동 업데이트가 켜지면 "자료를 보내지 않는다"는 표현에서 업데이트 확인을 예외로 둔다는 점이 사실이 된다.

## 7. 006-N7이 실측해야 할 갈래(문서로는 닫히지 않는 것)

1. **받은 파일의 MotW와 실행 경로**: 앱 쪽 다운로드 방식(urllib)으로 받은 설치 파일에 Zone.Identifier가 붙는가(Get-Content -Stream Zone.Identifier). os.startfile(셸)과 subprocess(프로세스 생성) 두 실행 경로에서 경고·확인 창이 뜨는가. 러너에서 SmartScreen이 동작하는 구성인지 자체를 먼저 본다(꺼져 있으면 이 항목은 러너에서 의미가 없다).
2. **SAC 상태**: 러너에서 SAC가 어떤 상태인지 조회. 켤 수 없으면 SAC 반응은 **러너로 못 재는 갈래**로 확정하고 실제 윈도우 11 PC(SAC 켠 상태) 확인을 사용자 확인 항목으로 넘긴다.
3. **앱이 켜진 상태에서 무인 인자 실행**: /VERYSILENT /SUPPRESSMSGBOXES  + AppMutex가 걸려 있을 때 — 멈추는가(종료 코드·시간), 상자가 뜨는가(창을 직접 확인), 파일은 건드려졌는가. CloseApplications 기본(yes) 동작과 /NOCLOSEAPPLICATIONS /NORESTARTAPPLICATIONS 지정 시 동작의 차이.
4. **앱이 꺼진 상태에서 무인 덮어 설치**: 판이 올랐는지(설치 폴더의 실행 파일 판·제거 정보의 판), 같은 설치 폴더를 쓰는지(UsePreviousAppDir), 바탕화면 아이콘·시작 메뉴 항목이 유지되는지(UsePreviousTasks), **자료 폴더(%LOCALAPPDATA%\yakdong-rx)가 그대로인가**, 걸린 시간.
5. **앱이 끝나는 순간과 설치기 시작의 경쟁**: 앱이 설치기를 띄우고 곧바로 끝낼 때 AppMutex 검사와 단일 실행 뮤텍스 해제 시점이 겹쳐 설치기가 앱이 떠 있다고 판단하는가(ADR-002 7-5가 "종료 구간(종료 백업 동안)에도 뮤텍스가 잡혀 있다"고 적음). 설치기를 앱 프로세스에서 분리해(부모가 끝나도 살아 있게) 띄우는 방법별로 잰다.
6. **WebView2 부분**: [Code]의 WebView2 감지가 갱신 시에 건너뛰어지는지(이미 있으니 건너뛰어야 함), 설치기의 ssPostInstall 단계 소요.
7. **실패 모양**: 종료 코드 1·2·4·5·7이 나오는 사례 하나씩(예: 디스크 쓰기 거부, 실행 중 파일 잠금) — 앱이 "0이 아니면 실패" 한 갈래로 모아도 되는지, 실패 뒤 지금 판이 정상 기동하는지(성공 조건 11).
8. **갱신 도중 전원·종료 상황**은 러너로 재기 어렵다 — 설치기가 반쯤 끝난 상태에서 중단됐을 때 다음 기동이 가능한가. 러너에서 설치기 프로세스를 강제 종료해 보는 것이 가장 가까운 대용이다.
9. **러너 출력 인코딩**: 러너 표준 출력은 cp1252라 한글 출력은 스크립트 안에서 UTF-8로 재설정해야 한다(저장소 메모리에 있는 기존 사실).
10. (006-N8 결정이 B 또는 D를 택할 때만) Ed25519 검증 의존성 후보를 PyInstaller 묶음에 넣었을 때 설치본에서 import되는지, 묶음 크기 증가량.

## 8. 이번에 확인 못 한 것

- GitHub 웹 내려받기 주소(releases/download/...)의 인증 없는 호출 한도.
- 표준 라이브러리 HTTP 클라이언트가 MotW를 붙이는지(1차 문서 없음, 실측 대상).
- SAC가 자체 서명 Authenticode를 어떻게 취급하는지(직접 문장 없음).
- WinSparkle의 UI 없는 완전 자동 모드 유무.
- GitHub 증명 묶음을 앱 안(파이썬)에서 검증하는 부품의 존재·성숙도.
- Velopack의 Inno 호환 여부와 동작(이번에 문서를 열지 않음).
- GitHub 환경 보호 규칙·필수 승인자가 저장소 소유자 계정에게 어떻게 적용되는지.
- Inno Setup 7로 올렸을 때 위 무인 동작이 달라지는지(7판 변경 이력에서 AppMutex·무인 모드 관련 항목은 훑은 범위에서 발견하지 못함 — 전수 확인 아님).

## 출처 목록(요약)

Inno Setup 문서 위 `1 · Microsoft SmartScreen 평판 문서 · SAC FAQ · IAttachmentExecute 문서 · GitHub REST 한도·릴리스 링크·REST 릴리스·산출물 증명(개요·생성·오프라인 검증)·불변 릴리스 문서(https://docs.github.com/en/actions/concepts/security/artifact-attestations · https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations · https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/verify-attestations-offline · https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases) · WinSparkle·tufup·python-tuf·sigstore-python 저장소 · 파이썬 ssl 문서. 모두 2026-11-25 확인.
