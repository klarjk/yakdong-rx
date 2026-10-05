# 후속·유보 항목 대장

harvested: 2026-10-05

출처 계획서:
- `docs/dev/plan/DEV_PLAN-001-core-and-settings.md` — 「## 후속 작업」(322~355줄)·「## 유보 작업」(357~389줄)

수집 규칙: 두 섹션의 항목 전부(체크박스 무관). HTML 주석 줄(324·327·340·341·344·380)은 제외.
줄 번호는 항목 첫 줄이다. 유효성은 코드·git log 대조로 판정했다(체크박스 상태 아님).

## 계획서 간·계획서 내부 불일치

- 계획서는 하나뿐이라 사본·한쪽만 닫힘은 없다.
- `nodes/001-N12.md` 「발견」(저장한 처방을 다시 여는 화면 경로·환자별 처방 이력 목록 없음)이 계획서 「후속 작업」에 올라와
  있지 않다 — 원장님 판단 대기로만 적혀 있다. #18(갱신 이력 화면)·#34(지운 처방 표시)와 같은 화면 줄기다.
- #22(유보 367줄 가족 처방)은 ADR-001(53·321줄 「가족 처방 폐기(확정)」)이 이미 닫았는데 계획서에는 미결로 남아 있다.
- #37(유보 385줄 서식 압축 해제 크기)은 `export._read_template`가 001-N5(ea997df)부터 압축 해제 총량 50MB 상한을 보고 있다.
  001-N9 보안 리뷰의 지적이 기존 코드를 놓친 것으로 보인다.

## 항목 표

