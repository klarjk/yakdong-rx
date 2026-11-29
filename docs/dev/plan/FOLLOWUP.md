# 후속·유보 항목 대장

harvested: 2026-11-24

출처 계획서(섹션 줄 범위):
- `docs/dev/plan/DEV_PLAN-001-core-and-settings.md` — 「## 후속 작업」(322~373줄)·「## 유보 작업」(375~416줄)
- `docs/dev/plan/DEV_PLAN-002-excel-migration.md` — 「## 후속 작업」(111~115줄)·「## 유보 작업」(117~142줄)
- `docs/dev/plan/DEV_PLAN-003-extension-slots-and-switchover.md` — 「## 후속 작업」(161~175줄)·「## 유보 작업」(177~197줄)
- `docs/dev/plan/DEV_PLAN-004-formula-source-and-publish-place.md` — 「## 후속 작업」(121~123줄)·「## 유보 작업」(125~131줄)
- `docs/dev/plan/DEV_PLAN-005-console-look-and-flow.md` — 「## 후속 작업」(123~130줄)·「## 유보 작업」(132~142줄)

수집 규칙: 다섯 계획서의 「후속」·「유보」 섹션 항목 전부(체크박스·서술형 무관, 닫힌 [x] 포함). HTML 주석 줄은 제외.
줄 번호는 항목 첫 줄이다. 유효성은 체크박스가 아니라 코드·git log 대조로 판정했다. 「이미 반영」·「폐기」 항목의 필수성은 `—`.
이전 대장(harvested 2026-10-05, 001만)의 보류 표시는 항목 원문이 그때 계획서(5235c69)와 같은 것만 옮겼다 —
구 #1(데이터 이전)은 원문이 바뀌어 옮기지 않았다. 다른 대장 상태는 이월하지 않는다.
용어는 각 계획서 「## 용어」(약종·총물량·본체·확장·확장 자리·원본 콘솔·서식 출처 자리·발행 위치 자리·임시 번호 환자군 등)를 따른다.

## 계획서 간·계획서 내부 불일치

1. **사본 — 개발 토큰 노출 차단.** DEV_PLAN-001:403(ADR-002, 조건: 맥 기본 자료 폴더에 실제 처방 유입)과 DEV_PLAN-003:195(ADR-004, 조건: 결정 8-6이 있는데도 실사용 폴더를 연 사례)가 같은 방어를 두 조건으로 따로 둔다 — #38 · #101.
2. **겹침 — DB 암호화.** DEV_PLAN-001:406(같은 사용자 권한 방어: DB 암호화·자격 증명 저장소)과 DEV_PLAN-003:184(DB 암호화와 복구 열쇠)가 같은 착지(`db.py`)를 서로 다른 조건으로 둔다 — #41 · #90.
3. **한쪽만 갱신 — CI 설치본 확인.** DEV_PLAN-001:404·405(설치본 기동 시험·WebView2 직접 E2E)는 열린 채인데 DEV_PLAN-003의 003-N9(2ee523c)가 둘 다 넣었다 — #39 · #40.
4. **한쪽만 갱신 — 데이터 이전.** DEV_PLAN-001:325는 열린 채인데 DEV_PLAN-002는 완료다 — #1.
5. **한쪽만 갱신 — 앱 안 인쇄.** DEV_PLAN-001:382 [새 계획서]는 열린 채인데 DEV_PLAN-005(005-N10)가 넣었다. 그 항목이 든 「흑백 인쇄 모드·결제 정보 인쇄 설정 적용」은 DEV_PLAN-005·console-look 사양서 7절 어디에도 없다 — #28.
6. **뒤 계획서가 대체 — 처방일 달력.** DEV_PLAN-001:357 [x](처방일에도 달력)를 005-N6 지면이 대체해 처방일 달력이 없다. 공용 입력칸의 달력 켜기가 쓰임 0인데 DEV_PLAN-005:128 「쓰임 0건 공용 부품」 목록에 빠져 있다 — #14 · #113.
7. **근거 낡음 — 지운 약종 옛 처방.** DEV_PLAN-001:370의 착지 `SideCards.tsx`는 005-N6에서 없어졌고(지금 `Paper.tsx` 약종 선택), 「선택을 비울 길이 없다」는 「고르지 않음」 선택지로 일부 풀렸다 — #22.
8. **조건 발생·미갱신 — 지운 처방 표시.** DEV_PLAN-001:409의 「지운 처방을 여는 경로가 생길 때」가 005에서 생겼는데(지운 처방 열기 안내) 항목이 그대로다 — #42.
9. **근거 낡음 — 다리 메서드 수.** DEV_PLAN-001:345는 「둘 → 셋(`choose_folder`)」으로 고치라 하나, 002-N4가 `choose_import`·드롭 처리기를 더해 지금 넷 이상이다 — #8.
10. **근거 낡음 — 릴리스 판.** DEV_PLAN-001:348이 v0.1.0 초안 게시를 말하나 판은 0.18.6이다 — #10.
11. **같은 문서 두 항목.** DEV_PLAN-001:350(DESIGN-SPEC 3-3)과 DEV_PLAN-005:125(DESIGN-SPEC 2절·2-7·2-9)가 같은 사양서를 따로 다룬다. 005-N7이 환자 화면을 바꿨는데 3-3은 005 항목 범위에 없다 — #11 · #110.
12. **전제 충돌 — 맥 창 자리.** DEV_PLAN-001 F12 회수 메모(이전 대장)는 맥 전체 화면 빈자리를 「개발 전용」으로 넘겼고, DEV_PLAN-003:166은 맥 실사용을 근거로 다시 올렸다. 같은 함수(`desktop.py` 창 자리 저장)를 #16과 함께 건드린다 — #16 · #76.
13. **방향 명시 필요 — 첩수 자동 산정.** DEV_PLAN-001:394(사용자가 원하면 설정으로 되살림)와 DEV_PLAN-005 전제 9(「첩수 자동 산정은 옮기지 않는다」)가 나란히 있다. 005 전제는 원본 이식 거절이라 001 항목과 모순은 아니나 두 계획서 어디에도 그 관계가 적혀 있지 않다 — #31.
14. **한쪽만 닫힘 — 이름 없는 약재 줄 알림.** DEV_PLAN-002:129 [미룬 방어]는 열린 채인데 nodes/003-N4.md:17이 「되살리지 않는다」로 닫았다 — #59.
15. **한쪽만 갱신 — 설정 단추 높이.** DEV_PLAN-003:175는 열린 채인데 005-N7이 그 덮어쓰기를 없앴다 — #85.
16. **뒤 계획서가 무의미하게 함 — 앱 고르기 창.** DEV_PLAN-003:182는 005-N10이 발행 뒤 열기를 없애 생기지 않는 창을 다룬다 — #89.
17. **한쪽만 갱신 — 메모 바뀜 안내.** DEV_PLAN-004:123은 열린 채인데 005-N6의 자리 부품 서식 찾기가 안내를 남긴다 — #104.
18. **조건 발생·반영·미체크.** DEV_PLAN-005:142 [미룬 방어]는 조건이 일어나 1e62982가 반영했는데 체크가 열린 채다 — #124.

## 항목 표

