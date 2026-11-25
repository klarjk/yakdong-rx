---
plan: DEV_PLAN-006-compare-tab-info-slot-auto-update.md
collected: 2026-11-25 12:07
---

| # | 노드 | 물은 것 | 답 | 적용 |
|---|------|--------|----|------|
| 1 | — | CLAUDE.md 설계 규칙에 바깥 접속 규칙 한 줄 | 지금 넣음(넣었음) | 계획서 전체 |
| 2 | 006-N11 | 빌드가 시험용 공개 저장소 `klarjk/yakdong-rx-update-test`에 새 판 설치 파일·판 정보를 **초안** 릴리스로 올림(공개·서명은 006-N13 원장님) | 승인 — 초안까지. 공개 전환은 하지 않는다 | 그 노드 |
| 3 | 006-N10 | 시험용 공개 저장소 이름 | `yakdong-rx-update-test` (github.com/klarjk/yakdong-rx-update-test) | 계획서 전체 |
| 4 | 006-N10 | 열쇠 생성·보관·시험 저장소 생성·토큰 등록 | 완료(2026-11-25 원장님과 함께) — 결과는 nodes/006-N10.md, 토큰 시크릿 이름 `UPDATE_TEST_TOKEN` | 그 노드 |
| 5 | 006-N13 | 시험 판 정보 서명·공개 | 완료(2026-11-25 원장님 — nodes/006-N13.md) | 그 노드 |
| 6 | 006-N12 | 원내 실사용 확인 | 미답 — 실환경 확인 | 그 노드 |
| 7 | 006-N16 | 로컬 main의 미푸시 8커밋(문서 7개 + 006-N15 구현 커밋)을 `git push origin main`(fast-forward)으로 비공개 원격 klarjk/yakdong-rx에 올리고 006-N16 러너 재실측(windows-build·update-journey 손 실행)을 시작해도 되는가 | 승인(2026-11-25 17:43 원장님 "푸시하고 진행해줘") | 그 노드 |
| 8 | 006-N18 | 006-N18 구현 커밋을 origin/main에 push(fast-forward)하고 006-N19 러너 재실측을 돌려도 되는가 | 승인(2026-11-26 05:40 원장님) | 그 노드 |
| 9 | 006-N19 | 로컬 main의 미푸시 커밋(문서 3개 + 006-N20 시험 틀 수정, 제품 코드 변경 없음)을 비공개 원격 main에 push(fast-forward)해 자동 windows-build(stable) 한 번을 띄우고 006-N19 러너 재실측을 이어가도 되는가 | 승인(2026-11-26 06:40 원장님 "푸시하고 진행해 줘") | 그 노드 |
| 10 | 006-N21 | 여정 11번·09d 손질 커밋을 비공개 원격 main에 push(fast-forward)하고 windows-build(test, 0.2.0, publish=false)·update-journey 러너 재측정을 무인으로 돌려도 되는가 | 승인(2026-11-26 07:58 원장님 "미리 승인") | 그 노드 |