| # | 요지 | 출처 | 유효성 | 성격 | 착지 파일 | 의존 | 필수성 | 판정 근거 | 대장 상태 |
|---|------|------|--------|------|-----------|------|--------|-----------|-----------|
| 1 | 데이터 이전 도우미(폴더 보관형·청구 프로그램 두 갈래), 선언 파일+앱 내장 실행기 | DEV_PLAN-001:325, 후속 | 유효 | 기능 추가 | 별도 계획서 DEV_PLAN-002(신규) · `src/yakdong_rx/patients.py`·`prescriptions.py`·`db.py` | 없음(새 계획서 선행) | 필수 | 이전 코드 없음. 새 명령·저장 대상 | |
| 2 | 코드 서명(인증서 비용·명의 결정) | DEV_PLAN-001:328, 후속 | 유효 | 배포·운영 | `.github/workflows/windows-build.yml` · `packaging/yakdong-rx.iss` | #11과 같은 워크플로 | 비필수 | 원장님 결정 「이번엔 안 함」. 001-N19에서 첫 실행 경고·SAC 차단 없음 | |
| 3 | 맥 배포판(.app·서명·공증) | DEV_PLAN-001:330, 후속 | 유효 | 기능 추가 | `.github/workflows/`(새 작업) · `src/yakdong_rx/desktop.py` | #2(서명 결정) | 필수 | 맥 배포물 없음. 새 배포 대상=기능 추가 | |
| 4 | 자동 업데이트 | DEV_PLAN-001:331, 후속 | 유효 | 기능 추가 | `src/yakdong_rx/desktop.py` · `.github/workflows/windows-build.yml` · `packaging/yakdong-rx.iss` | #2·#11(서명·증명이 있어야 안전한 갱신) | 필수 | 갱신 코드 없음. 외부 연동 추가 | |
| 5 | 기본 탑재 처방 데이터(저작권 만료 고전, 처방명은 `textnorm.clean`으로 적재) | DEV_PLAN-001:332, 후속 | 유효 | 기능 추가 | 별도 계획서 · `src/yakdong_rx/formulary.py` · `resources/schema.sql`(formula_template) · `docs/DATA-SOURCES.md` | #38(LIMIT)·#39(영문 정렬)이 대량 적재 때 함께 걸림 | 필수 | formula_template 적재 데이터 없음 | |
| 6 | 약재 자동완성 기본 후보 목록을 둘지 | DEV_PLAN-001:334, 후속 | 유효 | 결정 대기 | `src/yakdong_rx/routes_rx.py`(약재 후보, 365줄) · `herbs.py` | #5(출처 자료 공유) | 필수 | 후보는 이력에서만(routes_rx 365줄). 결정 결과가 기능 추가 | |
| 7 | 서식 좌표 1차 근거 문서 2종(실측 메모·정답지 PDF)을 옮길지 — 개인정보 확인 먼저 | DEV_PLAN-001:337, 후속 | 유효 | 조사 | `docs/`(옮길 경우) | #19(서식 좌표 지정 기능의 근거) | 비필수 | 미이식. 막히는 항목 없음 | |
| 8 | 부트 설정 읽기·쓰기를 `config.py` 공개 함수로 모으기 | DEV_PLAN-001:342, 후속 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/config.py`(124줄) · `settings.py`(244·481·495줄) | #36(같은 쓰기 경로의 재시도) | 비필수 | settings.py가 아직 `config._load_boot_settings` 직접 호출. 겉동작 동일 정돈 | |
| 9 | 설정 화면 경로 칸 「찾아보기」(폴더 고르기 창) | DEV_PLAN-001:343, 후속 | 유효 | 기능 추가 | `src/yakdong_rx/desktop.py` · `frontend/src/api/bridge.ts` · `frontend/src/features/settings/SettingsCards.tsx` | #10(ADR-002 갱신 — 창 다리 추가도 ADR-002 범위) | 필수 | 코드에 폴더 대화상자 없음. 사양서 3-4에 있는 단추 미구현 | |
| 10 | ADR-002 Status에 001-N18 이탈 3건 기록(CSP `'unsafe-eval'`·IE 폴백 방어·TS 5.9.3) | DEV_PLAN-001:345, 후속 | 유효 | 문서 | `docs/adr/ADR-002-desktop-shell-and-frontend.md` | 없음 | 필수 | ADR-002에 `unsafe-eval`·5.9.3 기재 없음. 구속 문서와 코드 불일치(갈리면 필수) | |
| 11 | 설치본 빌드 증명(attestation) — 저장소 공개 전환 때 | DEV_PLAN-001:346, 후속 | 유효 | 배포·운영 | `.github/workflows/windows-build.yml` | 선행 #12(공개 전환), #13(같은 파일) | 필수 | 워크플로에 SHA256만 있고 attest 없음. 산출물 추가=기능 추가 | |
| 12 | v0.1.0 릴리스 초안 게시·저장소 공개 전환 — 원장님 승인 대기 | DEV_PLAN-001:347, 후속 | 유효 | 결정 대기 | GitHub 릴리스·저장소 설정(코드 없음) | #11이 이 항목을 기다림. 001-N12 통과로 선행 해소 | 필수 | 001-N20: 비공개 초안까지만. #11을 막고 있음 | |
| 13 | GitHub 액션 커밋 해시 고정·Node 24 판·setup-uv·uv·Inno Setup 판 고정 | DEV_PLAN-001:348, 후속 | 유효 | 배포·운영 | `.github/workflows/windows-build.yml`(17·35·39·41·106줄 `@v4/@v5/@v6`, 94줄 ISCC) | #11·#2(같은 파일) | 필수 | 아직 태그 참조. Node 20 지원 종료 경고 — 방치 시 빌드 중단 | |
| 14 | 디자인 사양서 3-3 정리 — 「고치기」 단추 추가, 찾기 칸 이름표 위치 | DEV_PLAN-001:350, 후속 | 유효 | 문서 | `docs/design/DESIGN-SPEC.md`(266~275줄) | 없음 | 필수 | 사양서 3-3에 고치기 없음, 코드(PatientsPage 131줄)엔 있음. 명세·코드 불일치(갈리면 필수) | |
| 15 | FastAPI 기본 422가 입력값(`input`)을 되돌림 — 걷어낼지 | DEV_PLAN-001:351, 후속 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/app.py` | #33(같은 422 응답 문장) | 비필수 | app.py에 RequestValidationError 처리기 없음. 로컬 단일 클라이언트로 되돌아가는 것이라 결함 아님 | |
| 16 | 처방전 결제수단 단추 「현금 / 카드」가 1440 폭에서 두 줄로 꺾임 | DEV_PLAN-001:352, 후속 | 유효 | 기능 외 코드 수정 | `frontend/src/features/prescription/SideCards.tsx`(216~222줄, `w-24`) | 없음 | 필수 | 폭 그대로. 화면 결함 | |
| 17 | 공통 `ConfirmDialog`가 요청 중에도 Esc·바깥 누름으로 닫힘 — 처방전 환자 찾기 대화상자도 | DEV_PLAN-001:353, 후속 | 유효 | 기능 외 코드 수정 | `frontend/src/components/ui/ConfirmDialog.tsx`(35~37줄) · `frontend/src/features/prescription/PatientDialog.tsx` | #35(같은 처방전 화면 테스트) | 필수 | onOpenChange가 busy와 무관하게 onCancel 호출. 오작동 | |
| 18 | 저장된 처방의 갱신 이력 열람 화면 | DEV_PLAN-001:354, 후속 | 유효 | 기능 추가 | `src/yakdong_rx/prescriptions.py`(prescription_history) · `routes_rx.py` · `frontend/src/features/prescription/` · `frontend/src/app/routes.tsx` | 001-N12 발견(처방 다시 열기 경로, 계획서 미등재)과 같은 화면 줄기 · #34 | 필수 | 이력은 쌓이나 조회 API·화면 없음 | |
| 19 | 사용자 자기 xlsx 서식 + 셀 좌표 화면 지정(빈 칸 3개 처리 규칙 포함) | DEV_PLAN-001:359, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/sheetmap.py` · `export.py` · `config.py`(서식 검증) · `frontend/src/features/settings/` | #7(좌표 근거 문서) | 필수 | ADR-001이 좌표를 설정 파일로 빼지 않음(53줄). 미구현 | |
| 20 | 약종 자동 추가 약재(녹용 등) | DEV_PLAN-001:362, 유보 | 폐기 | 기능 추가 | `src/yakdong_rx/rules.py`(531줄 주석) · `settings.py` | — | 비필수 | 원장님 결정(2026-10-02)으로 폐기. 수요 발생 근거 없음 | |
| 21 | 첩수 자동 산정(구간을 설정으로 받아 되살림) | DEV_PLAN-001:365, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/rules.py`(17줄) · `settings.py` · `frontend/src/features/settings/` | 없음 | 필수 | 미이식(ADR-001 53줄). 되살리면 새 설정·동작 | |
| 22 | 가족 처방 표시를 환자 마스터로 옮길지 버릴지 | DEV_PLAN-001:367, 유보 | 폐기 | 결정 대기 | `docs/adr/ADR-001-portable-core.md`(53·321줄) | — | 비필수 | ADR-001이 「가족 처방 폐기(확정)」으로 이미 결정 — 계획서만 미결로 남음 | |
| 23 | [미룬 방어] WebView2 고정 버전(오프라인) 동봉 | DEV_PLAN-001:370, 유보 | 유효 | 배포·운영 | `packaging/yakdong-rx.iss` · `.github/workflows/windows-build.yml` | #13(같은 워크플로) | 비필수 | 001-N19에서 부트스트래퍼 실패 없음, 오프라인 실패 보고 없음 | |
| 24 | [미룬 방어] `TrustedHostMiddleware` 포트 검사 | DEV_PLAN-001:371, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/app.py`(226줄) · `config.py`(ALLOWED_HOSTS) | 없음 | 비필수 | 호스트 검사만 있음. 다른 포트 Host 재현 기록 없음 | |
| 25 | [미룬 방어] 클라이언트 검증 라이브러리(react-hook-form·zod) | DEV_PLAN-001:372, 유보 | 유효 | 기능 추가 | `frontend/package.json` · `frontend/src/features/*` | #33(저장 거절 문장) | 비필수 | 001-N12 「모두 정상」 보고, 불편 보고 0건 | |
| 26 | [미룬 방어] 처방 저장 중복 방지 멱등 키 | DEV_PLAN-001:373, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_rx.py` · `prescriptions.py` · `PrescriptionPage.tsx` | 없음 | 비필수 | 이중 저장 관측 기록 없음(001-N11 E2E 통과) | |
| 27 | [미룬 방어] 로그 끄기(마스킹보다 강한 처리) | DEV_PLAN-001:374, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/logsetup.py` · `app.py` | 없음 | 비필수 | 로그에서 개인정보 발견 기록 없음 | |
| 28 | [미룬 방어] 맥 개발 실행의 단일 실행 판정 | DEV_PLAN-001:375, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/desktop.py` · `dev.py` | 없음 | 비필수 | 두 서버 DB 충돌 사례 기록 없음 | |
| 29 | [미룬 방어] 개발 실행의 토큰 노출 차단 | DEV_PLAN-001:376, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/dev.py` · `config.py`(APP_DIR) | #28(같은 개발 실행 경로) | 비필수 | 맥 기본 자료 폴더에 실제 처방 유입 관측 기록 없음 | |
| 30 | [미룬 방어] CI 설치본 기동 시험(`/health`) | DEV_PLAN-001:377, 유보 | 유효 | 배포·운영 | `.github/workflows/windows-build.yml` | #13·#11·#23(같은 파일) | 비필수 | 설치본 기동 실패 0건(001-N19·N12 통과) | |
| 31 | [미룬 방어] WebView2 위 직접 E2E(`connectOverCDP`) | DEV_PLAN-001:378, 유보 | 유효 | 기능 외 코드 수정 | `frontend/e2e/`·Playwright 설정 | #30 | 비필수 | 설치본 전용 화면 버그 보고 0건 | |
| 32 | [미룬 방어] 같은 사용자 권한 프로그램 방어(DB 암호화·자격 증명 저장소) | DEV_PLAN-001:379, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/db.py` · `config.py` | 없음 | 비필수 | 공용 윈도우 계정 배포 대상이 계획서에 없음 | |
| 33 | 저장 요청이 pydantic 문턱(1,000자·100줄·태그 정원)을 넘으면 사유 없는 "저장하지 못했습니다" | DEV_PLAN-001:381, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_rx.py`(45·84~87줄) · `frontend/src/features/prescription/PrescriptionPage.tsx`(42·199줄) | #15(422 응답 손질과 같은 자리) | 필수 | 422는 `blocking` 갈래만 문장 처리. 사양서 2-1 「서버 사유를 문장으로」와 어긋남(갈리면 필수) | |
| 34 | 지운 처방을 연 채 되살리면 "지운 처방" 표시가 남음 — 여는 경로 생길 때 | DEV_PLAN-001:382, 유보 | 유효 | 기능 외 코드 수정 | `frontend/src/features/prescription/PrescriptionPage.tsx` · `DeletedPage.tsx` | 선행 #18·001-N12 발견(처방 다시 열기 경로) | 비필수 | 지운 처방을 여는 화면 경로가 아직 없어 지금은 재현 불가 | |
| 35 | 저장 응답 판 불일치 갈래 화면 테스트 · 저장 뒤 약재 후보 질의 일괄 재발사 | DEV_PLAN-001:383, 유보 | 유효 | 기능 외 코드 수정 | `frontend/src/features/prescription/PrescriptionPage.test.tsx` · `HerbTable.tsx`·`SuggestField.tsx` | #17·#33(같은 화면) | 비필수 | 테스트는 미리보기 판 2건뿐. 질의 재발사는 로컬이라 체감 없음 | |
| 36 | 윈도우 `settings.json` 교체(`os.replace`) 충돌 시 500 — 재시도 넣을지 | DEV_PLAN-001:384, 유보 | 유효 | 결정 대기 | `src/yakdong_rx/settings.py`(495줄) | #8(같은 쓰기 경로) | 비필수 | 재시도 없음. 001-N12 윈도우 실측에서 설정 저장 문제 보고 없음 | |
| 37 | 사용자 지정 서식 xlsx 압축 해제 크기 미검사 | DEV_PLAN-001:385, 유보 | 이미 반영 | 기능 외 코드 수정 | `src/yakdong_rx/export.py`(116·516줄) | — | 비필수 | `_read_template`가 압축 해제 총량 50MB 상한 검사(ea997df, 001-N5부터). config 검증은 목록만 읽음 | |
| 38 | 처방 서식 찾기에 SQL `LIMIT` 없음 — 대량 적재 때 | DEV_PLAN-001:386, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/formulary.py`(130~135줄) · `userformula.py`(185줄) | 선행 #5 | 비필수 | 전량 읽고 `rank`에서 자름. 지금 기본 서식 0건이라 체감 없음 | |
| 39 | 영문 처방명 찾기(대소문자 무시)와 접두 정렬(구분)이 어긋남 | DEV_PLAN-001:387, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/formulary.py`(`rank`·`search_templates`) · `userformula.py` | #38·#5(같은 함수) | 필수 | 정렬 오작동(결함). 영문명 드묾 — 갈리면 필수 | |
| 40 | 환자 화면 시험에 고치기 거절(422)·네트워크 오류 갈래 없음 | DEV_PLAN-001:388, 유보 | 유효 | 기능 외 코드 수정 | `frontend/src/features/patients/PatientsPage.test.tsx` | 없음 | 비필수 | 고치기 시험은 성공 1건(259줄)뿐. 테스트 보강 | |
| 41 | API 번호 칸 정수 범위 없음 → 2^63 이상은 500 | DEV_PLAN-001:389, 유보 | 유효(일부 반영) | 기능 외 코드 수정 | `src/yakdong_rx/routes_rx.py`(79·104·175·176·201·414·423·434·444줄) · `routes_formula.py`(141·151·189줄) | 없음 | 필수 | `routes_patient.py`는 001-N8에서 `PatientId`(ge=1, le=2^63-1)로 닫힘. 처방·서식 경로는 그대로 500 | |

| 42 | 저장한 처방을 다시 여는 화면 경로(환자별 처방 목록 → 처방 열기) | DEV_PLAN-001 후속(2026-10-05 추가), nodes/001-N12.md 「발견」 | 유효 | 기능 추가 | `src/yakdong_rx/prescriptions.py` · `routes_rx.py` · `frontend/src/features/prescription/` · `frontend/src/features/patients/` | #18·#34(같은 화면 줄기) | 필수 | 원장님 질의(2026-10-05)에서 발견 | |

<!-- 2026-10-05 2차 추가: 원장님 사용 의견(a728a11)으로 계획서 후속 작업에 들어온 7건. 같은 날 수확이라 재수확 없이 메인이 직접 적었다 -->
| 43 | 창 시작 위치·크기 기억(화면 밖이면 기본 위치) | DEV_PLAN-001 후속(2026-10-05 2차) | 유효 | 기능 추가 | `src/yakdong_rx/desktop.py` · `config.py`(자료 폴더) | 없음 | 필수 | 창 위치 저장 코드 없음 | |
| 44 | 약종 버튼 — 입력칸과 구분(모양·색)·가운데 정렬·긴 이름 축소/2줄 표시 | 같음 | 유효 | 기능 외 코드 수정 | `frontend/src/features/prescription/PrescriptionPage.tsx` | 없음 | 필수 | 겉모양 개선(원장님 사용 의견) | |
| 45 | 물양 둘째 줄 미사용 시 화면에서 값·`cc`까지 숨김 | 같음 | 유효 | 기능 외 코드 수정 | `frontend/src/features/prescription/SideCards.tsx` | 없음 | 필수 | 화면 표시만. 엑셀 발행물은 새 계획서로 | |
| 46 | 결제일 달력 입력·`yyyy-mm-dd` 틀 표시 | 같음 | 유효 | 기능 추가 | `frontend/src/features/prescription/SideCards.tsx` | #47(같은 카드) | 필수 | 새 입력 수단 | |
| 47 | 참고 칸은 버튼으로만 입력, 메모의 기타주의 「참고」 입력줄 제거 | 같음 | 유효 | 기능 추가 | `frontend/src/features/prescription/SideCards.tsx` | #46(같은 카드) | 필수 | 입력 방식 변경 — 갈리면 기능 추가 | |
| 48 | 환자 찾기 버튼 모양 통일·「새로 입력」/「불러오기」 개명·자동 신규 등록 안내 | 같음 | 유효 | 기능 외 코드 수정 | `frontend/src/features/prescription/PrescriptionPage.tsx` · `PatientDialog.tsx` | 없음 | 필수 | 문구·모양 | |
| 50 | 날짜 칸 달력 통일 — 처방일에도 달력, 달력 그림을 입력칸 안 맨 오른쪽 초록 계열로 | DEV_PLAN-001 후속(2026-10-05 3차) | 유효 | 기능 추가 | `frontend/src/features/prescription/PrescriptionPage.tsx` · `SideCards.tsx` · `frontend/src/components/ui/TextField.tsx` | F6(결제일 달력) | 필수 | 원장님 사용 의견(F6 육안 확인 뒤) | |
| 51 | 처방 서식 창 닫기 X 단추 키우기 | DEV_PLAN-001 후속(2026-10-05 4차) | 유효 | 기능 외 코드 수정 | `frontend/src/features/prescription/PrescriptionPage.tsx`(「처방 서식 닫기」) | 없음 | 필수 | 원장님 사용 의견 — 누르기 작음 | |
| 52 | 약종 삭제(템플릿 하나를 통째로 지움 — 칸 번호는 당기지 않음) | 같음 | 유효 | 기능 추가 | `frontend/src/features/settings/SettingsCards.tsx` · `src/yakdong_rx/settings.py` | 없음 | 필수 | 원장님 사용 의견. 지금은 이름만 손으로 비울 수 있음. 저장된 처방이 칸 번호로 약종을 가리킴 | |
| 53 | 창 위치 기억 보강 — ① 최대화 상태 기억 ② 배율이 다른 모니터의 좌표 단위 확인(윈도우 실기 배율 150% 먼저) | DEV_PLAN-001 후속(F8 리뷰 유보) | 유효 | 기능 추가 | `src/yakdong_rx/desktop.py` | F8(창 위치 기억) | 필수 | 최대화한 채 닫으면 일반 창으로 열림 · 혼합 배율 좌표 어긋남 가능 | |
| 54 | 둘째 식 끈 동안 엑셀 발행물 둘째 줄 `0 cc` 비우기 | DEV_PLAN-001 후속(2026-10-05 5차) | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/export.py` · `src/yakdong_rx/publish.py` | F5-파생(저장에서 둘째 줄 무시) | 필수 | 원장님 사용 의견 — 화면은 숨는데 종이에 `0 cc`. ADR-001 결정 3-5 개정 | |
| 49 | 처방전 서식 파일 변경 비활성화(칸 숨김 + 발행은 기본 서식 고정) | 같음 | 유효 | 기능 추가 | `src/yakdong_rx/publish.py` · `frontend/src/features/settings/SettingsCards.tsx` | 유보 「서식 좌표 지정」 | 필수 | 설정 제거 — 갈리면 기능 추가 | |

## 정리 게이트 결과 (2026-10-05)

항목 표의 `대장 상태` 칸은 아래로 갈음한다.

| 대장 상태 | 항목 |
|---|---|
| 닫힘(무효 — 출처에서 제거) | #20 · #22 · #37 |
| 유보(비필수 강등, 후속→유보 이동) | #8 · #15 |
| 유보(출처가 이미 유보) | #24 · #25 · #26 · #27 · #28 · #29 · #31 · #32 · #34 · #35 · #38 · #40 |
| 보류(코드 아님) | 결정 대기 #6 · #12 · #36 / 배포·운영 #2 · #11 · #13 · #23 · #30 / 문서 #10 · #14 / 조사 #7 |
| 보류(미승인) | #1 · #3 · #4 · #5 · #18 · #19 · #21 |
| 대기(편성 대상) | 기능 외 #16 · #17 · #33 · #39 · #41 / 기능 추가(승인) #9 · #42 |
| 대기(편성 대상, 2차) | 기능 외 #44 · #45 · #48 / 기능 추가(승인 — 원장님이 7건을 직접 요청하고 "진행해줘", 2026-10-05) #43 · #46 · #47 · #49 |
| 대기(편성 대상, 3차) | 기능 추가(승인 — 원장님이 직접 요청, 2026-10-05) #50 |
| 대기(편성 대상, 4차) | 기능 외 #51 / 기능 추가(승인 — 원장님이 직접 요청, 2026-10-05) #52 |
| 대기(편성 대상, 5차) | 기능 추가(승인 — 원장님이 등재 지시, 2026-10-05) #53 (F8-파생에서 정식 항목으로) |

- F1 회수 메모: #16 결제수단 단추는 글자 폭에 맞췄다 — 1440 폭에서 금액 칸 너비 육안 확인은 원장님 몫. 리뷰 유보: 기본 422의 입력값 되돌림은 #15와 같은 항목.
- F2 회수 메모: #41의 약종 칸(`medicine_kind_slot`)은 저장 검증이 DB 전에 "약종을 알 수 없습니다"로 막아 500이 재현되지 않아 범위를 두지 않았다. 0·음수 번호는 404 대신 422가 된다(화면 동작은 같음).
- F3 회수 메모: 화면 경로표(`routes.tsx`)는 소유 약속대로 두고, 환자 화면 줄에 「처방 목록」 대화상자를 붙여 기존 `?id=` 열기로 보낸다. 서버는 `GET /api/prescription/patient/{patient_id}`(지운 처방 제외, 200건 상한·총 건수). 지운 처방은 여전히 화면에서 열 수 없어 #34는 그대로 재현 불가.
- F4 회수 메모: 창 다리에 셋째 메서드 `choose_folder`(자기 출처일 때만, 인자 없음)를 더해 발행물 저장 폴더·백업 폴더 칸에 「찾아보기」를 붙였다. 서식 파일 칸은 사양서에 단추가 없어 두지 않았다. 다리가 없는 개발 실행(브라우저)에서는 단추를 숨긴다. ADR-002 4-3의 「메서드 둘」 정정은 #10에 덧붙였다. 설치본에서 창이 실제로 뜨는지 육안 확인은 원장님 몫.
- F5 회수 메모: 약종 단추는 공용 `OptionGroup`(사용처 약종 하나)을 고쳤다 — 색 채운 알약·가운데 정렬·네 자 초과 14px 두 줄. 둘째 줄 숨김은 서버가 처방전 옵션에 `liquid2_enabled`를 실어 화면이 따른다. 메뉴 개명으로 ADR-002 2-5 「`Nav.tsx` 001-N18 소유, 고치지 않는다」(병렬 노드 시절 약속)를 원장님 지시로 넘었다 — 경로·화면 제목 「환자」는 그대로. 찾기 창 안내는 "자동 등록"이 아니라 "확인 뒤 등록" — 묻지 않고 만들지 않는 기존 동작(ADR-001 §2-1-2)을 바꾸지 않았다. 약종 단추·찾기 창의 육안 확인은 원장님 몫.
- F6 회수 메모: 결제일 칸 옆 달력 단추가 겹쳐 둔 날짜 칸(`type="date"`)의 달력을 띄우고 고른 값을 그대로 넣는다. 참고 자유 입력줄은 없앴으나, 예전 처방에 참고 글이 남아 있으면(발행이 인쇄함) 지울 수 있게 「참고(예전 입력)」 칸을 보인다. 설치본에서 달력이 뜨는지 육안 확인은 원장님 몫.
- F7 회수 메모: 발행은 언제나 함께 깔린 기본 서식을 쓰고, 설정 화면의 서식 파일 칸을 없앴다. 숨긴 칸에 남은 옛 경로의 파일이 지워지면 설정 저장 전체가 막히므로, 착지 파일 밖인 `routes_settings.py`에서 서식 칸을 받되 저장·검증하지 않게 했다(재현 테스트 포함).
- F8 회수 메모: 창이 옮겨지거나 크기가 바뀔 때마다 기억해 두었다가 창이 닫힌 뒤 자료 폴더 `window.json`에 적는다. 다음 실행 때 제목줄이 지금 붙은 화면에 걸치지 않으면(모니터 뗌·최소화) 기본 자리로 연다. 최소화될 때의 알림은 기록하지 않는다. 윈도우 설치본에서 실제로 그 자리에 열리는지 육안 확인은 원장님 몫.
- F9 회수 메모: 공용 입력칸에 달력 켜기를 더해 처방일·결제일 칸 안 오른쪽에 초록(주색) 달력 그림 단추를 둔다 — 칸 밖 그림 단추는 없앴다. 고른 값은 yyyy-mm-dd 그대로 들어가고 서버가 저장 때 정리한다. 처방일이 「2026.10.4」 꼴이면 달력은 오늘 달로 열린다(화면은 날짜 모양을 바꾸지 않는다). 설치본에서 달력이 뜨는지·칸 너비 육안 확인은 원장님 몫.
- F5-파생 회수 메모: 둘째 식을 끈 동안 직접 입력 둘째 줄은 저장 검증에서 읽지 않고 빈 값으로 저장한다. 발행은 저장값을 읽어 빈 값을 0으로 찍으므로 `export.py`는 고치지 않았다. 리뷰 기각 2건 — 끈 동안 직접 입력은 빈 값·자동 계산은 0으로 저장(종이는 같음, 기존 테스트가 빈 값 고정), 끈 채 저장한 처방을 켠 뒤 열면 둘째 줄을 채워야 저장(변경 전과 같음).
- F10 회수 메모: 처방 서식 창 닫기 단추를 누름 영역 48px·X 그림 24px·한 단계 진한 색으로 키웠다. 공용 단추의 아이콘 변형과 크기·색 클래스가 겹쳐 덮어쓰기 표시(`!`)를 붙였다 — 같은 요구가 또 생기면 공용 단추에 큰 아이콘 변형을 둔다(리뷰 의견). 육안 확인은 원장님 몫.
- F11 회수 메모: 설정 약종 카드의 줄마다 「지우기」(약종 N 지우기) 단추가 그 줄 네 칸을 비운다 — 저장해야 반영되고, 네 칸이 다 비면 단추가 꺼진다. 서버는 이름 빈 약종의 빈 숫자 칸을 예전처럼 두지 않고 0(채운 적 없음 — 설정 화면에 빈 칸으로 보임)으로 되돌린다. 이름만 비우고 숫자를 남기면 예전대로 숫자를 검증해 저장. 칸 번호는 당기지 않는다. 리뷰 기각 1건 — 지우기 단추 40px(다른 아이콘 단추와 같음). 지운 약종으로 저장된 옛 처방은 보류(파생) F11-파생.
- F12 회수 메모: `window.json`에 최대화 여부를 더해 다음 실행에 최대화로 연다(칸 없는 예전 파일은 보통 창). 윈도우는 최대화·복원·이동 알림이 알림마다 다른 스레드로 와 순서를 믿을 수 없어, 닫는 순간 창에게 되돌아갈 보통 창 자리(`RestoreBounds`, 창 DPI로 나눠 pywebview와 같은 단위)와 최대화 여부(최소화 중이면 배치 정보의 「최대화로 돌아감」)를 묻는다. 맥은 알림 기록만 쓴다(전체 화면인 채 닫으면 크기가 남을 수 있음 — 개발 전용). ②는 코드로 단위 차이를 확인했으나 실기 없이 확정하지 못해 고치지 않고 F12-파생으로 분리. 원장님 윈도우 확인 몫: 최대화한 채 닫고 다시 열면 최대화인지, 그 상태에서 「이전 크기로」를 누르면 최대화 전 크기·자리로 돌아가는지(최대화로 열자마자 닫은 경우 포함).
- F12 실기 결함(원장님 보고 2026-10-05): 최대화 → 복귀 → 이동 → 종료하면 복귀 자리로 열렸다. WinForms `RestoreBounds`가 복귀 뒤에도 복귀 자리를 남겨 두기 때문 — 보통 상태면 `Bounds`를 쓰도록 고침(0.9.1, 재현 테스트 포함).
- #13(GitHub 액션 판 고정)은 원장님 지시(2026-10-05)로 처리 — 액션 5개 커밋 해시·Node 24 판, uv 0.12.5. Inno 판 검사는 ISCC.exe 파일 판 정보가 0.0.0.0이라 빼고 설치 폴더 이름(6판)에 맡김. 푸시 빌드 run 37261071014 성공(Inno Setup 6.7.1).

## 묶음 표

| 묶음ID | 구분 | 항목 | 착지 파일 | 출처 계획서 | 상태 | 위임처 | 워크트리 |
|---|---|---|---|---|---|---|---|
| F1 | 기능외 | #16 · #17 · #33 | `frontend/src/features/prescription/SideCards.tsx` · `frontend/src/components/ui/ConfirmDialog.tsx` · `frontend/src/features/prescription/PatientDialog.tsx` · `frontend/src/features/prescription/PrescriptionPage.tsx` · `src/yakdong_rx/routes_rx.py` | DEV_PLAN-001 | 완료 | — | — |
| F2 | 기능외 | #39 · #41 | `src/yakdong_rx/formulary.py` · `userformula.py` · `routes_rx.py` · `routes_formula.py` | DEV_PLAN-001 | 완료 | — | — |
| F2-파생 | 기능외 | 행 번호 상한 정의 두 곳 합치기(F2 리뷰 유보, 계획서 유보 작업에 등재) | `src/yakdong_rx/routes_patient.py` · `routes_rx.py` | DEV_PLAN-001 | 완료(원장님 지시 2026-10-05) | — | — |
| F3 | 기능 | #42 | `src/yakdong_rx/prescriptions.py` · `routes_rx.py` · `frontend/src/features/prescription/` · `frontend/src/features/patients/` · `frontend/src/app/routes.tsx` | DEV_PLAN-001 | 완료 | — | — |
| F3-파생 | 기능외 | 환자별 처방 목록의 비 ISO 처방일 정렬(F3 리뷰 유보) · 디자인 사양서 3-3에 「처방 목록」 반영(문서), 둘 다 계획서 유보 작업에 등재 | `src/yakdong_rx/prescriptions.py` · `docs/design/DESIGN-SPEC.md` | DEV_PLAN-001 | 완료(원장님 지시 2026-10-05) — 정렬은 코드 변경 없이 닫음(저장 검증이 막음, #1에 ISO 적재 조건 이관) · 사양서 3-3에 「처방 목록」·「고치기」 반영 | — | — |
| F4 | 기능 | #9 | `src/yakdong_rx/desktop.py` · `frontend/src/api/bridge.ts` · `frontend/src/features/settings/SettingsCards.tsx` | DEV_PLAN-001 | 완료 | — | — |
| F5 | 기능외 | #44 · #45 · #48 | `frontend/src/features/prescription/PrescriptionPage.tsx` · `SideCards.tsx` · `PatientDialog.tsx` | DEV_PLAN-001 | 완료 | — | — |
| F5-파생 | 기능외 | 둘째 식 끔 동안 직접 입력 둘째 줄 값을 서버가 그대로 검증·저장·발행(F5 리뷰 유보, 계획서 후속 작업에 등재) — 결정(원장님 2026-10-05): 끈 동안 둘째 줄은 검증·저장·발행 모두에서 무시 | `src/yakdong_rx/prescriptions.py` · `export.py` | DEV_PLAN-001 | 완료 | — | — |
| F6 | 기능 | #46 · #47 | `frontend/src/features/prescription/SideCards.tsx` | DEV_PLAN-001 | 완료 | — | — |
| F7 | 기능 | #49 | `src/yakdong_rx/publish.py` · `frontend/src/features/settings/SettingsCards.tsx` | DEV_PLAN-001 | 완료 | — | — |
| F7-파생 | 기능외 | 서식 경로 칸의 남은 자리(칸 정의·검증 함수·응답 칸·DB 옛 값) 정리(F7 리뷰 유보, 계획서 후속 작업에 등재) | `src/yakdong_rx/settings.py` · `config.py` · `routes_settings.py` | DEV_PLAN-001 | 보류(파생) | — | — |
| F8 | 기능 | #43 | `src/yakdong_rx/desktop.py` | DEV_PLAN-001 | 완료 | — | — |
| F9 | 기능 | #50 | `frontend/src/features/prescription/PrescriptionPage.tsx` · `SideCards.tsx` · `frontend/src/components/ui/TextField.tsx` | DEV_PLAN-001 | 완료 | — | — |
| F10 | 기능외 | #51 | `frontend/src/features/prescription/PrescriptionPage.tsx` | DEV_PLAN-001 | 완료 | — | — |
| F11 | 기능 | #52 | `frontend/src/features/settings/SettingsCards.tsx` · `src/yakdong_rx/settings.py` | DEV_PLAN-001 | 완료 | — | — |
| F11-파생 | 기능외 | 지운 약종으로 저장된 옛 처방 — 약종 선택이 비어 보이고 다시 저장하면 막힘, 선택을 비울 길 없음(F11 착수 확인, 계획서 후속 작업에 등재) | `frontend/src/features/prescription/SideCards.tsx` · `src/yakdong_rx/rules.py` | DEV_PLAN-001 | 보류(파생) | — | — |
| F12 | 기능 | #53 (F8-파생에서 등재) | `src/yakdong_rx/desktop.py` | DEV_PLAN-001 | 완료(① 최대화 기억) | — | — |
| F12-파생 | 기능외 | #53 ② 배율 단위 — 화면 목록과 저장 좌표의 단위가 달라 화면 밖 판정이 150%에서 어긋날 수 있음. 윈도우 실기 확인 먼저(계획서 후속 작업에 절차 등재) | `src/yakdong_rx/desktop.py` | DEV_PLAN-001 | 보류(파생) | — | — |
| F13 | 기능외 | #54 | `src/yakdong_rx/export.py` · `src/yakdong_rx/publish.py` | DEV_PLAN-001 | 완료 | — | — |
