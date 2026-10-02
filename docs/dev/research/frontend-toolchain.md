# 화면 도구 구성 조사 (001-N14)

조사일 2026-10-02. 입력: `docs/dev/plan/DEV_PLAN-001-core-and-settings.md`의 「001-N14」 항목.
출력의 쓰임: 001-N16(ADR-002)이 화면 쪽 결정을 내릴 때의 근거. **이 문서는 결정이 아니라
사실과 권고안이다.**

버전은 npm 레지스트리(`registry.npmjs.org/<패키지>/latest`)의 2026-10-02 조회값이고, 공개일도
같은 응답의 `time` 필드다. "미확인"은 1차 출처로 확인하지 못했다는 뜻이다.

## 1. 한눈에 보는 결론

| 영역 | 확인한 현행 | 권고 (근거는 해당 절) |
|---|---|---|
| 실행 환경 | Node 24 LTS(24.21.0) · Node 26은 2026-10-28 LTS 진입 예정 | Node 24(24.15 이상) + npm 11.6.2 이상 (§2) |
| 뼈대 | React 19.3.0 · Vite 8.3.2 · @vitejs/plugin-react 6.1.1 | 그대로 채택 (§2) |
| 타입스크립트 | 7.0.2(최신) / 6.0.3(6계열 마지막) | **6.0.3 고정** — 7.0은 도구용 API가 없다 (§3) |
| 스타일 | Tailwind 4.3.3 | 채택, 기본 팔레트를 비우고 사양서 토큰만 둔다 (§4) |
| 부품 기반 | Base UI 1.8.0 / React Aria Components 1.21.1 / Radix 1.6.7 | Base UI + 얇은 자체 래퍼, 차선 React Aria (§4) |
| 서버 자료 | TanStack Query 5.104.0 | 채택 (§5) |
| 타입 생성 | openapi-typescript 7.13.0 + openapi-fetch 0.17.0 | 채택, 단 TS 6 고정이 전제 (§6) |
| 글꼴 | Pretendard Variable (OFL-1.1) | 원본 woff2 무변형 동봉 (§7) |
| 시험 | Vitest 5.0.3 · Testing Library 16.3.3 · Playwright 1.63.0 | 채택 (§8) |
| 서빙 | FastAPI + Starlette 정적 서빙, Vite 개발 프록시 | `/api` 접두 + 빌드 산출물 서빙 (§9) |

## 2. React · Vite · Node

- **React 19.3.0**(2026-09-09). React Compiler는 v1.0이 안정판(2025-10-07). 쓸지는 미결이며
  필수가 아니다. 출처: https://react.dev/versions
- **Vite 8.3.2**(2026-10-01). Vite 8은 2026-03-12 공개, 번들러가 Rolldown(러스트)으로 바뀌었다.
  Node 요구는 `^20.19.0 || >=22.12.0`. `@vitejs/plugin-react` v6은 Babel을 빼고 Oxc로 React
  Refresh를 처리한다. Vite 7보다 설치 크기가 약 15MB 크다. TypeScript `paths`를 내장 지원한다.
  출처: https://vite.dev/blog/announcing-vite8 · https://vite.dev/blog
- **Node 선택.** 요구 하한을 모으면 Vitest 5 `^22.12 || ^24 || >=26`, React Router 8
  `>=22.22.0`, jsdom 30 `^22.22.2 || ^24.15.0 || >=26`, hey-api `>=22.18`, Playwright
  "latest 22.x, 24.x or 26.x". **Node 24.15 이상이면 전부 만족한다.** Node 24는 LTS(2025-10-28
  진입, 보수 종료 2028-04-30), Node 26은 2026-10-28 LTS 진입 예정이다.
  출처: https://endoflife.date/api/nodejs.json · https://nodejs.org/dist/index.json · 각 패키지
  `engines` 필드
