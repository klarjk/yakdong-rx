# 코드 서명 선택지와 공개 저장소 기능의 지금 조건 (011-N4)

조사일 2026-11-29. 앞선 조사 `desktop-packaging.md`(2026-10-02, ④·§6-1)가 「서명 비용 월 $9.99부터, 개인·한국 거주 사업자 신청 가능 여부 미확인」으로 남긴 곳을 닫고, 그 뒤 바뀐 것만 적는다.
도구는 문서 열람(WebFetch·WebSearch)과 `gh api`뿐이다. **윈도우 실기·Azure 계정·GitHub 설정 화면에서 해 본 것은 없다.** 출처의 「갱신일」은 문서 머리말의 `updated_at`/`ms.date`다. 열람일은 모두 2026-11-29.

## 0. 한눈에

| 질문 | 지금 답 | 확인 수준 |
|---|---|---|
| Artifact Signing(구 Trusted Signing)을 한국 거주 **개인**이 쓸 수 있나 | **못 쓴다.** 개인은 미국·캐나다만 | 1차 |
| 한국 **조직**은 | 공개 신뢰 인증서 대상 국가에 한국이 있다. 개인사업자·한의원이 「조직」으로 통과하는지는 문서에 없다 | 1차(국가) / 미확인(자격) |
| 값 | 월 $9.99부터(문서 서술). 요금 페이지는 숫자를 보여 주지 않고 Basic 5,000건·Premium 100,000건 서명 한도만 보인다 | 1차(서술) / 요금표 숫자 미확인 |
| 오픈소스 무료 서명 | SignPath Foundation — 무료, OSI 라이선스·공개 저장소·자동 빌드 조건. 게시자 이름은 「SignPath Foundation」 | 1차 |
| 일반 인증서(OV) | 연 $150~300(Microsoft 표). EV는 SmartScreen 우회 효과 없음 | 1차(Microsoft 표) |
| SmartScreen이 서명으로 달라지나 | 경고는 **서명해도 처음엔 뜬다**(평판이 쌓여야 사라짐). 달라지는 것: 게시자 이름이 보이고, 새 판에 평판이 이어진다 | 1차 |
| Smart App Control이 서명으로 달라지나 | **서명이 유일한 정상 통과 길이다**(유효한 서명이면 허용, 서명 없으면 차단). 어떤 인증서가 인정되는지 목록은 문서에 없다 | 1차 / 인정 범위 미확인 |
| 빌드 증명 | 공개 저장소는 무료 플랜도 된다. 비공개는 Enterprise Cloud만. 지금 저장소는 비공개 → **공개 전환 뒤에만** | 1차 |

## 1. 코드 서명 선택지

### 1-1. Microsoft Artifact Signing

- **국가·자격.** 「공개 신뢰(Public Trust) 인증서는 미국·캐나다·EU·영국·호주·뉴질랜드·일본·**대한민국**·싱가포르·스위스·노르웨이·이스라엘의 조직에 제공된다. **개인 개발자는 미국이나 캐나다에 있어야 한다.**」(quickstart, Prerequisites 노트)
  - 같은 날짜대의 Microsoft 비교표(`code-signing-options`, 갱신 2026-11-10)는 조직 범위를 「USA, Canada, EU, UK」로 줄여 적는다. 두 문서가 어긋난다 — 나라 목록은 더 구체적인 quickstart를 따랐으나 **한국 조직이 실제로 통과하는지는 신청해 보기 전엔 모른다**(미확인).
  - 개인 검증은 Azure 청구 계정의 계정 유형이 「Individual」이고 법적 이름·청구 주소가 신분증과 일치해야 한다(quickstart). 한국 개인에게는 해당 없음.
  - 조직 검증에 필요한 것: 법인 이름·그 조직 소유 웹사이트·조직 도메인의 기본 메일함(Microsoft Q&A 글들 — 2차, 일부는 AI 답변이라 **미검증**). 최소 사업 연수는 공식 문서에 없다. 개인사업자(사업자등록)의 통과 여부는 공식 출처를 못 찾았다.