| # | 요지 | 출처(계획서:줄, 후속/유보) | 유효성 | 성격 | 착지 파일 | 의존 | 필수성 | 판정 근거 | 대장 상태 |
|---|------|------|--------|------|-----------|------|--------|-----------|-----------|
| 1 | 데이터 이전 도우미(폴더 보관형·청구 프로그램 두 갈래), 옮길 때 처방일 ISO | DEV_PLAN-001:325, 후속 | 이미 반영 | 기능 추가 | DEV_PLAN-002(완료) · `src/yakdong_rx/prescriptions.py:504`(`insert_imported`) · `importing.py` | — | — | 항목 스스로 「DEV_PLAN-002로 착수, 그 계획서가 샘플 템플릿 + 수동 가져오기로 대체」. DEV_PLAN-002 완료(c8207f8, 002-N6 실제 파일 확인). 가져오기도 화면 저장과 같은 `_normalized_fields`를 지남. 원문이 이전 대장 때와 달라 보류 표시 미이월 (구 #1) |  |
| 2 | 코드 서명(인증서 비용·명의) | DEV_PLAN-001:329, 후속 | 유효 | 배포·운영 | `.github/workflows/windows-build.yml` · `packaging/yakdong-rx.iss` | #4 · #9(같은 워크플로) | 비필수 | 원장님 결정(2026-10-02) 「이번엔 안 함」. 워크플로에 서명 단계 없음 (구 #2) | DEV_PLAN-011로 이관 |
| 3 | 맥 배포판(.app·서명·공증) | DEV_PLAN-001:331, 후속 | 일부 반영 | 기능 추가 | `.github/workflows/`(새 작업) · `src/yakdong_rx/desktop.py` | #2(서명 결정) | 필수 | 맥 분기는 제작자 맥 앱으로 실사용(ADR-004, 비공개 확장 저장소가 묶음). 공개 배포물은 여전히 윈도우 설치본뿐 (구 #3) | 보류(미승인) |
| 4 | 자동 업데이트 | DEV_PLAN-001:332, 후속 | 유효 | 기능 추가 | `src/yakdong_rx/desktop.py` · `.github/workflows/windows-build.yml` · `packaging/yakdong-rx.iss` | #2 · #9(서명·증명이 있어야 안전한 갱신) | 필수 | 판 확인·내려받기 코드 없음 (구 #4) | 보류(미승인) |
| 5 | 기본 탑재 처방 데이터(저작권 만료 고전, 처방명은 `textnorm.clean`으로 적재) | DEV_PLAN-001:333, 후속 | 유효 | 기능 추가 | 별도 계획서 · `src/yakdong_rx/formulary.py:149` · `resources/schema.sql:145`(formula_template) · `docs/DATA-SOURCES.md` | #45(LIMIT)가 대량 적재 때 걸림 · #6(출처 자료 공유) | 필수 | resources에 schema.sql·처방전.xlsx뿐, formula_template 적재 자료 없음 (구 #5) | 보류(미승인) |
| 6 | 약재 자동완성 기본 후보 목록을 둘지 | DEV_PLAN-001:335, 후속 | 유효 | 결정 대기 | `src/yakdong_rx/routes_rx.py:441`(`herb_suggestions`) · `herbs.py:74` | #5 | 필수 | 후보는 이력에서만. 결정 결과가 기능 추가 (구 #6) |  |
| 7 | 서식 좌표 1차 근거 문서 2종(실측 메모·정답지 PDF)을 옮길지 — 병원 고유·환자 정보 확인 먼저 | DEV_PLAN-001:338, 후속 | 유효 | 조사 | `docs/`(옮길 경우) | #30(서식 좌표 지정의 근거) | 비필수 | 미이식. 원본 저장소 쪽 자료라 이 수확에서 열지 않음. 막히는 항목 없음 (구 #7) |  |
| 8 | ADR-002 Status에 001-N18 이탈 3건(CSP `unsafe-eval`·IE 폴백 방어·TS 5.9.3) + 4-3 「다리 메서드 둘뿐」 정정 | DEV_PLAN-001:345, 후속 | 유효 | 문서 | `docs/adr/ADR-002-desktop-shell-and-frontend.md:511` | — | 필수 | ADR-002에 `unsafe-eval`·5.9.3 기재 없음, 511줄 「메서드 둘뿐」 그대로. 실제 다리는 `get_token`·`set_dirty`·`choose_folder`·`choose_import` 넷(desktop.py:546~555)과 드롭 처리기(632) — 항목의 「셋」도 낡음. 구속 문서·코드 불일치 (구 #10) |  |
| 9 | 설치본 빌드 증명(attestation) — 저장소 공개 전환 때 | DEV_PLAN-001:347, 후속 | 유효 | 배포·운영 | `.github/workflows/windows-build.yml:110~123` | 선행 #10(공개 전환) · #2 | 필수 | SHA256 지문만, attest 없음. 공개 전환과 묶인 산출물 추가 (구 #11) | DEV_PLAN-011로 이관 |
| 10 | v0.1.0 릴리스 초안 게시·저장소 공개 전환 — 원장님 승인 대기 | DEV_PLAN-001:348, 후속 | 유효 | 결정 대기 | GitHub 릴리스·저장소 설정(코드 없음) | #9가 이 항목을 기다림 · #82(베타 모집) | 필수 | 저장소는 지금 비공개(DECISIONS-005 #4 「공개 예정」). 판은 0.18.6인데 항목은 v0.1.0 기준 (구 #12) | DEV_PLAN-011로 이관 |
| 11 | 디자인 사양서 3-3 정리 — 찾기 칸 이름표가 2-3 「이름표는 칸 위」와 어긋남 | DEV_PLAN-001:350, 후속 | 유효 | 문서 | `docs/design/DESIGN-SPEC.md:291~307` | #110(같은 사양서 2절) · 005-N7 환자 화면 개편 | 필수 | 3-3 「카드 위 너비 480 입력칸」 서술 그대로. 005-N7(143e840)이 환자 화면 모양을 바꿨는데 3-3은 005에서 고쳐지지 않음. 명세·코드 불일치 (구 #14) |  |
| 12 | 저장된 처방의 갱신 이력 열람 화면 | DEV_PLAN-001:352, 후속 | 유효 | 기능 추가 | `src/yakdong_rx/prescriptions.py:620`(이력 쌓기) · `routes_rx.py`(조회 API 없음) · `frontend/src/features/prescription/` | — | 필수 | prescription_history는 쌓기만, 조회 API·화면 없음 (구 #18) | 보류(미승인) |
| 13 | [x] 창 시작 위치·크기 기억 | DEV_PLAN-001:356, 후속 | 이미 반영 | 기능 추가 | `src/yakdong_rx/desktop.py:376~488` | — | — | 9e71923(F8) |  |
| 14 | [x] 날짜 칸 달력 통일(처방일 달력·칸 안 초록 달력 그림) | DEV_PLAN-001:357, 후속 | 이미 반영 | 기능 추가 | `frontend/src/features/prescription/Paper.tsx:350·551` · `frontend/src/components/ui/TextField.tsx:24·65` | #113(쓰임 0 부품) | — | c576b85로 반영 뒤 005-N6 지면 화면이 대체 — 처방일은 글 칸만(Paper 350), 결제일만 날짜 칸(551). 공용 입력칸의 달력 켜기(`calendar`)는 이제 쓰임 0 |  |
| 15 | [x] 창 위치 기억 보강 ① 최대화 상태 기억 | DEV_PLAN-001:358, 후속 | 이미 반영 | 기능 추가 | `src/yakdong_rx/desktop.py:388·474` | — | — | 97f9b4e·29a29f8(F12) |  |
| 16 | 창 위치 기억 보강 ② 배율 단위 — 150%에서 화면 밖 판정이 단위를 섞음, 실기 확인 먼저 | DEV_PLAN-001:359, 후속 | 유효 | 수동 검증 | `src/yakdong_rx/desktop.py:497`(`window_geometry`)·`811`(화면 목록) | #76(같은 창 자리 저장 코드) | 필수 | 실기 확인 기록 없음. 어긋나면 화면 밖 판정 결함 (구 F12-파생) | 보류(파생) |
| 17 | [x] 둘째 식 끈 동안 발행물 둘째 줄 비우기 | DEV_PLAN-001:362, 후속 | 이미 반영 | 기능 외 코드 수정 | `src/yakdong_rx/export.py` · `publish.py` | — | — | e14a6ae(F13) |  |
| 18 | [x] 결제일 달력·`yyyy-mm-dd` 틀 | DEV_PLAN-001:363, 후속 | 이미 반영 | 기능 추가 | `frontend/src/features/prescription/Paper.tsx:546~556` | — | — | c7cb1ab(F6). 005 지면에서도 결제일 날짜 칸 유지 |  |
| 19 | [x] 참고 칸은 버튼으로만, 기타주의 「참고」 입력줄 제거 | DEV_PLAN-001:364, 후속 | 이미 반영 | 기능 추가 | `frontend/src/features/prescription/Paper.tsx` | — | — | c7cb1ab(F6) |  |
| 20 | [x] 처방전 서식 파일 변경 비활성화 | DEV_PLAN-001:365, 후속 | 이미 반영 | 기능 추가 | `src/yakdong_rx/publish.py` · `config.py:109` · `frontend/src/features/settings/SettingsCards.tsx` | #21 | — | bc93f09(F7). config.py:109 「예전 값이 남아 있어도 읽지 않는다」 |  |
| 21 | 서식 경로 칸의 남은 자리(칸 정의·검증 함수·응답 `template_path`·DB 옛 경로) 정리 | DEV_PLAN-001:366, 후속 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/settings.py:97·169·195·210·320·362` · `config.py:253` · `routes_settings.py:65·95·158` | 선행 #30(서식 좌표 지정을 되살릴지 결정) | 비필수 | 고아 그대로. 겉동작 같은 정돈이고 항목 스스로 #30 결정 뒤로 미룸 (구 F7-파생) | 보류(파생) |
| 22 | 지운 약종으로 저장된 옛 처방 — 빈 선택처럼 보이고 그대로 저장하면 막힘, 같은 칸 새 약종을 가리킴 | DEV_PLAN-001:370, 후속 | 일부 반영 | 기능 외 코드 수정 | `frontend/src/features/prescription/Paper.tsx:590~606`(항목의 `SideCards.tsx`는 005-N6에서 없어짐) · `src/yakdong_rx/rules.py:411·480` | — | 필수 | 005-N6 약종 선택에 「고르지 않음」이 생겨 선택을 비울 길은 생김. 지운 칸 번호는 선택 목록에 없어 비어 보이고 그대로 저장하면 rules.py:480 「약종을 알 수 없습니다」, 칸 번호 재사용 문제도 그대로 — 결함 잔존 (구 F11-파생) | 보류(파생) |
| 23 | [x] 차트번호 없이 이름만 넣으면 검색 먼저 | DEV_PLAN-001:371, 후속 | 이미 반영 | 기능 외 코드 수정 | `frontend/src/features/prescription/PatientDialog.tsx` | — | — | 72d5e69 |  |
| 24 | [x] 약종 설정 「지우기」 글자 삭제, ✕만 | DEV_PLAN-001:372, 후속 | 이미 반영 | 기능 외 코드 수정 | `frontend/src/features/settings/SettingsCards.tsx:71~80` | — | — | 72d5e69. 005-N7 뒤에도 ✕ 단추만 |  |
| 25 | [x] 상단 띠 앱 이름 앞 약탕기 아이콘 타일·뒤 세로 구분선 | DEV_PLAN-001:373, 후속 | 이미 반영 | 기능 외 코드 수정 | `frontend/src/app/Nav.tsx:18~19` | — | — | 46866b6 → 78c3fe5(흰 타일 걷음) → 5a33b98·c8510da(상태 점 자리 아이콘 + 앱 이름). 지금 구분선 없음 — 2026-11-24 원장님 결정이 갈음 |  |
| 26 | 부트 설정(`settings.json`) 읽기·쓰기를 `config.py` 공개 함수로 | DEV_PLAN-001:378, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/config.py:138` · `settings.py:244·475·483·497` | #44(같은 쓰기 경로) | 비필수 | settings.py가 아직 `config._load_boot_settings` 직접 호출. 겉동작 같은 정돈 (구 #8) |  |
| 27 | FastAPI 기본 422가 입력값(`input`)을 되돌려 줌 — 걷어낼지 | DEV_PLAN-001:379, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/app.py:169~245` | — | 비필수 | 전역 검증 오류 처리기 없음(routes_rx.py:448은 저장 문턱 문장만). 로컬 단일 클라이언트로 되돌아갈 뿐 (구 #15) |  |
| 28 | [새 계획서] 앱 안에서 인쇄 — 미리보기·종이 배치·흑백 인쇄 모드·결제 정보 인쇄 설정 적용·프린터 선택·실패 감지 | DEV_PLAN-001:382, 유보 | 일부 반영 | 기능 외 코드 수정 | `frontend/src/features/prescription/Paper.tsx` · `paper.css:494` · `PrescriptionPage.tsx:405` · `src/yakdong_rx/routes_rx.py`(미리보기 응답) | #30 · #110 | 필수 | 앱 안 인쇄는 DEV_PLAN-005(1465db0, 005-N10)가 넣음, 프린터 선택은 운영체제 인쇄 창. 남은 것: 흑백 인쇄 모드·결제 정보 인쇄 설정이 앱 안 인쇄에 안 먹음 — 화면 코드에 `mono_print`·`payment_print` 쓰임 0(발행 publish.py:279만 읽음), console-look 사양서 7절도 다루지 않음. 설정이 주 인쇄 경로에서 무시되는 동작 |  |
| 29 | [새 계획서] 물양 계산식을 카드 조립식으로 | DEV_PLAN-001:387, 유보 | 유효 | 기능 추가 | 새 계획서 · `src/yakdong_rx/settings.py:88~92·160~164` · `rules.py` · `export.py` · `frontend/src/features/settings/SettingsCards.tsx` · `Paper.tsx` | 설계(ADR) 선행 | 필수 | 두 식(계수·상수·둘째 식) 그대로 |  |
| 30 | 사용자 xlsx 서식 + 셀 좌표 화면 지정(빈 칸 3개 처리 규칙 포함) | DEV_PLAN-001:391, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/sheetmap.py` · `export.py` · `config.py:253` · `settings.py` · `SettingsCards.tsx` | #7 · #21이 이 결정을 기다림 · #28(앱 안 인쇄 지면도 고정 배치) | 필수 | F7로 서식 고정, 좌표는 코드 고정 (구 #19) | 보류(미승인) |
| 31 | 첩수 자동 산정(구간을 설정으로 받아 되살림) | DEV_PLAN-001:394, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/rules.py` · `settings.py` · `SettingsCards.tsx` | — | 필수 | 미이식. DEV_PLAN-005 전제 9는 원본 동작 이식을 뺀 것이라 이 항목의 「쓰려는 사용자가 있으면 설정으로」 조건과 별개 (구 #21) | 보류(미승인) |
| 32 | [미룬 방어] WebView2 고정 버전(오프라인) 동봉 | DEV_PLAN-001:397, 유보 | 유효 | 배포·운영 | `packaging/yakdong-rx.iss` · `.github/workflows/windows-build.yml:84~94` | #9(같은 워크플로) | 비필수 | 조건 미발생 — 001-N19·003-N9 설치 확인 통과, 오프라인 실패 보고 없음 (구 #23) |  |
| 33 | [미룬 방어] `TrustedHostMiddleware` 포트 검사 | DEV_PLAN-001:398, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/app.py:245` · `config.py:49` | — | 비필수 | 다른 포트 Host 재현 기록 없음 (구 #24) |  |
| 34 | [미룬 방어] 클라이언트 검증 라이브러리(react-hook-form·zod) | DEV_PLAN-001:399, 유보 | 유효 | 기능 추가 | `frontend/package.json` · `frontend/src/features/*` | — | 비필수 | 001-N12까지 불편 보고 0건, 서버 밖 입력 규칙 없음 (구 #25) |  |
| 35 | [미룬 방어] 처방 저장 중복 방지 멱등 키 | DEV_PLAN-001:400, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_rx.py` · `prescriptions.py` · `PrescriptionPage.tsx` | — | 비필수 | 이중 저장 관측 기록 없음 (구 #26) |  |
| 36 | [미룬 방어] 로그 끄기(마스킹보다 강한 처리) | DEV_PLAN-001:401, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/logsetup.py` · `app.py` | — | 비필수 | 로그에서 개인정보 발견 기록 없음 (구 #27) |  |
| 37 | [미룬 방어] 맥 개발 실행의 단일 실행 판정 | DEV_PLAN-001:402, 유보 | 일부 반영 | 기능 외 코드 수정 | `src/yakdong_rx/dev.py` · `desktop.py:286` | #38(같은 개발 실행 경로) | 비필수 | 003-N8이 창 실행(desktop)에 맥 잠금 파일(config.py:106)을 둠. 서버만 띄우는 dev.py에는 판정 없음. 조건 사례 기록 없음 (구 #28) |  |
| 38 | [미룬 방어] 개발 실행의 토큰 노출 차단 | DEV_PLAN-001:403, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/dev.py:25` · `config.py`(APP_DIR) | #101(사본) · #37 | 비필수 | ADR-004 8-6의 `-dev` 자료 폴더가 실사용 폴더 열림을 막음. 조건 사례 없음 (구 #29) |  |
| 39 | [미룬 방어] CI의 설치본 기동 시험(`/health`) | DEV_PLAN-001:404, 유보 | 이미 반영 | 배포·운영 | `.github/workflows/windows-build.yml:127~165` · `frontend/installed/` | — | — | 003-N9(2ee523c)가 설치·기동·여정 조작을 CI 빌드 뒤에 넣음. 계획서 미갱신 (구 #30) |  |
| 40 | [미룬 방어] WebView2 위 직접 E2E(`connectOverCDP`) | DEV_PLAN-001:405, 유보 | 이미 반영 | 기능 외 코드 수정 | `frontend/installed/support/app.ts:59~84` · `frontend/installed/journey.pw.ts` | — | — | 003-N9가 설치본 WebView2에 `connectOverCDP`로 붙음. 계획서 미갱신 (구 #31) |  |
| 41 | [미룬 방어] 같은 사용자 권한 프로그램 방어(DB 암호화·OS 자격 증명 저장소) | DEV_PLAN-001:406, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/db.py` · `config.py` | #90(DB 암호화 겹침) | 비필수 | 공용 윈도우 계정 배포 대상이 계획서에 없음 (구 #32) |  |
| 42 | 지운 처방을 연 채 되돌리기에서 되살리면 「지운 처방」 표시가 남음 | DEV_PLAN-001:409, 유보 | 폐기 | 기능 외 코드 수정 | `frontend/src/features/prescription/PrescriptionPage.tsx:253~255·710` · `DeletedPage.tsx` · `frontend/src/app/routes.tsx` | — | — | 「여는 경로가 생길 때」 조건은 005에서 생김(지운 처방 열면 710줄 안내). 그러나 처방전·되돌리기는 같은 창의 다른 경로라 되돌리기로 가면 처방전 화면이 내려가고, 돌아오면 `?id=`로 서버에서 다시 읽음 — 열어 둔 채 되살리는 상태가 구조상 없음(코드 대조, 실행 확인 안 함) (구 #34) |  |
| 43 | 저장 응답 판 불일치 갈래 화면 테스트 · 저장 뒤 약재 후보 질의 일괄 재발사 | DEV_PLAN-001:410, 유보 | 유효 | 기능 외 코드 수정 | `frontend/src/features/prescription/PrescriptionPage.test.tsx` · `PrescriptionPage.flow.test.tsx` | — | 비필수 | 판 시험은 미리보기 판 2건뿐(180·192줄). 질의 재발사는 로컬이라 체감 없음 (구 #35) |  |
| 44 | 윈도우 `settings.json` 교체(`os.replace`) 충돌 시 500 — 재시도 넣을지 | DEV_PLAN-001:411, 유보 | 유효 | 결정 대기 | `src/yakdong_rx/settings.py:497` | #26(같은 쓰기 경로) | 비필수 | 재시도 없음. 윈도우 실측·실사용에서 설정 저장 실패 보고 없음 (구 #36) |  |
| 45 | 처방 서식 찾기에 SQL `LIMIT` 없음 | DEV_PLAN-001:412, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/formulary.py:149~160`(자르기는 `rank` 87) · `userformula.py` | 선행 #5 | 비필수 | 전량 읽고 rank에서 자름. 기본 서식 0건이라 체감 없음 (구 #38) |  |
| 46 | 환자 화면 시험에 고치기 거절(422)·네트워크 오류 갈래 없음 | DEV_PLAN-001:413, 유보 | 유효 | 기능 외 코드 수정 | `frontend/src/features/patients/PatientsPage.test.tsx:405~` | — | 비필수 | 고치기 시험은 PUT 성공 1건뿐, 422 시험은 등록(POST)만 (구 #40) |  |
| 47 | `patients.update`에도 정리 대기 번호 검사 — 같은 번호 셋째 사람이 생김 | DEV_PLAN-002:113, 후속 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/patients.py:239~266`(검사 함수는 141 `has_pending_conflict`) | #61 · #64(같은 정리 대기 검사) | 필수 | update가 정리 대기 검사를 부르지 않음(등록 152~155만 부름). 결함 |  |
| 48 | [x] 가져오기 진행 표시 강화·멈춰도 확인한 파일까지 가져오기 | DEV_PLAN-002:114, 후속 | 이미 반영 | 기능 추가 | `frontend/src/features/import/ImportPage.tsx` · `src/yakdong_rx/routes_import.py` | — | — | c2d6c62(0.12.0) |  |
| 49 | [x] 가져오기 이어가기(파일별 결과 기억·1,000개 차례·목록 상한 100,000) | DEV_PLAN-002:115, 후속 | 이미 반영 | 기능 추가 | `src/yakdong_rx/importing.py` · `routes_import.py` | — | — | cf112de(0.13.0) |  |
| 50 | 가져오기 세션 판정 경합 — 템플릿 저장이 낀 미리보기·동시 check의 본 키 다툼·건너뛴 파일 본 키 잔존 | DEV_PLAN-002:119, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/importing.py:106~216·551~590` · `routes_import.py:468~504` | #54(같은 세션 상태) | 필수 | 9375a7d 뒤 가져오기 서버 코드 변경 없음(뒤 커밋은 005-N7 화면 모양뿐). 잘못된 결과가 남는 결함 |  |
| 51 | 앱을 다시 켠 뒤 이어가기(가져온 파일 표식을 DB에) | DEV_PLAN-002:120, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/db.py`·`resources/schema.sql` · `importing.py` | — | 필수 | 미구현. 조건(하루에 못 끝내는 규모)은 아직이나 저장 대상이 느는 기능 추가라 기준상 필수 |  |
| 52 | 시트 칸 수 폭탄 상한 | DEV_PLAN-002:121, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/xlsxsafe.py:30~73` | #68(같은 파일) | 필수 | 병합 범위 넓이만 상한, 칸 수 상한 없음 — 남이 만든 파일로 메모리 고갈 가능(보안 리뷰). 갈리면 필수 |  |
| 53 | 예외로 가져오기 묶음이 통째로 실패할 때 원인 파일 표시 | DEV_PLAN-002:122, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_import.py:502` · `frontend/src/features/import/ImportPage.tsx` | — | 필수 | 같은 파일이 낀 묶음은 다시 눌러도 실패 — 오작동 |  |
| 54 | 미리보기 상태를 자물쇠 안에서 갱신 — 동시 미리보기 둘이 서로 덮음 | DEV_PLAN-002:123, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/importing.py:106` · `routes_import.py:496` | #50 | 필수 | 세션 자물쇠는 있으나 항목이 지목한 갱신 경로는 기록 뒤 변경 없음. 결함 |  |
| 55 | 가져오기 도중 앱 안 이동 확인 — 다른 메뉴로 가면 남은 묶음이 조용히 취소 | DEV_PLAN-002:124, 유보 | 유효 | 기능 추가 | `frontend/src/features/import/ImportPage.tsx` | — | 필수 | 이동 막기·확인 없음. 새 확인 동작이 생기므로 기능 추가(갈리면 기능 추가) |  |
| 56 | [미룬 방어] 가져온 처방 묶음 되돌리기(`import_batch` 묘비) | DEV_PLAN-002:126, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/prescriptions.py` · `routes_import.py` | — | 비필수 | 백업 복원 사례 기록 없음 |  |
| 57 | [미룬 방어] 전체를 한 트랜잭션으로(취소 = 전부 되돌림) | DEV_PLAN-002:127, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/importing.py:573` | — | 비필수 | 조건 사례 없음 |  |
| 58 | [미룬 방어] 날짜 연도 하한 검사 | DEV_PLAN-002:128, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/rules.py:105~165` | — | 비필수 | 1900년대 초 날짜 관측 기록 없음 |  |
| 59 | [미룬 방어] 이름 없는 약재 줄의 돈수·그램을 `notes`로 알림 | DEV_PLAN-002:129, 유보 | 폐기 | 기능 외 코드 수정 | `src/yakdong_rx/importing.py` | — | — | 판정 지점(002-N6)을 지났고 「약재 줄 누락 보고 없음」(nodes/002-N6.md:13), nodes/003-N4.md:17이 「되살리지 않는다」로 닫음. 계획서만 열림 |  |
| 60 | [미룬 방어] 이름표를 항목별로 일치 판정에서 빼는 토글 | DEV_PLAN-002:130, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/import_template.py` | #65 | 비필수 | `form_mismatch` 일괄 사례 기록 없음 |  |
| 61 | [미룬 방어] 정리 대기 번호로 찾을 때 자동 확정 대신 경고·확인 | DEV_PLAN-002:131, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/patients.py` · `routes_import.py` | #47 | 비필수 | v3 정리 뒤 정리 대기 묶음 관측 기록 없음 |  |
| 62 | [미룬 방어] 가져온 처방의 원본 그램·총량을 계산값과 나란히 | DEV_PLAN-002:132, 유보 | 유효 | 기능 추가 | `frontend/src/features/prescription/Paper.tsx` · `src/yakdong_rx/routes_rx.py` | — | 비필수 | 보고 없음 |  |
| 63 | [미룬 방어] 가져온 처방 발행 때 서식 수식·캐시값 정합(`H27` 등) | DEV_PLAN-002:133, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/export.py` | — | 비필수 | 그램 칸 오인쇄 사례 기록 없음 |  |
| 64 | [미룬 방어] 정리 대기 검사를 `patients` 함수 하나로 | DEV_PLAN-002:134, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/patients.py:141` · `importing.py` | #47 | 비필수 | `chart_conflict` 개수 차이 사례 없음 |  |
| 65 | [미룬 방어] 이름표 비교를 너그럽게(공백·쌍점 무시) | DEV_PLAN-002:135, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/import_template.py` | 선행 #60 | 비필수 | 조건 사례 없음 |  |
| 66 | [미룬 방어] 폴더 걷기 시간·깊이 상한 | DEV_PLAN-002:136, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/importing.py` · `desktop.py:555`(`choose_import`) | — | 비필수 | 10초 넘는 응답 사례 없음 |  |
| 67 | [미룬 방어] 세션 누적 올리기 바이트 상한 | DEV_PLAN-002:137, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_import.py` | — | 비필수 | 메모리 부족 관측 없음 |  |
| 68 | [미룬 방어] xlsx 파트 이름 허용 목록 | DEV_PLAN-002:138, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/xlsxsafe.py` | #52 | 비필수 | 외부 접근 경로 확인 없음 |  |
| 69 | [미룬 방어] 미리보기와 가져오기 사이 파일 변경 감지 | DEV_PLAN-002:139, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/importing.py` | — | 비필수 | 보고 없음 |  |
| 70 | [미룬 방어] 정리 대기 번호 파일을 이름이 같으면 그 환자에 붙이기 | DEV_PLAN-002:140, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/importing.py` · `patients.py` | #47 · #61 | 비필수 | `chart_conflict` 10건 이상 이전 기록 없음(004-N7은 대응표로 처리) |  |
| 71 | [미룬 방어] 샘플 드롭 지원(드롭 영역 구분) | DEV_PLAN-002:141, 유보 | 유효 | 기능 추가 | `frontend/src/features/import/SampleStep.tsx` · `src/yakdong_rx/desktop.py:632` | #72 | 비필수 | 보고 없음 |  |
| 72 | [미룬 방어] 같은 이름 파일 드롭 짝짓기 확인 | DEV_PLAN-002:142, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/desktop.py:632` · `frontend/src/api/bridge.ts` | #71 | 비필수 | 사례 없음 |  |
| 73 | 원본 콘솔 내리기 — 003-N16 판정 뒤 원본 저장소에서, 호출 알림 앱 대기실 직결 뒤 | DEV_PLAN-003:163, 후속 | 유효 | 배포·운영 | 이 저장소 밖(원본 저장소·비공개 확장 저장소 계획서) | 선행 003-N16 판정·003-N13(비공개 계획서). 004-N7 남은 폴더 이름 바꾸기가 이 항목 뒤 | 필수 | DECISIONS-004 #8 「폴더 이름 바꾸기만 남음(원본 콘솔을 내린 뒤)」 — 다른 계획서 노드를 막음 |  |
| 74 | 접속기록 필요 여부 확인(안전성 확보조치 기준 제8조, 운영체제 로그인 인증 인정 여부) | DEV_PLAN-003:164, 후속 | 유효 | 조사 | `docs/dev/research/` | #99(미룬 방어 접속 기록)가 이 결과를 기다림 | 필수 | 003-N1 미확인 항목 그대로. 결과가 다른 항목을 깨움 |  |
| 75 | 의료법 개정 후속 확인 — 제23조 제4항(2026-12-10)·제23조의2(2026-12-24) 시행규칙·고시 | DEV_PLAN-003:165, 후속 | 유효 | 조사 | `docs/dev/research/legal-positioning.md` | 시행일 뒤에야 가능 · #74 | 필수 | 아직 시행 전(오늘 2026-11-24). 법적 의무 판정이라 갈리면 필수 |  |
| 76 | 맥에서 전체 화면인 채 닫을 때 창 자리 저장 빈자리 | DEV_PLAN-003:166, 후속 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/desktop.py:430~488`(설명 445) | #16(같은 창 자리 저장 코드) | 필수 | desktop.py:445가 빈자리를 스스로 적어 둠. 맥은 이제 실사용(nodes/003-N8.md:97) — 결함 |  |
| 77 | 설치본이 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`로 디버깅 포트를 열 수 있음 — 막을지 | DEV_PLAN-003:167, 후속 | 유효 | 결정 대기 | `src/yakdong_rx/desktop.py:818·909~912` | #79(같은 WebView2 인자 판단) | 필수 | 막는 코드 없음. 관리자 권한에서는 무시되지만 일반 권한 실행에서는 먹음(설치 확인이 이 길로 붙음, frontend/installed/support/app.ts:3). 보안 경계 판단 — 갈리면 필수 |  |
| 78 | `frontend/tsconfig.json` 타입 검사 범위에 `frontend/installed` 없음 | DEV_PLAN-003:168, 후속 | 유효 | 기능 외 코드 수정 | `frontend/tsconfig.json:22`(include) | — | 비필수 | include에 installed 없음. 설치본 확인 스크립트는 CI에서 돌며 실패가 드러남 — 체감 없음 |  |
| 79 | 설치본 WebView2 명령행에 `--allow-file-access-from-files`(pywebview 기본값) — 끌지 | DEV_PLAN-003:169, 후속 | 유효 | 결정 대기 | `src/yakdong_rx/desktop.py:818·909` | #77 | 필수 | 끄는 코드 없음(nodes/003-N9.md:92). 보안 경계 판단 — 갈리면 필수 |  |
| 80 | 확장 연동 판에서 README 문구 재확인 — 「만든 쪽의 서버로 보내지 않도록(이 판 기준)」, 예외 목록에 확장 | DEV_PLAN-003:170, 후속 | 유효 | 문서 | `README.md:20~22` | — | 필수 | 문장 그대로, 예외 목록에 확장 없음. 공개 문서의 사실성 — 갈리면 필수 | DEV_PLAN-011로 이관 |
| 81 | ADR-004 §4-3-1 판정 불가 기록 열쇠 문구 — 구현은 정본 차트번호(`c{번호}`) | DEV_PLAN-003:171, 후속 | 유효 | 문서 | `docs/adr/ADR-004-extension-frame-mcp-mac.md:335` · `src/yakdong_rx/routes_ext.py:511·519` | — | 필수 | 문서 「환자는 `patient_id`, 등록 전이면 정본 차트번호」, 구현은 등록 환자도 `c{chart_no}`. 명세·코드 불일치 |  |
| 82 | 베타 사용자 모집 — 아는 한의원 두세 곳 | DEV_PLAN-003:172, 후속 | 유효 | 배포·운영 | (코드 없음) | 선행 003-N10 오류 보고 단추(완료, 3f6ce26) · #10(공개 전환) | 비필수 | 진행 기록 없음. 코드·다른 항목을 막지 않음 | DEV_PLAN-011로 이관 |
| 83 | [x] 확장 대화상자 폭 520→640 | DEV_PLAN-003:173, 후속 | 이미 반영 | 기능 외 코드 수정 | `frontend/src/features/ext/ExtDialog.tsx` | — | — | 1620e41(0.16.2) |  |
| 84 | [x] 처방전 화면 버튼 크기 맞추기(대기실 단추·대화상자 단추) | DEV_PLAN-003:174, 후속 | 이미 반영 | 기능 외 코드 수정 | `frontend/src/components/ui/` · `frontend/src/features/prescription/` | — | — | e39761b(c4e76bc 머지). 뒤에 005-N5~N7이 부품 모양을 다시 정함 |  |
| 85 | 설정 화면 단추의 개별 높이 덮어쓰기 정리(round+h-11.5·primary+h-13) | DEV_PLAN-003:175, 후속 | 이미 반영 | 기능 외 코드 수정 | `frontend/src/features/settings/SettingsCards.tsx:236` · `SettingsPage.tsx` | — | — | 005-N7(143e840) 뒤 h-11.5·h-13 없음. 남은 개별 클래스는 자리(`mt-7`)와 오류 보고 카드 바탕색(`bg-surface!`)뿐. 계획서 미갱신 |  |
| 86 | 윈도우 빌드 작업 전체 제한 시간 | DEV_PLAN-003:179, 유보 | 유효 | 배포·운영 | `.github/workflows/windows-build.yml:16`(build 작업) | — | 비필수 | 작업 단위 `timeout-minutes` 없음(설치본 조작 단계만 15분, 154줄). 6시간 멎음 사례 없음 |  |
| 87 | 확장 중개의 상한·범위 정밀화(지목 번호 대조·기록 개수·응답 길이·needs별 넘김·422→404·바쁨 세션 닫기·잠금 대기 문구) | DEV_PLAN-003:180, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_ext.py` · `exthost.py` | — | 비필수 | 조건(제작자 외 확장·오작동 1건) 미발생 |  |
| 88 | 공개 패턴 검사 범위 넓히기(100.64/10·169.254/16·IPv6 사설·하이픈 없는 주민번호) | DEV_PLAN-003:181, 유보 | 유효 | 배포·운영 | `tools/public_scan.py:29` | — | 비필수 | 해당 모양 없음. 공개 커밋 발견 사례 없음 |  |
| 89 | 설치본 확인의 앱 고르기 창 닫기를 발행 직후 한 번만 | DEV_PLAN-003:182, 유보 | 폐기 | 기능 외 코드 수정 | `frontend/installed/journey.pw.ts` | — | — | 005-N10(1465db0)이 발행 뒤 파일 열기를 없애 앱 고르기 창이 뜨지 않음. installed에 그 창 처리 코드 없음 |  |
| 90 | DB 암호화와 복구 열쇠 | DEV_PLAN-003:184, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/db.py` · `backup.py` | #41(겹침) | 비필수 | 003-N1이 암호화를 필수로 판정한 기록 없음, 문의 기록 없음 |  |
| 91 | 직원별 로컬 계정과 고친 사람 기록 | DEV_PLAN-003:185, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/db.py` · `resources/schema.sql` | 선행 003-N14(건너뜀) | 비필수 | 조건 미발생 |  |
| 92 | 진료기록 요약 확장 | DEV_PLAN-003:186, 유보 | 유효 | 기능 추가 | 비공개 확장 저장소 | — | 비필수 | 원장님 재요청 기록 없음 |  |
| 93 | [미룬 방어] 확장 격리(별도 프로세스·권한 분리) | DEV_PLAN-003:187, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/exthost.py` | — | 비필수 | 확장 결함 사고·외부 확장 결정 없음 |  |
| 94 | [미룬 방어] 묶음 안 확장의 무결성 확인(해시·서명) | DEV_PLAN-003:188, 유보 | 유효 | 배포·운영 | 비공개 확장 저장소(묶기) · `src/yakdong_rx/extension.py` | — | 비필수 | 제작자 기계 밖 반출 결정 없음 |  |
| 95 | [미룬 방어] 확장 상주 작업의 자동 재시작 | DEV_PLAN-003:189, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/exthost.py` | — | 비필수 | 「멈춤」 주 1회 관측 기록 없음 |  |
| 96 | [미룬 방어] 공개 CI의 맥 시험 작업 | DEV_PLAN-003:190, 유보 | 유효 | 배포·운영 | `.github/workflows/`(새 작업) | — | 비필수 | 맥 분기 회귀 첫 발견 사례 없음 |  |
| 97 | [미룬 방어] 내 서식 덮어쓰기 이전 판 보관(서식 이력 표) | DEV_PLAN-003:191, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/userformula.py` · `resources/schema.sql` | — | 비필수 | 되찾기 사례 없음 |  |
| 98 | [미룬 방어] 푸시 경로 한정(브랜치 보호·웹 편집 금지) | DEV_PLAN-003:192, 유보 | 유효 | 배포·운영 | GitHub 저장소 설정 | — | 비필수 | 훅 밖 커밋에서 고유 이름 발견 사례 없음 |  |
| 99 | [미룬 방어] 대기실 지목·확장 실행의 접속 기록 | DEV_PLAN-003:193, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/routes_ext.py` · `exthost.py` | 선행 #74 | 비필수 | #74 판정 전 |  |
| 100 | [미룬 방어] 확장 응답의 개인정보 검사 | DEV_PLAN-003:194, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/exthost.py` · `report.py` | — | 비필수 | 확장 로그·오류 보고 파일에서 발견 사례 없음 |  |
| 101 | [미룬 방어] 개발 토큰 노출 차단 | DEV_PLAN-003:195, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/dev.py` · `config.py` | #38(사본) | 비필수 | 개발 실행이 실사용 폴더를 연 사례 없음 |  |
| 102 | [미룬 방어] 연속 충돌을 앱이 세어 스스로 멈추기 | DEV_PLAN-003:196, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/desktop.py` | — | 비필수 | 충돌·재기동 고리 관측 없음 |  |
| 103 | [미룬 방어] 판정 불가 기록을 디스크에 | DEV_PLAN-003:197, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/exthost.py:252~267` | — | 비필수 | 이중 기록 사례 없음 |  |
| 104 | 확장 서식 얹기에서 메모가 바뀌었을 때의 안내가 패널이 닫히며 안 보임 | DEV_PLAN-004:123, 후속 | 이미 반영 | 기능 외 코드 수정 | `frontend/src/features/formula/FormulaPanel.tsx:95~127` · `PrescriptionPage.tsx:688~692` | — | — | 005-N6에서 서식 찾기가 가운데 열에 늘 떠 있는 자리 부품이 됨 — 얹으면 목록만 접고(setListed) 안내는 패널 알림(118줄)으로 남음, 시험(FormulaPanel.test.tsx:497)이 확인. 계획서 미갱신 |  |
| 105 | [미룬 방어] 서식 출처·발행 위치를 앱 전체에 둘 이상 | DEV_PLAN-004:127, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/extension.py` · `routes_ext.py` | — | 비필수 | 확장 둘 결정 없음 |  |
| 106 | [미룬 방어] 하위 폴더 두 단계 이상 | DEV_PLAN-004:128, 유보 | 유효 | 기능 추가 | `src/yakdong_rx/publish.py` · `export.py`(`_place`) | — | 비필수 | 두 단계 요구 확인 없음 |  |
| 107 | [미룬 방어] 발행 위치 이름이 원본 콘솔 규칙과 같은지 본체가 되읽어 확인 | DEV_PLAN-004:129, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/publish.py` | — | 비필수 | 다른 환자로 읽은 사례 없음 |  |
| 108 | [미룬 방어] 하위 폴더 링크 검사를 놓기 순간까지 | DEV_PLAN-004:130, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/publish.py` · `export.py` | — | 비필수 | 링크 폴더 관행·경합 사례 없음 |  |
| 109 | [미룬 방어] 확장 서식 찾기 결과의 본체 쪽 캐시 | DEV_PLAN-004:131, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_formula.py` · `exthost.py` | — | 비필수 | 1초 초과 하루 1회 관측 없음 |  |
| 110 | `docs/design/DESIGN-SPEC.md` 2절·2-7·2-9가 옛 화면 기준 — console-look 사양서에 맞춰 고쳐 쓰기 | DEV_PLAN-005:125, 후속 | 유효 | 문서 | `docs/design/DESIGN-SPEC.md:106~196` · 기준 `docs/dev/design/console-look/spec.md` | #11(같은 문서 3-3) | 필수 | 005 커밋이 이 문서의 다른 자리만 고침. 명세·코드 불일치 |  |
| 111 | 공용 부품에 링크 모양 단추 없음 — 「처방전으로」·「삭제한 처방」이 클래스를 직접 적음 | DEV_PLAN-005:126, 후속 | 유효 | 결정 대기 | `frontend/src/features/prescription/DeletedPage.tsx:62~67` · `HistoryPanel.tsx:50` · `frontend/src/components/ui/Button.tsx` | — | 비필수 | 정돈 판단. 겉동작 같음 |  |
| 112 | 밝은 면 위 어두운 글씨 색 이름 없음 — 가져오기 샘플 표가 on-primary를 빌림 | DEV_PLAN-005:127, 후속 | 유효 | 기능 외 코드 수정 | `frontend/src/features/import/SampleGrid.tsx:80` · `frontend/src/styles/tokens.css` | — | 비필수 | 이름 정돈. 겉동작 같음 |  |
| 113 | 쓰임 0건이 된 공용 부품(PreviewNumber·OptionGroup·CycleButton·TagToggle·TagGroup·ManualBadge) — 지울지 | DEV_PLAN-005:128, 후속 | 유효 | 결정 대기 | `frontend/src/components/ui/index.ts` · `PreviewNumber.tsx` · `Choice.tsx` · `Button.tsx` · `Card.tsx` | #14(공용 입력칸 달력 켜기도 쓰임 0) | 비필수 | 여섯 다 `components/ui` 밖 쓰임 0 확인. 정돈 |  |
| 114 | ADR-004 결정 16-3(1650px 미만 한 열 합치기)이 전제 17로 낡음 — 「언제나 3열」로 | DEV_PLAN-005:129, 후속 | 유효 | 문서 | `docs/adr/ADR-004-extension-frame-mcp-mac.md:1082` | — | 필수 | 문서 그대로, 코드는 언제나 3열(8e1b40d). 명세·코드 불일치 |  |
| 115 | 지면 굵은 글자 일부가 크로미엄에서 옅게 찍힘 — 동봉 글꼴 글자 빠짐·대체 확인 | DEV_PLAN-005:130, 후속 | 유효 | 수동 검증 | `frontend/src/features/prescription/paper.css` · `frontend/public/fonts/PretendardVariable.woff2` | — | 필수 | 판정 기록 없음(005-N13 확인 기록에 이 항목 없음). 인쇄물에 나오면 결함 — 갈리면 필수 |  |
| 116 | 환자 카드 찾기 칸 값이 못 찾았을 때 뜨는 환자 찾기 대화상자로 옮겨지지 않음 | DEV_PLAN-005:134, 유보 | 유효 | 기능 외 코드 수정 | `frontend/src/features/prescription/PatientCard.tsx` · `PatientDialog.tsx:31~66` · `PrescriptionPage.tsx:145·813` | — | 필수 | `PatientPreset`에 친 값을 싣는 칸 없음. 다시 쳐야 하는 오작동 — 갈리면 필수 |  |
| 117 | [미룬 방어] 미발행 판정을 발행한 처방 판 번호로(스키마 판 올림) | DEV_PLAN-005:135, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/publish.py` · `prescriptions.py` · `resources/schema.sql` | — | 비필수 | 옛 종이 사례 없음 |  |
| 118 | [미룬 방어] 「오늘」을 누를 때 서버에 다시 묻기 | DEV_PLAN-005:136, 유보 | 유효 | 기능 외 코드 수정 | `frontend/src/features/ext/ExtDialog.tsx:806` | — | 비필수 | 자정 넘김 사례 없음 |  |
| 119 | [미룬 방어] 고를 수 없는 줄의 지목을 본체가 거절 | DEV_PLAN-005:137, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_ext.py` | — | 비필수 | 사례 없음 |  |
| 120 | [미룬 방어] 낯선 약재 확인 실패 시 얹기는 하고 「확인하지 못했습니다」만 | DEV_PLAN-005:138, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_ext.py` · `herbs.py` | — | 비필수 | 통째 실패 사례 없음 |  |
| 121 | [미룬 방어] 복사 초안의 처방일을 저장 때 다시 오늘로 대조 | DEV_PLAN-005:139, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_rx.py` · `prescriptions.py` | — | 비필수 | 전날 날짜 저장 사례 없음 |  |
| 122 | [미룬 방어] 복사 초안에서 지난 결제 금액·결제일·결제수단 비우기 | DEV_PLAN-005:140, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_rx.py`(복사 초안) | — | 비필수 | 005-N13 실사용 확인에 사례 기록 없음 |  |
| 123 | [미룬 방어] 가져온 처방을 복사한 초안에 총물량 파일 값 띠 | DEV_PLAN-005:141, 유보 | 유효 | 기능 외 코드 수정 | `src/yakdong_rx/routes_rx.py` · `Paper.tsx` | — | 비필수 | 옛 총물량 인쇄 사례 없음 |  |
| 124 | [미룬 방어] 환자 미지정·「등록 전」 카드의 확장 단추 자리 | DEV_PLAN-005:142, 유보 | 이미 반영 | 기능 외 코드 수정 | `frontend/src/features/prescription/PatientCard.tsx` · `frontend/src/features/ext/ExtActions.tsx:20` | — | — | 되살릴 조건(누를 수 없는 단추 확인)이 일어나 1e62982(0.18.5)가 미지정 카드에서 환자 필요 단추를 그리지 않게 함, ADR-004 16-2에 기록. 「등록 전」 카드는 지목 번호가 있어 단추가 눌림(ExtActions 20줄). 계획서 체크 미갱신 |  |

## 정리 게이트 결과 (2026-11-24)

항목 표의 `대장 상태` 칸은 아래로 갈음한다. 원장님 결정은 모두 2026-11-24.

| 대장 상태 | 항목 |
|---|---|
| 닫힘(무효 — 원장님 승인) | #1 · #13 · #14 · #15 · #17 · #18 · #19 · #20 · #23 · #24 · #25 · #39 · #40 · #42 · #48 · #49 · #59 · #83 · #84 · #85 · #89 · #104 · #124 |
| 유보(비필수 강등 — 원장님 승인, 후속→유보 이동) | #21 · #78 · #112 |
| 유보(출처가 이미 유보) | #26 · #27 · #33 · #34 · #35 · #36 · #37 · #38 · #41 · #43 · #45 · #46 · #56 · #57 · #58 · #60 · #61 · #62 · #63 · #64 · #65 · #66 · #67 · #68 · #69 · #70 · #71 · #72 · #87 · #90 · #91 · #92 · #93 · #95 · #97 · #99 · #100 · #101 · #102 · #103 · #105 · #106 · #107 · #108 · #109 · #117 · #118 · #119 · #120 · #121 · #122 · #123 |
| 보류(코드 아님) | 결정 대기 #6 · #10 · #44 · #77 · #79 · #111 · #113 / 조사 #7 · #74 · #75 / 문서 #8 · #11 · #80 · #81 · #110 · #114 / 배포·운영 #2 · #9 · #32 · #73 · #82 · #86 · #88 · #94 · #96 · #98 / 수동 검증 #16(보류(파생) 이월) · #115 |
| 보류(미승인) | 이월 #3 · #4 · #5 · #12 · #30 · #31 / 이번 판 #29 · #51 |
| 대기(편성 대상) | 기능 외 #22 · #28 · #47 · #50 · #52 · #53 · #54 · #76 · #116 / 기능 추가(승인) #55 |
| 보류(파생) — F14가 돌려보냄, 다음 소진에서 회수 | #125 지운 약종 칸 번호 재사용(저장 형식 결정) · #126 앱 안 인쇄 실패 감지 · #127 인쇄 설정 적용 수동 확인 — 모두 DEV_PLAN-001 「## 후속 작업」 |
| 보류(파생) — F15가 돌려보냄, 다음 소진에서 회수 | #128 병합 범위 정규식 접두사 우회(`xlsxsafe._MERGE_REF`) — DEV_PLAN-002 「## 후속 작업」 |
| 보류(파생) — F16이 돌려보냄, 다음 소진에서 회수 | #129 맥 전체 화면 창 자리 수동 확인 — DEV_PLAN-003 「## 후속 작업」 |
| 보류(파생) — F17이 돌려보냄, 다음 소진에서 회수 | #130 이동 확인 창이 떠 있는 동안 일이 끝날 때의 막아 둔 이동 — DEV_PLAN-002 「## 후속 작업」 |

- **DEV_PLAN-011로 이관(2026-11-29, 011-N6).** #2 · #9 · #10 · #80 · #82는 DEV_PLAN-011(공개 전환과 오픈 베타)이 맡는다 — 각 항목의 `대장 상태` 칸에 적었고, 위 표의 「보류(코드 아님)」 표기보다 이 줄이 앞선다.
- **출처 계획서 반영 완료(2026-11-24).** 닫힘 23건 중 열려 있던 9건(#1 · #39 · #40 · #42 · #59 · #85 · #89 · #104 · #124)을 출처 계획서에서 `[x]`와 사유 한 줄로 닫았다(나머지 14건은 이미 `[x]`). #21(DEV_PLAN-001) · #78(DEV_PLAN-003) · #112(DEV_PLAN-005)를 원문 그대로 각 계획서 「## 유보 작업」으로 옮겼다. 묶음 실행은 원장님 지시로 다음 소진부터.
- #51 보류 사유: 지금도 앱을 다시 켜고 같은 폴더를 고르면 이미 들어간 처방은 「이미 있는 처방」으로 건너뛴다(중복 없음, 다시 읽는 시간만 듦). 항목의 조건(하루에 못 끝내는 수만 장)이 아직 없다.
- #28은 005-N10이 앱 안 인쇄를 넣었으므로 남은 부분(흑백 인쇄 모드·결제 정보 인쇄 설정을 앱 안 인쇄에 적용)만 편성한다. 프린터 선택·실패 감지가 남았는지는 그 묶음에서 확인해 범위 밖이면 파생으로 돌린다.

## 묶음 표

| 묶음ID | 구분 | 항목 | 착지 파일 | 출처 계획서 | 상태 | 위임처 | 워크트리 |
|---|---|---|---|---|---|---|---|
| F14 | 기능외 | #22 · #28(남은 부분) · #116 | `frontend/src/features/prescription/Paper.tsx` · `paper.css` · `PrescriptionPage.tsx` · `PatientCard.tsx` · `PatientDialog.tsx` · `src/yakdong_rx/routes_rx.py` · `rules.py` | DEV_PLAN-001 · DEV_PLAN-005 | 완료 | — | — |
| F15 | 기능외 | #50 · #52 · #53 · #54 | `src/yakdong_rx/importing.py` · `routes_import.py` · `xlsxsafe.py` · `frontend/src/features/import/ImportPage.tsx` | DEV_PLAN-002 | 완료 | — | — |
| F16 | 기능외 | #47 · #76 | `src/yakdong_rx/patients.py` · `desktop.py` | DEV_PLAN-002 · DEV_PLAN-003 | 완료 | — | — |
| F17 | 기능 | #55 | `frontend/src/features/import/SourcesStep.tsx` | DEV_PLAN-002 | 완료 | — | — |