- **맥에서 만든 락 파일이 윈도우 러너에서 깨지는 문제(실제 있었던 사고).** Vite 8·Tailwind는
  플랫폼별 네이티브 바이너리를 선택 의존성으로 받는다. npm이 한 플랫폼 것만 락 파일에 적는
  버그(npm/cli#4828, 2026-09-26 닫힘)가 있었고, 이슈 댓글(커뮤니티, 메인테이너 확인 아님)은
  "npm 11.6.2(Node 24.11.1 동봉) 이상에서 고쳐졌고, `node_modules`를 지우고 `npm install`로 락
  파일을 다시 만들어야 한다"고 말한다. **고쳐졌는지는 윈도우 러너에서 `npm ci`가 통과하는지로
  직접 판별해야 한다 — 001-N18의 빌드 작업에 이 검증을 넣는 것을 권한다.** pnpm(12.8.1)은 락
  파일에 전 플랫폼을 적는다고 알려져 있으나 이번 조사에서 1차 출처로 확인하지 못했다(미확인).
  출처: https://github.com/npm/cli/issues/4828

## 3. TypeScript — 7.0이 나왔지만 도구는 6.0에 붙어 있어야 한다

- **TypeScript 7.0.2**(2026-07-08)는 Go로 다시 쓴 네이티브 판이고 `typescript` 패키지의 `tsc`로
  나온다. 6.0과 나란히 쓰려면 `@typescript/typescript6`(6.0.2, 실행 파일 `tsc6`)를 쓴다.
  **원문: "TypeScript 7.0 does not yet expose a stable programmatic API"** — 이 API는 7.1에서
  약속됐다. typescript-eslint 같은 도구는 그때까지 6.0에 의존해야 한다.
  출처: https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/
- 7.0은 `strict` 기본 켜짐, `types` 기본 빈 배열, `rootDir` 기본 `./`, `baseUrl` 제거 등
  기본값이 바뀌었다(같은 글). 새 프로젝트의 `tsconfig`는 이를 전제로 쓴다.
- **실제 부딪힘.** `openapi-typescript`는 `typescript` 패키지의 프로그램 API를 쓰므로 7.0에서
  깨진다. 이슈 openapi-ts/openapi-typescript#2841(열림, 2026-09-11)이 "openapi-typescript
  doesn't work with Typescript 7"이고, 우회로는 `"typescript": "npm:@typescript/typescript6@6.0.2"`
  별칭이다. 별칭 우회가 bun에서 안 먹었다는 보고도 같은 이슈에 있다(npm에서의 재현은 미확인).
- **권고.** `typescript`를 **6.0.3(6계열 마지막, 2026-04-16)으로 고정**한다. 7.0의 속도 이득은
  네 화면짜리 앱에서 의미가 작다. 7.1(API 제공)이 나오고 openapi-typescript가 따라온 뒤 올린다.
  린트 도구는 같은 이유로 `typescript-eslint` 대신 Biome 2.5.15(MIT OR Apache-2.0)가 선택지다 —
  Biome가 이 앱의 규칙 요구를 충분히 덮는지는 미확인(ADR 미결).

## 4. 스타일 방식과 부품 기반 — "사양서대로 다시 칠하기 쉬운가"

### 4-1. 스타일: Tailwind 4.3.3 + `@theme` 토큰

- Tailwind v4는 `@theme { --color-mint-500: ... }` 형태의 CSS 변수를 토큰으로 쓰고, 선언하면
  유틸리티 클래스가 함께 생긴다. **`--color-*: initial;`로 기본 팔레트 전체를 지울 수 있다** —
  지우면 `bg-red-500` 같은 기본 유틸리티가 사라지고 선언한 값만 남는다.
  출처: https://tailwindcss.com/docs/theme
- 따라서 `DESIGN-SPEC.md`의 색·글꼴·글자 크기·간격·모서리·그림자 토큰이 곧 `@theme` 블록 한 파일이
  된다(사양서 → 코드가 1:1). 사양서에 없는 값은 클래스 자체가 없다. 단 **존재하지 않는 클래스를
  쓰면 오류 없이 무시된다**는 것은 일반 동작이며 이번에 1차 출처로 확인하지 못했다(미확인).
  막으려면 린트·리뷰 규칙이 필요하다(ADR 미결).
- 브라우저 요구: Chrome 111 / Safari 16.4 / Firefox 128 이상.
  출처: https://tailwindcss.com/docs/compatibility . WebView2는 "Evergreen distribution —
  up-to-date version of Chromium"이므로 충분하다(https://learn.microsoft.com/en-us/microsoft-edge/webview2/ ).
  윈도우 10·11 지원이 명시돼 있다. 런타임이 미설치된 PC의 처리는 001-N13 소관이다.
- 같은 문서: Tailwind는 CSS Modules와 "기술적으로 호환되나 권장하지 않음"(빌드 느려짐). 즉
  "CSS Modules + 변수"는 가능하나 Tailwind의 유틸리티 이점은 포기하는 선택이다.
- 플러그인 `@tailwindcss/vite` 4.3.3은 Vite 8을 지원한다(peer `^5.2 || ^6 || ^7 || ^8`).
- 병렬 작업 관점: 화면 폴더마다 자기 컴포넌트 안에서 클래스만 쓰면 공유 스타일시트를 고칠
  일이 없다.

### 4-2. 부품 기반 비교

| 후보 | 확인한 버전·라이선스 | 겉모습 | 이 앱에 필요한 부품 | 비고 |
|---|---|---|---|---|
| **Base UI** | `@base-ui/react` 1.8.0 (2026-09-04), MIT | 스타일 없음. "unstyled, don't bundle CSS". 상태는 `data-*` 속성, 동적 값은 CSS 변수 | Combobox · Autocomplete · Number Field · Field · Form · Dialog · Tabs · Toast · Select 등 40여 개 | 패키지 하나. 약 1.0 정식(2025-12-11), 이후 월 단위 릴리스 |
| **React Aria Components** | 1.21.1 (2026-09-04), Apache-2.0 | 스타일 없음. `data-*` 상태 + 렌더 프롭, Tailwind 전용 플러그인(`tailwindcss-react-aria-components` 2.2.0) | ComboBox(`allowsCustomValue`로 자유 입력) · NumberField · Table 등 | **한국어 문구(`ko-KR.json`)가 저장소에 있다.** 의존 패키지가 많다(react-stately 등) |
| **Radix** | `radix-ui` 1.6.7 (2026-07-24), MIT | 스타일 없음. 상태는 `data-state` | **Combobox·Number Field가 없다**(통합 패키지 의존 목록으로 확인) | 저장소는 유지 중(마지막 커밋 2026-07-31) |
| **shadcn/ui** | CLI 4.21.1 (2026-10-01), MIT | **미리 칠해진 부품의 소스를 내 저장소에 복사**하는 방식. 부품 아래 기반은 Base UI(2026-07-02부터 기본) 또는 Radix 선택 | 위 기반이 가진 것 | 라이브러리가 아니라 출발 코드. 복사된 코드는 내 소유 |

출처: https://base-ui.com/react/handbook/styling · https://base-ui.com/react/components/combobox ·
https://react-aria.adobe.com/styling · https://react-aria.adobe.com/ComboBox ·
https://www.radix-ui.com/primitives/docs/guides/styling · npm `radix-ui@1.6.7` 의존 목록 ·
https://github.com/shadcn-ui/ui/blob/main/apps/v4/content/docs/changelog/2026-07-base-ui-default.mdx

**평가("다시 칠하기 쉬운가").**
- 세 기반(Base UI·React Aria·Radix)은 모두 겉모습이 없고 상태를 `data-*` 속성으로 내보내므로
  "기본값을 뜯어내는" 비용이 없다. 변별점은 부품 범위와 입력 처리다.
- 이 앱은 약재명 자동완성(자유 입력 + 후보)·돈수/그램 숫자 입력·대화상자·탭이 핵심이라
  **Radix는 빠진 부품이 두 개**다(직접 만들거나 다른 라이브러리를 섞어야 한다).
- Base UI의 Combobox는 "자유 입력을 받지 않는다"고 문서에 못박혀 있고, 자유 입력은 **Autocomplete**
  부품이 맡는다. React Aria는 ComboBox에 `allowsCustomValue`가 있다. 약재 자동완성에 어느 쪽 부품이
  맞는지는 사양서가 정해진 뒤 확인할 일이다(ADR 미결).
- **한글 입력기(IME) 조합 중 동작은 두 라이브러리 모두 문서에 없고 이슈로만 보인다.**
  Base UI: #5574 `[combobox] Item selected with the mouse during IME composition leaves stale text
  in the input`(열림, 2026-08-27), #5424 숫자 칸이 표시와 제출이 다른 값을 낸다(열림, 2026-08-06).
  React Aria: #10249 `SearchField drops characters when typing with a CJK IME`(닫힘 2026-06-24),
  #10126 Autocomplete CJK(닫힘 2026-06-09), #8506 `useTextField` 조합 중 change 차단(닫힘).
  → **한글 입력기로 자동완성·숫자 칸을 쳐 보는 짧은 시험을 001-N18 초반에 두는 것을 권한다.**
  이슈 목록은 `gh search issues`로 본 것이며 각 이슈의 재현 범위는 읽지 않았다.
- shadcn은 "보기 좋은 기본값"이 곧 장점이자 위험이다. 복사한 코드를 사양서 토큰으로 전부 다시
  칠해야 하며 이 비용은 직접 래퍼를 쓰는 것과 큰 차이가 없다. **출발 코드로 참고하되 의존 도구로
  들이지 않는 쪽**이 사양서 충실도 면에서 안전하다(판단은 호출자).

## 5. 서버 자료 상태 관리

- **TanStack Query 5.104.0**(2026-09-26, MIT, React 18·19). 화면이 서버 자료를 읽고 쓰고 다시
  불러오는 일을 다룬다. 후보였던 SWR 2.5.1도 있으나 변이(저장) 후 캐시 갱신 규약이 약해 이 앱에는
  Query가 맞다고 본다(비교 근거는 1차 출처 확인 못 함 — 의견).
- **설계 규칙과의 접점.** 화면 숫자는 미리보기이고 저장값은 서버가 계산한다. Query는 서버 응답을
  캐시에 두므로, 저장 응답의 서버 계산값으로 화면을 다시 채우는 방식과 맞는다. 낙관적 갱신
  (optimistic update)은 서버 계산값이 아닌 클라이언트 값을 보이게 하므로 처방 저장에는 쓰지
  않는 것이 규칙과 충돌이 없다(ADR-002 3번 결정거리).
- 라우터: React Router 8.4.0(2026-09-15, 선언형·데이터·프레임워크 세 모드, v7에서 미래 플래그를
  따라왔다면 올림이 비파괴적이라고 문서에 있음). TanStack Router 1.170.41은 파일 기반 라우팅이
  권장 방식이며 **라우트 트리 파일을 도구가 생성**한다(문서 요약에서 생성 파일명·커밋 여부는
  확인 못 함 — 미확인). 화면이 넷으로 고정이므로 **코드 기반 경로표 한 파일**이 병렬 충돌면에서
  단순하다(§10).
- 폼: react-hook-form 7.89.0 + zod 4.6.5가 일반적이나 **이 앱에는 필요성이 미확인**이다.
  "읽기와 쓰기가 같은 정규화 함수"·"폼 복귀 반올림 금지" 규칙상 클라이언트가 검증·정규화를 따로
  갖는 것이 위험이라, 도입하더라도 정규화는 서버에 두고 클라이언트는 표시 검증만 한다(ADR 미결).

## 6. 서버 API 정의에서 TS 타입 뽑기

### 6-1. FastAPI 쪽 사실

- `app.openapi()`가 서버를 띄우지 않고 OpenAPI 문서를 딕셔너리로 준다(출처:
  https://fastapi.tiangolo.com/how-to/separate-openapi-schemas/ ). 파일로 덤프하는 스크립트를
  빌드 단계에 둘 수 있다.
- `FastAPI(generate_unique_id_function=...)`으로 오퍼레이션 ID를 바꿀 수 있고(문서 설명:
  "Particularly useful for automatically generating clients"), `openapi_url=None`이면 `/openapi.json`·
  `/docs`·`/redoc`이 모두 꺼진다. 기본값은 켜짐이다(출처:
  https://fastapi.tiangolo.com/reference/fastapi/ ). **개발 중 문서 노출을 둘지, 설치본에서 끌지는
  ADR 미결**(§11).
- `separate_input_output_schemas`(기본 True)는 기본값이 있는 필드를 입력에서는 선택, 출력에서는
  필수로 나눠 준다. 같은 모델이 `Item-Input`·`Item-Output` 두 타입이 되어 화면 쪽 타입 이름이
  늘어난다(같은 출처). 끄면 하나가 되지만 출력 필수 정보가 사라진다 — 결정거리.

### 6-2. 생성기 후보

| 후보 | 버전·공개일 | 방식 | 확인한 점 |
|---|---|---|---|
| **openapi-typescript + openapi-fetch** | 7.13.0 / 0.17.0 (둘 다 2026-02-11), MIT | 타입 파일(`.d.ts`) 하나만 생성, 호출은 경로 문자열 키 기반 | 저장소는 2026-09-25에도 커밋이 있으나 대부분 의존성 갱신. 메인테이너 한 명이 바쁘다는 취지의 발언(#2841), 취약한 전이 의존성 `@redocly/openapi-core 1.x` 이슈(#2846, 열림). **빌드 때만 도는 개발 의존성이라 설치본에는 들어가지 않는다.** OpenAPI 3.0·3.1 지원 |
| **@hey-api/openapi-ts** | 0.99.0 (2026-06-22), MIT | 타입 + 호출 함수(SDK) + 선택 플러그인 생성 | **1.0 이전**이라 변경이 잦을 수 있다. Node `>=22.18`, peer `typescript >=5.5.3 \|\| >=6`. TS 7과의 실제 호환은 미확인 |
| orval | 8.39.0, MIT | 호출 함수·Query 훅까지 생성 | 이번에 세부 확인 안 함(미확인) |

출처: npm 각 패키지 · https://github.com/openapi-ts/openapi-typescript/issues/2841 ·
https://github.com/openapi-ts/openapi-typescript/issues/2846 · https://openapi-ts.dev/introduction

**평가.** 생성 코드가 타입 파일 하나뿐인 openapi-typescript가 "화면 폴더가 생성물을 건드리지
않는다"는 병렬 조건에 가장 맞는다(§10). 대가는 TS 6 고정(§3)과 유지보수 속도다. 함수까지 생성하는
hey-api는 반대로 생성 파일이 많다. 어느 쪽이든 **FastAPI 기본 오퍼레이션 ID(경로·메서드를 이어 붙인
긴 이름)는 생성 함수·타입 이름에 새므로** 고정 규칙이 필요하다.

## 7. 한글 글꼴 동봉과 라이선스

### 7-1. 원문으로 확인한 것

- **Pretendard**: 저장소 `orioncactus/pretendard`의 `LICENSE`(원문 확인). 저작권 표기
  "Copyright (c) 2021, Kil Hyung-jin ... with Reserved Font Name 'Pretendard'", 그리고 포함된 Source
  Sans(Adobe)·Inter·M PLUS 1 각각의 저작권 표기가 한 파일에 있고 **SIL OFL 1.1**이다.
  npm `pretendard@1.3.9`(2023-11-05)·`@fontsource/pretendard@5.3.0`(2026-07-19)의 license 필드도
  OFL-1.1이다. (GitHub의 자동 판별은 NOASSERTION — 복합 저작권 표기 때문이며 실제 조항은 OFL.)
- OFL 1.1 조항 원문(Pretendard `LICENSE`):
  - 2) "Original or Modified Versions of the Font Software may be bundled, redistributed and/or sold
    with any software, provided that each copy contains the above copyright notice and this license."
  - 3) "No Modified Version of the Font Software may use the Reserved Font Name(s) unless explicit
    written permission is granted by the corresponding Copyright Holder."
  - 5) 수정판이든 아니든 "must be distributed entirely under this license".
  → **소프트웨어와 함께 동봉·재배포는 허용**이다. 조건은 저작권 표기와 라이선스 전문을 같이 두는 것.
- **공개 저장소에 올리는 경우의 함정.** OFL FAQ: "Removing any parts of the font when delivering a
  webfont to a browser, including unused glyphs and smart font code, is considered modification" —
  **글리프를 덜어낸 부분집합(서브셋)은 수정판**이라 예약 이름(RFN) 'Pretendard'를 그대로 쓸 수 없다.
  WOFF2 변환은 "원본 데이터가 압축 외에 바뀌지 않았다면" 이름 유지가 허용된다. 출처:
  https://openfontlicense.org/ofl-faq/ . "라이선스 전문 없이 배포 가능한 경우"는 프로그램에 번들된
  때뿐이다(같은 FAQ)이지만, **공개 저장소에는 번들이 아니라 소스로 올라가므로 전문 동봉이 안전하다**
  (해석 — 법률 자문 아님).
- **Noto Sans KR**: Google Fonts 저장소 `ofl/notosanskr/OFL.txt` 첫 줄 "Copyright 2014-2021 Adobe
  ... with Reserved Font Name 'Source'". RFN은 'Source'이고 'Noto Sans KR'이 아니므로 서브셋해도 이름은
  유지된다(해석). npm `@fontsource/noto-sans-kr` 5.3.0·`@fontsource-variable/noto-sans-kr` 5.3.0 모두
  OFL-1.1.

### 7-2. 동봉 후보와 크기

| 후보 | 크기(실측, jsDelivr 파일 목록) | 라이선스 처리 |
|---|---|---|
| Pretendard Variable 전체 woff2 `dist/web/variable/woff2/PretendardVariable.woff2` | **2,057,688 B** | 원작자 배포본 그대로라 RFN 문제 없음 |
| 같은 글꼴 동적 서브셋 조각(`woff2-dynamic-subset/`) | 조각 약 32~44 KB씩, 합계 약 2.96 MB | 원작자가 낸 조각이라 우리가 줄인 것이 아니다. 우리가 다시 자르면 수정판이 된다 |
| `@fontsource/pretendard` 5.3.0 | 설치 크기 약 17.0 MB(여러 굵기·조각) | **파일이 원작자 배포본 그대로인지는 미확인** |
| 시스템 글꼴 목록(맑은 고딕 등) | 0 B | 동봉 없음. 사양서의 글꼴 취향이 우선 |

설치본에 글꼴이 들어가므로 웹 서비스처럼 조각 내려받기가 필요 없다 → **전체 woff2 한 벌(약 2 MB)을
원본 그대로** 두는 쪽이 라이선스·단순함 면에서 낫다. 글꼴 파일과 `LICENSE` 사본을 같은 폴더에 두고
`README`나 별도 고지 문서에서 출처를 밝힌다. **어떤 글꼴을 쓸지는 시안·사양서(001-N15)가 정한다.**
Pretendard는 요건을 충족하는 후보 중 하나일 뿐이다.

## 8. 시험

- **Vitest 5.0.3**(2026-09-30). Vite 6.4 이상·Node 22.12 이상 요구. 브라우저 모드 있음.
  출처: https://vitest.dev/guide/
- 화면 단위 시험: `@testing-library/react` 16.3.3 · `@testing-library/user-event` 14.6.7 ·
  `@testing-library/jest-dom` 7.0.1 · 환경은 `jsdom` 30.1.1(Node `^22.22.2 || ^24.15.0 || >=26`) 또는
  `happy-dom` 20.14.5. 어느 쪽을 쓸지는 미결(이 조사에서 둘의 한글 입력 이벤트 차이는 확인 못 함).
  API 모의가 필요하면 `msw` 3.0.1.
- **E2E: Playwright 1.63.0**(2026-09-04, Apache-2.0). 요구: Node 22·24·26, macOS 14 이상, Windows
  11 이상. 기본 설치 브라우저는 Chromium·WebKit·Firefox. `webServer`로 서버를 띄운 뒤 시험한다.
  출처: https://playwright.dev/docs/intro · https://playwright.dev/docs/test-webserver
  - **병렬 노드의 부딪힘 주의.** `reuseExistingServer`가 참이면 같은 포트에 이미 떠 있는 서버를
    "그대로 재사용"한다(문서: 권장은 `!process.env.CI`). 워크트리 여럿이 같은 포트를 쓰면 **다른
    워크트리의 서버로 시험이 돈다.** 거짓이면 이미 점유된 포트에서 오류가 난다. 따라서 E2E 포트는
    워크트리별로 달라야 한다(ADR-002 4번의 "포트 고정/임의"와 직결).
  - **WebView2 직접 시험도 가능하다.** Playwright가 `connectOverCDP`로 WebView2에 붙는 방식이 문서에
    있다(윈도우 전용, 병렬 시 워커마다 `WEBVIEW2_USER_DATA_FOLDER` 분리). 계획서는 E2E를 맥에서
    개발용 서버로 돌리고 설치본은 사람이 보는 것으로 정했으므로 이 경로는 **선택지로만** 적는다.
    출처: https://playwright.dev/docs/webview2

## 9. FastAPI와의 접점

현황(이 저장소): 라우터가 모두 최상위 경로를 쓴다 — `/`, `/health`, `/prescription`,
`/prescription/deleted`, `/patients`, `/settings`(`routes_*.py`). `static/` 폴더는 비어 있고 `/static`
마운트가 있다. 미들웨어는 신뢰 호스트 검사(`localhost`·`127.0.0.1`, 포트 무시)와 교차 출처 쓰기 차단
(`Sec-Fetch-Site: same-origin`이거나 `Origin`이 요청 주소와 같을 때만 통과, 둘 다 없으면 거절)이다
(`src/yakdong_rx/app.py`, `config.py`).

- **경로 충돌.** 화면 경로(`/prescription`·`/patients`·`/settings`)가 지금 서버 렌더 화면 경로와
  같다. React 화면이 이 경로를 쓰려면 JSON API를 `/api/...` 같은 접두 아래로 분리해야 하고, Jinja
  화면 라우트는 사라져야 한다(ADR-002 5번 소관).
- **빌드 산출물 서빙.** Starlette `StaticFiles(html=True)`는 디렉터리에 `index.html`이 있으면
  내주고 `404.html`이 있으면 404에 쓴다. **SPA 대체 응답(없는 경로 → `index.html`)은 문서에 안내가
  없다.** 화면 경로가 넷뿐이므로 해당 경로를 명시적으로 `index.html`로 응답하거나, 해시 라우터
  (`/#/patients`)로 서버 대체 응답 자체를 없애는 선택이 있다(ADR 미결). 현 `_RevalidatedStaticFiles`는
  `Cache-Control: no-cache`를 붙이는데 이 성질은 빌드 파일에도 필요하다(해시 붙은 자산은 영구
  캐시도 가능 — 선택). 출처: https://www.starlette.dev/staticfiles/
- **설치본에 화면 파일 싣기.** 빌드 산출물은 보통 `.gitignore` 대상이다. hatchling은 기본적으로
  `.gitignore`를 따르므로 **무시된 빌드 산출물을 휠에 넣으려면 `artifacts`(또는 `force-include`)
  설정이 필요하다**(출처: https://hatch.pypa.io/latest/config/build/ ). 현재 `pyproject.toml`에는
  없다. 설치본이 휠이 아니라 PyInstaller류라면 해당 도구의 데이터 포함 설정이 대신한다(001-N13).
- **개발 중 프록시.** Vite `server.proxy`는 `target`·`changeOrigin`·`ws`를 받는다. 개발 서버 기본
  호스트는 `localhost`이고 `allowedHosts` 기본이 `localhost`·`*.localhost`·모든 IP다(출처:
  https://vite.dev/config/server-options ). **이 앱의 교차 출처 검사와 부딪히는 지점:**
  `Sec-Fetch-Site` 헤더가 오면(현행 브라우저·WebView2) 프록시 뒤에서도 `same-origin`이라 통과하지만,
  헤더가 없는 경로는 `Origin`(브라우저 주소 5173)과 요청 주소(서버가 본 Host)를 비교하므로
  **`changeOrigin: true`를 켜면 Host가 바뀌어 불일치로 403이 난다.** 프록시는 `changeOrigin`을 끄고
  쓰는 것이 안전하다(이 판단은 코드 읽기에 근거하며 실행으로 재현하지 않았다).
- **앱 창의 출처.** 화면이 FastAPI가 내주는 `http://127.0.0.1:<포트>`에서 열리면 같은 출처라
  기존 미들웨어를 그대로 통과한다. 데스크톱 셸이 **별도 출처**(예: Tauri의 내장 자원 주소)에서 화면을
  열면 API 호출이 교차 출처가 되어 이 미들웨어에 막힌다 — 001-N13 결과와 ADR-002 4번에서 함께
  정할 일이다.
- **같은 PC의 다른 프로그램.** 위 검사는 브라우저가 붙이는 헤더에 기대므로 **브라우저가 아닌 프로그램은
  헤더를 마음대로 쓸 수 있다.** 실행마다 만든 임의 토큰을 화면 파일에 심고 API 호출에 붙이게 하는 방식이
  도구 쪽에서는 쉽게 얹힌다(openapi-fetch는 요청 미들웨어를 지원한다 — 일반 지식, 이번에 1차 출처
  미확인). 어디까지 막을지는 ADR-002 4번.

## 10. 001-N8·N9·N10 병렬 때 부딪히는 공유 지점 — 도구 쪽에서 알게 된 것

1. **생성 타입 파일.** 라우터마다 엔드포인트가 늘면 OpenAPI 문서의 `paths`·`components`가 한 파일에서
   바뀐다. 이 파일을 커밋하면 세 노드가 같은 파일을 고쳐 합칠 때 충돌한다. 대안: 생성물은
   **커밋하지 않고**(`.gitignore`) 개발·시험·빌드 직전(`predev`·`pretest`·`prebuild`)에 생성한다.
   대가는 워크트리마다 파이썬 환경이 있어야 생성이 돈다는 것과, 타입 변경이 PR 차이에 보이지 않는다는
   것이다. 커밋하는 쪽을 택하면 "충돌 시 어느 쪽도 취하지 말고 재생성" 규칙이 필요하다(ADR 미결).
2. **오퍼레이션 ID.** FastAPI 기본 ID는 경로·메서드에서 만들어져, 경로를 고치면 생성 타입의
   `operations` 키가 바뀐다. 라우터별 접두와 `generate_unique_id_function`으로 이름 규칙을 N18이
   고정해야 한다. 병렬 노드가 서로의 이름을 침범하지 않도록 **태그(또는 라우터 접두)를 화면 폴더
   이름과 맞추는 것**이 단순하다.
3. **화면 경로표.** 파일 기반 라우팅은 도구가 경로 트리 파일을 생성해 공유 파일이 늘어난다(§5).
   코드 기반 경로표 한 파일에 네 경로를 N18이 모두 선언하고, 각 화면은 `features/<이름>/` 안의
   진입 컴포넌트를 지연 불러오기로 가리키면, 병렬 노드는 자기 폴더 안만 고치면 된다.
4. **package.json·락 파일.** `package-lock.json`도 같이 공유 지점이다(한 노드가 패키지 하나만 더해도
   락 파일이 통째로 바뀌고 두 노드가 합칠 때 충돌한다). 부품 기반이 **통합 패키지 하나**(Base UI
   `@base-ui/react`, Radix `radix-ui`)면 N18이 먼저 깔아 두기만 하면 이후 부품 추가에 의존성
   변경이 없다 — "N8~N10은 `package.json`에 더하지 않는다"는 약속을 지키기 쉽다. React Aria는
   `react-aria-components` 한 패키지도 되지만 하위 패키지가 많다. 락 파일의 플랫폼 문제(§2)도
   여기 얹힌다.
5. **토큰 파일(`@theme`)과 부품 래퍼 폴더.** 토큰 CSS와 공통 부품(`components/ui/`)을 N18이 확정해
   고정하면 화면 노드는 읽기만 한다. 사양서에 없는 부품이 필요해질 때의 보고 규칙이 필요하다.
6. **E2E 포트·설정.** §8의 `reuseExistingServer`·포트 충돌. 설정 파일(`playwright.config.ts`)은
   하나로 두고 화면별 시험 파일(`e2e/<이름>.spec.ts`)만 나누는 편이 충돌이 없다.
7. **타입 검사·린트 설정.** `tsconfig`·린트 설정은 N18이 닫고 노드는 건드리지 않는다.
   `tsconfig`의 경로 별칭은 Vite 8이 `paths`를 내장 지원한다(§2).

## 11. 권고 구성 1안과 이유

- **Node 24 LTS(24.15 이상) + npm 11.6.2 이상 + `package-lock.json`.** 하한이 맞는 가장 낮은
  LTS이고 락 파일 버그 수정선(§2)을 만족한다. 윈도우 러너에서 `npm ci`가 통과하는지 N18이 확인.
- **React 19.3 · Vite 8.3 · `@vitejs/plugin-react` 6.1 · TypeScript 6.0.3 고정.**
- **Tailwind 4.3 + `@theme` 토큰(`--color-*: initial`로 기본 팔레트 제거).** 사양서 토큰이 코드 한
  파일로 1:1 옮겨지고, 화면별 공유 스타일시트가 필요 없다.
- **Base UI 1.8(`@base-ui/react`) + `components/ui/`의 얇은 자체 래퍼.** 겉모습이 없어 뜯어낼 기본값이
  없고, 필요한 부품(자동완성·숫자 칸·필드·대화상자·탭·토스트)을 갖추며, 통합 패키지 하나라
  `package.json` 공유 지점 문제가 작다. **차선은 React Aria Components**(한국어 문구가 있고 `ComboBox`가
  자유 입력을 받는다. 대신 의존이 많다). 두 기반을 섞지 않는다. 한글 입력기 시험(§4-2)을 N18 초반에
  통과해야 확정한다.
- **TanStack Query 5.104 + React Router 8.4(코드 기반 경로표 한 파일).**
- **`app.openapi()` 덤프 → openapi-typescript 7.13 → `schema.d.ts`(커밋 안 함) + openapi-fetch 0.17.**
  FastAPI에 `generate_unique_id_function`을 두고 JSON API는 `/api` 접두 아래로.
- **글꼴: 사양서가 고른 글꼴이 OFL 계열이면 원작자 배포본(무변형 woff2)과 `LICENSE` 사본을 동봉.**
  Pretendard Variable이면 약 2 MB.
- **시험: Vitest 5 + Testing Library + jsdom, Playwright(맥·Chromium, 워크트리별 포트).**
- **서빙: 빌드 산출물을 FastAPI가 내주고, 화면 경로 네 개만 `index.html`로 응답(또는 해시 라우터).
  개발 중에는 Vite 프록시를 `changeOrigin` 끄고 사용.**

이유: ① 사양서 → 토큰 → 부품의 경로에 "되돌려야 할 기본값"이 없다 ② 병렬 노드가 닿는 공유 파일이
토큰·경로표·`package.json`·생성 타입 넷으로 줄고 모두 N18이 먼저 닫을 수 있다 ③ 확인한 최신 판끼리
요구 하한이 Node 24 하나로 모인다 ④ 알려진 걸림돌(TS 7, 락 파일, 한글 입력기)이 각각 고정·검증
항목으로 분리된다.

## 12. ADR-002(001-N16)에서 정해야 할 미결 사항 (도구 쪽)

1. 부품 기반 확정(Base UI / React Aria) — 한글 입력기 시험 결과가 입력.
2. TypeScript 고정 정책: 6.0.3 고정을 언제까지, 7.1 이후 올림 기준.
3. 생성 타입 파일을 커밋하는가(§10-1)와 합칠 때 규칙.
4. 오퍼레이션 ID·태그·접두 규칙, `separate_input_output_schemas` 유지 여부.
5. 설치본에서 `/docs`·`/redoc`·`/openapi.json` 노출 끄기(`openapi_url=None`) 여부.
6. 경로표 방식: 코드 기반 한 파일 + 서버 대체 응답 / 해시 라우터.
7. 정규화·검증을 클라이언트에 두는가(react-hook-form·zod 도입 여부) — 규칙상 서버 한 곳.
8. 처방 저장에 낙관적 갱신을 쓰지 않는다는 규칙의 명문화(§5).
9. 같은 PC 다른 프로그램 방어 수준(실행별 토큰 도입 여부)과 포트 고정/임의(E2E 포트 포함).
10. 린트·서식 도구: Biome 2.5 / ESLint 10(TS 6 고정이 전제). 존재하지 않는 Tailwind 클래스를 잡는
    규칙을 둘지.
11. 빌드 산출물의 위치와 휠·설치본에 싣는 방법(`artifacts`/`force-include` 또는 패키징 도구 설정 —
    001-N13과 연동).
12. 락 파일 관리: npm 유지 / pnpm 전환(§2의 미확인 사항 확인 후).
13. 글꼴 선택과 동봉 형식(전체 woff2 무변형 / 시스템 글꼴) — 001-N15 사양서와 연동.
14. React Compiler 사용 여부(필수 아님).
15. 개발 프록시의 `changeOrigin` 정책과, 셸이 화면을 여는 출처(001-N13 결과)의 일치 확인.

## 13. 확인하지 못한 것

- `@fontsource/pretendard`의 파일이 원작자 배포본과 바이트 단위로 같은지.
- pnpm 락 파일의 플랫폼 처리, npm 11.6.2 이상에서 락 파일 문제가 실제로 사라졌는지(이슈 댓글 보고만).
- hey-api·orval의 TS 7 호환, openapi-typescript의 per-tag 분할 출력 가능 여부.
- Tailwind의 미정의 클래스 무시 동작에 대한 1차 문서.
- Base UI·React Aria의 한글 입력기 동작 전반(이슈 존재만 확인, 재현 안 함).
- jsdom vs happy-dom의 한글 입력 이벤트 차이.
- WebView2 런타임이 윈도우 10 일부 PC에 없는 경우의 처리(001-N13 소관).
- 위 §9의 `changeOrigin` 충돌은 코드 읽기에 근거하며 실행으로 재현하지 않았다.