- **값.** SmartScreen 문서: 「월 $9.99부터」. 요금 페이지: Basic 월 5,000건·인증서 프로필 종류별 1개, Premium 월 100,000건·10개(가격 칸은 열람 시 비어 있음). Azure 구독(종량제 이상)이 필요하다(FAQ).
- **연동.** `Azure/artifact-signing-action`(예시는 `@v2`) — **윈도우 러너만**(windows-2025·2022), OIDC 인증(`id-token: write` + `azure/login`), 서명 identity에 「Artifact Signing Certificate Profile Signer」 역할. 서명 대상으로 exe·dll·msix를 예시로 든다. 개인 지원 요청 이슈(#42)가 열려 있다(2차).
- **Windows 호환.** 2021-07 인증서 신뢰 목록(CTL) 갱신 이후 윈도우가 지원하고 사용자 모드 코드 무결성(UMCI) 정책을 따르는 모든 판에서 쓸 수 있다고 한다(FAQ). 즉 Smart App Control이 이 서명을 인정하는지는 문서가 직접 말하지 않는다(미확인).
- 출처·갱신: learn.microsoft.com/en-us/azure/artifact-signing/quickstart (본문에 갱신일 없음), /faq (2026-11-20), /overview (2026-08-03), /how-to-signing-integrations (2026-08-03), azure.microsoft.com/en-us/pricing/details/artifact-signing/, github.com/Azure/artifact-signing-action.

### 1-2. SignPath Foundation (오픈소스 무료)

- 「오픈소스 프로젝트에는 서비스가 무료」, 개인 신분 증명 불필요, 개인 키는 SignPath의 HSM에 보관(signpath.org).
- 조건(signpath.org/terms): 전 구성 요소가 OSI 승인 라이선스(상업적 이중 라이선스 제외)·악성/원치 않는 프로그램 아님·독점 코드 없음·활발히 관리·**이미 해당 형태로 릴리스됨**·다운로드 쪽에 기능 설명. 서명팀이 소스도 관리할 것. 인증 2단계 필수. 서명자(저자)·검토자·승인자 역할 정의. 홈·다운로드 페이지에 「Code signing policy」 문구(SignPath 크레딧·역할·개인정보 진술). 제품명이 프로젝트 이름과 일치·판 번호 일관. **릴리스마다 사람이 서명 요청을 승인**.
- **게시자 이름은 「SignPath Foundation」**이다. 프로젝트 고유 인증서는 받지 못한다(CA가 법인에게만 발급). 평판은 재단 인증서 단위로 이어지는지 문서가 말하지 않는다(미확인).
- 연동: `signpath/github-action-submit-signing-request@v3`, 사전에 `actions/upload-artifact`(v4+)로 올린 아티팩트를 서명 요청(docs.signpath.io/trusted-build-systems/github). 설치기(.exe)·실행 파일 서명 가능 여부와 지원 형식 전체 목록은 문서에서 못 찾았다(미확인).
- 국적·거주 제한: 신청 페이지 내용을 열람하지 못했다(미확인). 이 저장소는 **공개 전환·릴리스 이후**에야 「이미 릴리스된」 조건을 채우므로 신청 시점은 공개 뒤다.
- 약동 쪽 걸림 후보: 「사용자 시스템 변경 고지·제거 기능 제공」(설치기는 해당), 「개인정보 존중」(바깥 접속은 업데이트 확인 하나 — CLAUDE.md 설계 규칙과 문구를 맞춰야 함). 정독은 011-N15 몫.

### 1-3. 일반 인증서(OV·EV)와 대행사

- Microsoft 표: OV 연 $150~300·전 세계·SmartScreen은 Artifact Signing과 같음(평판이 쌓여야 함). EV 연 $400+·**2024년부터 SmartScreen 즉시 통과 없음**, 「SmartScreen만 보고 EV에 돈을 더 낼 이유가 없다」(smartscreen-reputation, 갱신 2026-08-17).
- 개인 개발자 중 미국·캐나다 밖은 Microsoft가 사실상 OV를 안내한다(code-signing-options 표의 「Artifact Signing을 쓸 수 없는 개발자」 칸).
- Certum 오픈소스 코드 서명: 세트(인증서+카드+리더) €69, 인증서에 보유자 개인정보와 「Open Source Developer」가 들어간다, 물리 카드 방식만(클라우드 없음). 검증 요건·구매 가능 국가는 열람 페이지에 없다(미확인). 물리 카드라 GitHub 러너에서 직접 서명할 수 없다.
- SSL.com: IV(개인 검증) 인증서가 독립 개발자·오픈소스용, eSigner 클라우드 HSM으로 GitHub Actions 서명 가능. 가격은 페이지에 없음(미확인). 개인키는 FIPS 140-2 검증 하드웨어에 두고 내보낼 수 없다.
- 공통: 유료 인증서는 개인키 하드웨어 보관 규정 때문에 「키 파일을 GitHub 비밀로 넣는」 방식이 안 된다. 클라우드 HSM 서명 서비스나 토큰이 필요하다(SSL.com 페이지 서술).

### 1-4. SmartScreen·Smart App Control에 각각 달라지는 것 (`desktop-packaging.md` ④ 뒤)

| | 서명 없음(지금) | 서명함(Artifact Signing·OV·SignPath 공통) |
|---|---|---|
| SmartScreen | 「Windows가 PC를 보호했습니다」, 「실행」을 눌러야 함, 기업 정책이 막을 수 있음. **새 판마다 평판 0부터** | 처음엔 「인식되지 않는 앱」 경고가 **여전히 뜬다**(게시자 이름은 보임). 같은 서명 신원이면 새 판에 평판이 이어진다. 풀리는 데 「몇 주·수백 건의 깨끗한 설치」(정해진 문턱 없음) |
| Smart App Control | 평판이 없으면 **차단**. 앱별 예외 없음(끄는 것만) | 클라우드 서비스가 판단 못 할 때 서명을 보고 **유효하면 허용**. 서명이 없다 → 차단 |
| 이 앱에 대한 뜻 | 「추가 정보 → 실행」 안내는 SAC가 켜진 PC에서 통하지 않음 | 서명이 SAC 차단을 푸는 정상 길. 단 **어떤 인증서가 SAC에 인정되는지 문서에 목록 없음**(Microsoft Trusted Root Program 요건을 가리킴) — 실측 필요 |

- **desktop-packaging.md 뒤 바뀐 것.** ① 한국 거주 개인 신청 가능 여부가 「미신청」에서 「개인은 불가·조직은 국가 목록에 있음」으로 좁혀졌다 ② SmartScreen 문서(갱신 2026-08-17)가 Artifact Signing을 「비Store 배포 권장」으로 올리고 「서명해도 초기 경고는 있다」를 못박았다 ③ SAC: 「더 이상 평가 모드 이야기 없음」은 확인 못 했고, **새 설치에서 기본으로 켜지는지는 여전히 문서가 안 말한다**(「대부분 경우 자동으로 켜진다」고만). 꺼진 SAC를 다시 켜는 것은 최근 업데이트로 재설치 없이 가능, 진단 데이터가 꺼졌거나 S 모드이거나 기업 관리·개발자 모드이면 못 켠다(support.microsoft.com SAC FAQ).
- **Microsoft Store** 경로(MSIX)는 서명이 공짜이고 경고가 없으나(code-signing-options) 이 앱의 설치기(Inno)·자료 폴더 규약과 맞지 않아 이번 조사 밖이다.

## 2. 공개 저장소에서 쓸 기능의 지금 조건

### 2-1. 빌드 증명(Artifact attestation) — 011-N11 입력

- **자격.** 공개 저장소에서는 모든 현재 플랜. **Free·Pro·Team은 공개 저장소만**, 비공개·내부는 GitHub Enterprise Cloud(docs.github.com 「GitHub security features」). → 지금(비공개)은 못 돌린다. 공개 전환 뒤 켠다.
- **무엇을 증명하나.** 빌드 워크플로·저장소·커밋 SHA·트리거를 서명 기록으로 묶는다. 단독으로 SLSA v1.0 Build L2. 공개 저장소는 Sigstore 공개 인스턴스에 쓰이고 **공개 투명성 로그에 기록된다**(저장소 이름·워크플로 경로가 공개된다). **확인하는 사람이 있어야 의미가 있고**, 안전 보증이 아니다(attestations 개념 문서).
- **액션.** 문서 권장은 `actions/attest`(예시는 `@v4`). `actions/attest-build-provenance`는 같은 판(v4.2.2)이 아직 있으나 문서는 `actions/attest`를 안내한다. 열람 시점 최신: `actions/attest` v4.2.2 = 커밋 `1e69f48acb82d1966a394da916b4c1698aa569d6`(`gh api`, 2026-11-29).
- **권한.** `id-token: write`·`attestations: write`·`contents: read`(binaries), 연결된 저장소 기록용 `artifact-metadata: write`는 선택·README 예시는 셋 모두 적음.
- **받는 사람의 확인.** `gh attestation verify <파일> -R <소유자>/<저장소>`(GitHub CLI 필요). 윈도우 사용자는 보통 GitHub CLI가 없으므로 README 안내는 「선택 확인」으로 두는 것이 현실적이다(011-N11 몫).
- 출처: docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations · /actions/concepts/security/artifact-attestations · github.com/actions/attest README.

#### 현재 워크플로(`.github/workflows/windows-build.yml`)에 넣을 자리 제안

현 구조: 최상위 `permissions: contents: read`, `build` 작업이 설치기를 만든 뒤(`Build installer`) SHA256 → 서명 안 된 판 정보(`Write unsigned update info`) → 설치본 업로드(`upload-artifact`) → 설치본 자동 확인(J6) 순으로 간다. 초안 릴리스는 별도 `publish` 작업이 같은 아티팩트를 받아 올린다.

1. **자리: `Drive the installed app …` 단계 뒤, `Collect app logs` 앞.** 이유: 설치기 파일은 `Build installer` 이후 바뀌지 않으므로 해시가 `publish`가 올리는 파일과 같다. 설치본 자동 확인이 통과한 빌드에만 증명을 붙인다(실패한 빌드가 증명을 얻지 않는다). 확인 단계는 파일을 바꾸지 않는다.
2. **대상: `packaging/Output/yakdong-rx-setup-${{ env.YRX_VERSION }}.exe` 하나.** `.sha256`·`update.json`은 증명 대상으로 삼지 않는다(update.json은 이후 원장님 열쇠로 서명되는 별도 신뢰 사슬 — ADR-006, 증명이 그것을 대신하지 않는다).
3. **조건: `if: env.YRX_CHANNEL == 'stable' && !github.event.repository.private`.** 시험 채널은 시험 저장소로 가고 증명은 이 저장소 이름으로 남으므로 제외. 비공개일 때 실패하지 않게 막는 것도 같은 줄이다(011-N9 이전·이후 동작 차이를 없애려면 `!github.event.repository.private`는 011-N11 구현 때 판단).
4. **권한: `build` 작업에만 `id-token: write`·`attestations: write`를 더한다**(작업 수준 `permissions`는 최상위를 덮어쓰므로 `contents: read`도 같이 적어야 한다). `publish` 작업은 그대로.
5. **액션 고정:** `actions/attest@1e69f48acb82d1966a394da916b4c1698aa569d6 # v4.2.2`. 파일 위쪽 규약(꼬리 주석에 판)과 같다.
6. 증명이 붙는 것은 빌드한 `.exe`다. 릴리스 자산은 `publish`가 같은 아티팩트에서 올리므로 바이트가 같다(받은 파일 해시 = 증명의 subject 해시).

```yaml
      - name: Attest build provenance of the installer
        if: env.YRX_CHANNEL == 'stable' && !github.event.repository.private
        uses: actions/attest@1e69f48acb82d1966a394da916b4c1698aa569d6 # v4.2.2
        with:
          subject-path: packaging/Output/yakdong-rx-setup-${{ env.YRX_VERSION }}.exe
```

(`env`는 `if`·`with`에서 `env.` 문맥으로 쓸 수 있으나 이 YAML을 이 저장소에서 돌려 본 적은 없다 — 011-N11이 검증.)

### 2-2. GitHub Pages — 011-N8·N17 입력

- 무료 플랜(Free)의 공개 저장소에서 Pages 사용 가능(「GitHub's plans」, 개인 계정 Free에 「공개 저장소의 GitHub Pages」).
- 한도: 게시 사이트 1GB 이하, 원본 저장소 권장 1GB, 월 100GB 소프트 한도, **배포가 10분을 넘으면 시간 초과**, 시간당 10빌드 소프트 한도(**Actions 워크플로로 게시하면 적용 안 됨**). 사업·전자상거래·상업 SaaS용 무료 호스팅은 금지(github-pages-limits). 약동 소개 페이지는 해당 없음.
- 게시: 설정에서 Source를 「GitHub Actions」로 두고 `actions/upload-pages-artifact`+`actions/deploy-pages`. 환경 `github-pages`가 자동 생성되고 기본 브랜치만 배포하게 보호 규칙을 두길 권한다. `deploy-pages`는 기본 브랜치 푸시일 때만 돈다. 열람 최신(2026-11-29, `gh api`): `actions/configure-pages` v6.0.0 = `45bfe0192ca1faeb007ade9deae92b16b8254a0d`, `actions/upload-pages-artifact` v5.0.0 = `fc324d3547104276b827a68afc52ff2a11cc49c9`, `actions/deploy-pages` v5.0.1 = `368f82528645a54fb793d4d04e342629a3f51346`. 워크플로 권한은 `pages: write`·`id-token: write`가 일반적이나 열람한 문서 본문에는 없어 **011-N8이 확인**(미확인).
- **방문자 IP가 GitHub에 기록·저장된다**(what-is-github-pages) — 소개 페이지의 「추적하지 않는다」 문구는 우리 쪽 스크립트만 말해야 한다. 계정 단위 사이트 주소는 `<소유자>.github.io/<저장소>`.

### 2-3. 게시판(Discussions)·이슈 양식·비공개 취약점 신고

- **Discussions.** 설정 > Features > Set up discussions. 쓰기 권한자 이상이 켠다. 공개·비공개 저장소 모두에서 켤 수 있다(quickstart). 분류: 기본 Announcements·General·Ideas·Polls·Q&A·Show and tell, 직접 추가·이름·이모지·설명·형식(열린 대화·질문/답·공지) 편집, **최대 25개**, 공지형은 유지관리자만 글을 쓴다. 「질문·건의·자랑」은 기본 Q&A·Ideas·Show and tell을 이름만 바꿔 쓸 수 있다(managing-categories). 분류 양식(discussion category form) 문법은 열람한 문서가 다루지 않았다(미확인).
- **이슈 양식.** `.github/ISSUE_TEMPLATE/*.yml`. 필수 키 `name`·`description`·`body`, 본문 요소 `markdown`·`input`·`textarea`·`dropdown`·`checkboxes`·`upload`, `validations.required`. 문서가 「공개 미리보기(public preview), 바뀔 수 있음」이라고 적는다. `config.yml`: `blank_issues_enabled`(false면 읽기·분류 권한자는 양식만 보임)·`contact_links`(name·url·about — 구글 폼·비공개 창구 안내에 쓸 수 있다). 효력은 기본 브랜치에 머지된 뒤.
- **비공개 취약점 신고.** 공개 저장소의 소유자·관리자가 켠다: 저장소 Settings > Security and quality > Advanced Security > Private vulnerability reporting > Enable. 켜면 신고자는 저장소 Security > Advisories에서 「Report a vulnerability」를 본다. 신고자에게 GitHub 계정이 필요한지는 문서가 말하지 않는다 → `SECURITY.md`에 구글 폼 같은 계정 없는 길을 함께 두는 것이 안전(미확인).

### 2-4. 릴리스 「최신 판」 고정 주소 — 011-N8 입력

- 공식 형식: `https://github.com/<소유자>/<저장소>/releases/latest`(최신 릴리스 페이지), `.../releases/latest/download/<자산 이름>`(그 릴리스의 자산 직접 내려받기)(linking-to-releases).
- 「최신」은 **초안·시험판(prerelease)이 아닌 가장 최근 정식 릴리스**(REST 문서 서술). 지금 쓰는 **초안 릴리스는 서명·공개 전에는 「최신」이 아니다** — 의도에 맞다.
- **문제.** 설치 파일 이름이 `yakdong-rx-setup-<판>.exe`로 판 번호를 담으므로 `latest/download/<자산 이름>`을 고정 주소로 쓸 수 없다. 길은 셋: (a) 단추를 `.../releases/latest` 페이지로 잇기(받기까지 한 번 더 누름) (b) 릴리스에 판 번호 없는 **고정 이름의 복사본 자산**(`yakdong-rx-setup.exe`)을 더 올려 `latest/download/yakdong-rx-setup.exe`로 잇기 — 다만 앱의 업데이트 확인·판 정보 서명(`update.json`의 이름·크기·해시)과 이름이 겹치지 않게 ADR-006을 봐야 하고 `publish` 작업·`make_update_info.py`를 건드린다 (c) 페이지 스크립트로 API를 불러 최신 자산 주소를 만들기 — 「바깥 접속·추적 스크립트 금지」 쪽 요구와 부딪힌다. 이 선택은 011-N8·N11이 정한다(결정이 아니라 선택지).
- 다운로드 횟수는 자산별로 GitHub이 센다(받는 쪽 추적은 아님) — 확인한 문서는 없음(미확인, 011-N19의 운영 지표 후보일 때만).

## 3. 미확인·한계

1. 한국 개인사업자·한의원이 Artifact Signing 「조직」 검증을 통과하는가(공식 문서에 구체 요건 없음 — 신청해 보는 수밖에 없고 1~30영업일 서술은 AI 답변이라 미검증).
2. Microsoft 표(조직 USA·Canada·EU·UK)와 quickstart(한국 포함)의 불일치 — 어느 쪽이 최신인지 단정 못 함.
3. Smart App Control이 SignPath Foundation·OV·Artifact Signing 서명 각각을 통과시키는지의 실측. 새 윈도우 11 설치의 SAC 기본값.
4. SignPath의 신청 페이지(국적·검토 기간)·지원 파일 형식·평판 이어짐.
5. SSL.com·Certum의 한국 구매·검증 조건과 실제 값.
6. Pages 워크플로의 정확한 권한, 분류 양식, 비공개 신고 시 GitHub 계정 필요 여부.
7. 새 판마다 서명하면 「서명을 하더라도 초기 SmartScreen 경고는 있다」 — 서명 도입의 효용은 SAC 차단 해소와 게시자 이름 표시이지 경고 소멸이 아니다. 이 점의 실제 체감은 011-N14 베타 결과로만 본다.

## 4. 출처 목록 (열람 2026-11-29)

- https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart · /faq (갱신 2026-11-20) · /overview (2026-08-03) · /how-to-signing-integrations (2026-08-03)
- https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options (갱신 2026-11-10) · /smartscreen-reputation (2026-08-17)
- https://azure.microsoft.com/en-us/pricing/details/artifact-signing/ · https://github.com/Azure/artifact-signing-action
- https://support.microsoft.com/en-us/windows/smart-app-control-frequently-asked-questions-285ea03d-fa88-4d56-882e-6698afdb7003
- https://signpath.org/ · https://signpath.org/terms · https://docs.signpath.io/trusted-build-systems/github
- https://shop.certum.eu/open-source-code-signing.html · https://www.ssl.com/code-signing/
- https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations · /actions/concepts/security/artifact-attestations · /code-security/getting-started/github-security-features · https://github.com/actions/attest
- https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages · /configuring-a-publishing-source-for-your-github-pages-site · /github-pages-limits · /get-started/learning-about-github/githubs-plans
- https://docs.github.com/en/discussions/quickstart · /managing-discussions-for-your-community/managing-categories-for-discussions
- https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-issue-forms · /configuring-issue-templates-for-your-repository
- https://docs.github.com/en/code-security/security-advisories/working-with-repository-security-advisories/configuring-private-vulnerability-reporting-for-a-repository
- https://docs.github.com/en/repositories/releasing-projects-on-github/linking-to-releases · https://docs.github.com/en/rest/releases/releases
- 2차(미검증 표기): learn.microsoft.com/en-us/answers 의 Artifact Signing 조직 검증 글들
