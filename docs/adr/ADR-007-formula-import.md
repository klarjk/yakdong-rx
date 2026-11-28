---
title: 엑셀 가져오기에 처방 서식(내 서식) 갈래 — 「서식」 폴더 분류, 따로 고르기, 복용주의 도형 읽기
status: Accepted
created: 2026-11-27
project: yakdong-rx
tier: Normal
tags: [adr]
---

# ADR-007: 처방 서식 가져오기 — 넣을 때 갈래를 정하고, 같은 판정 앞부분을 지나, 내 서식 저장 입구 하나로 넣는다

## Context

DEV_PLAN-007은 엑셀 처방전 가져오기(ADR-003)에 「서식」 갈래를 더한다. 처방명·출전·약재만 채운 서식용 엑셀 파일을
내 서식(`user_formula`)으로 넣어, 처방전 화면의 서식 찾기에 바로 뜨게 한다. 이 문서는 007-N4(서버·README)와 007-N5(화면)가
바로 착수할 수 있도록 분류 시점·입구·판정 순서·API·저장 호출·복용주의 표현을 정한다. 화면 모양은 007-N3이 정한다.

### 사용자 확정 결정 (이 문서가 다시 저울질하지 않는다 — 원장님 2026-11-27)

- **자동 분류.** 가져올 폴더 안에서 이름이 정확히 `서식`인 하위 폴더(깊이 무관) 아래의 xlsx는 전부 서식, 나머지는 지금처럼
  환자 처방이다. 폴더 이름은 NFC 정규화 뒤 비교한다. `서식` 폴더는 앱이 정한 사용법이고 README에 적는다.
- **따로 고르기도 둔다.** 파일·폴더를 골라 통째로 서식으로 지정하는 입구. 두 입구는 같은 서식 처리 과정을 지난다.
- **양식은 환자 처방전과 같다** — 저장된 샘플 템플릿의 칸 위치를 그대로 쓴다.
- **환자 칸은 버린다.** 서식 파일의 날짜·차트번호·이름은 채워져 있어도 버리고, 환자 처방으로 넣지 않는다. 채워져 있던 파일에는
  결과 목록에 「환자 정보 있음」 표시를 단다.
- **같은 이름.** 이미 내 서식에 있는 이름은 기본 건너뛰기, 덮어쓸 것만 원장님이 체크한다. 넣을 묶음 안에 같은 이름이 둘 이상이면
  어느 것도 자동으로 넣지 않고 표시한다.
- **복용주의는 파일의 도형 강조에서 읽는다.** 못 읽으면 「복용주의를 건드리지 않는 서식」으로 넣는다.
- 저장은 `userformula.save` 하나를 지난다. 그램은 파일에서 받지 않고 서버가 돈수·환산으로 계산한다. 약재 이름은 바꾸지 않는다.

### 이 문서가 부딪히는 코드 사실 (조사 브리핑·007-N1)

- 가져오기 세션(`importing.Session`)의 `Source`·`FileResult`·`counts`에는 파일 종류 칸이 없다. 판정 `classify`는 환자 처방
  하나만 안다. 넣을 때는 확장자 필터와 `Source` 생성만 하고, 판정은 `/check`·`/commit`에서 한다.
- 폴더 걷기 `expand_paths`의 표시 이름은 **고른 폴더 이름부터의 상대 경로**(`as_posix`)다. 파일을 직접 고르거나 올리면
  파일 이름 하나뿐이다(`display_name`은 마지막 경로 성분만 남긴다).
- 다리 `Bridge`의 공개 메서드는 넷(`get_token`·`set_dirty`·`choose_folder`·`choose_import`)이고 시험이 집합을 단언한다.
  `choose_import`의 열거값은 `IMPORT_KINDS = ("sample", "files", "folder")`다.
- `userformula.save`는 검증(`_validate` — 문장 목록)·재계산·**함수 안 commit**·`expect=(번호, 지문)`일 때 `BEGIN IMMEDIATE`를
  한다. 그래서 환자 가져오기 묶음의 바깥 트랜잭션(`importing.commit`의 `BEGIN IMMEDIATE`) 안에서 부를 수 없다.
- `user_formula.caution_tags`는 `NOT NULL DEFAULT ''`이고 `''`은 「얹을 때 전부 해제」다. 「모름(건드리지 않음)」을 나타낼
  칸이 없다. 화면 얹기 계약은 이미 `caution_tags: null` = 건드리지 않음이다(기본 서식 `formula_template`이 쓴다).
- `userformula.fingerprint`는 `SELECT *`의 해시라 칸을 더하면 저절로 지문에 들어간다. 스키마 판은 3이다.
- 확장 창구 `FormulaFull.cautions`는 `tuple[str, ...]`이고 `_full`은 `applied.caution_tags or ()`로 채운다.
- 발행은 도형 파트를 `xl/drawings/drawing1.xml` 고정 경로로 찾는다. 시트 관계(rels)를 읽는 코드는 없다.
  가져오기는 `xlsxsafe.read_entries`로 바이트를 검사한 뒤 그 항목 목록을 버린다.
- 007-N1: 복용주의 도형 강조는 **읽힌다.** 판정은 「런 하나라도 굵기·밑줄·비검정 글자색」의 합집합이어야 한다(색 단독은 흑백
  발행을 전부 놓치고, 굵기 단독은 색만 남긴 손편집을 놓친다). 한계는 도형 글자가 바뀐 파일·도형 없는 파일·같은 라벨 중복·
  기본 모양이 굵게/색 글자인 서식이다. 엑셀 실물 저장본은 확인하지 못했다(007-N6 몫).

### 이 문서의 위협 모형

ADR-003의 넷(남이 만든 xlsx·환자 정보 유출·두 환자가 한 행으로·조용한 값 변경)을 그대로 잇는다. 더해지는 것은 둘이다.

1. **환자 파일이 서식으로 새어 들어감** — `서식` 폴더에 잘못 들어간 환자 처방전의 환자 칸이 서식에 실리면 안 된다. 서식 테이블에는
   환자 칸이 없으므로 통로는 「처방명·출전·메모성 글자」뿐이고, 이 문서는 환자 칸 값을 읽어 **있음 여부만** 쓴 뒤 버린다.
2. **되돌릴 수 없는 덮어쓰기** — 내 서식 덮어쓰기는 지우고 다시 넣기다. 사람이 고른 파일만, 미리보기 때 본 그 판만 덮는다.

---

## Decision

### 1. 갈래는 넣을 때 정해 `Source`에 싣는다 — 판정 때 다시 정하지 않는다

#### 1-1. `Source.kind`

`importing.Source`에 `kind: Literal["patient", "formula"] = "patient"` 칸 하나를 더한다. 넣는 순간 정해지고 바뀌지 않는다.
세션 응답·결과에 이 값을 싣는다(5절). 기본값이 `patient`라 지금 `Source`를 만드는 모든 자리는 그대로 환자 갈래다.

#### 1-2. 분류 함수 하나 — `importing.in_formula_folder(display) -> bool`

```python
FORMULA_FOLDER = "서식"

def in_formula_folder(display: str) -> bool:
    """표시 이름의 폴더 성분(마지막 성분 = 파일 이름 제외) 중 NFC로 「서식」과 같은 것이 있는가."""
    return any(textnorm.nfc(part) == FORMULA_FOLDER for part in display.split("/")[:-1])
```

- 비교는 `textnorm.nfc` 뒤 **정확 일치**다. `strip`·대소문자 접기·부분 일치(`서식모음`)를 하지 않는다.
- 판정 대상은 **고른·놓은 뿌리 안의 경로**다. 폴더 걷기의 표시 이름은 고른 폴더 이름부터 시작하므로(코드 사실), **고른 폴더 자신이
  `서식`이면 그 아래 전부가 서식**이다(깊이 무관). 뿌리 바깥(고른 폴더의 부모 쪽) 이름은 보지 않는다.
- 파일을 직접 고르거나 놓은 경우·올린 경우는 표시 이름에 폴더 성분이 없으므로 **언제나 환자 갈래**다. 그 파일이 디스크에서
  `서식` 폴더 안에 있어도 보지 않는다 — 서식으로 넣으려면 따로 고르기(2절)를 쓴다.
- `expand_paths`는 고치지 않는다. 표시 이름이 곧 「뿌리 안 상대 경로」라는 기존 사실 위에 분류를 얹는다.

#### 1-3. 입구별 시점

| 입구 | 분류가 일어나는 곳 | `Source.kind` |
|---|---|---|
| 다리 `choose_import("folder")`·`("files")` | `Session.add_paths(entries)` 안, 자물쇠 안에서 항목마다 `in_formula_folder(display)` | 폴더 걷기: 성분에 `서식`이 있으면 `formula` / 파일 고르기: `patient` |
| 다리 `choose_import("formula_files")`·`("formula_folder")` | `Session.add_paths(entries, formula=True)` | 전부 `formula`(폴더 이름 무관) |
| 파이썬 드롭 처리기 | 드롭 시점의 `_add_import_paths("files", …)` → `add_paths` | 폴더 드롭은 폴더 걷기와 같음, 파일 드롭은 `patient` |
| `POST /api/import/sources/upload` | `add_bytes(display, data, formula=False)` | `patient` |
| `POST /api/import/sources/upload?kind=formula` | `add_bytes(display, data, formula=True)` | `formula` |
| 샘플(`sample`·`/sample/upload`) | 분류 없음 | 샘플은 목록 항목이 아니다 |

`add_paths(entries, *, formula: bool = False)`의 `kind` = `"formula" if formula or in_formula_folder(display) else "patient"`.
상한(`MAX_SOURCES`·`MAX_UPLOADED_SOURCES`)은 두 갈래를 합쳐 센다(바뀌지 않음).

---

### 2. 따로 고르기 입구 — 다리는 열거값 둘, 올리기는 질의 인자 하나. 다리 메서드는 넷 그대로

#### 2-1. 다리

- `IMPORT_KINDS = ("sample", "files", "folder", "formula_files", "formula_folder")`. **메서드를 더하지 않는다** — `choose_import(kind)`의
  열거값만 는다. 공개 메서드 넷 단언 시험은 그대로 통과해야 한다.
- `pick_import(kind)`: `folder`·`formula_folder`는 `FileDialog.FOLDER`, 나머지는 `FileDialog.OPEN`(`allow_multiple`은 `files`·
  `formula_files`일 때 참, `file_types`는 지금과 같음).
- `_add_import_paths(kind, paths)`: `formula_*`이면 `SESSION.add_paths(expand_paths(paths), formula=True)`. 반환·오류 꼴(`{added, error}`)은
  그대로다.
- 화면 `bridge.ts`의 `ImportKind`에 두 값을 더한다. `bridge.ts` 머리 주석과 `desktop.py` `IMPORT_KINDS` 주석에 ADR-007을 단다.

#### 2-2. 올리기

- 기존 `POST /api/import/sources/upload`에 질의 인자 `kind: Literal["patient", "formula"] = "patient"`를 더한다. 새 경로를 만들지 않는다
  (본문 읽기·413·409 규칙을 한 벌만 둔다). 질의 인자에 이름·경로가 없으므로 로그 규약과 부딪치지 않는다(접속 로그는 꺼져 있다).
- 화면 `upload.ts`는 서식 올리기 때 `params.query.kind = "formula"`를 싣는다.

#### 2-3. 화면 단추 자리(수준만 — 모양은 007-N3)

- 「나머지 파일」 단계의 넣기 영역에 **두 줄**: 첫 줄은 지금 그대로(「파일 고르기」「폴더 고르기」, 다리 없으면 「파일 올리기」) +
  「폴더 안 `서식` 폴더는 서식으로 들어갑니다」 안내 한 줄. 둘째 줄이 「서식으로 넣기」 — 다리 있으면 「서식 파일 고르기」「서식 폴더 고르기」,
  없으면 「서식 파일 올리기」.
- 드롭 영역은 하나 그대로다(드롭은 언제나 1-2의 자동 분류). 서식 전용 드롭 영역은 두지 않는다(「미룬 방어」).
- 샘플 템플릿이 없으면 두 줄 모두 지금처럼 닫힌다(서식도 템플릿 칸을 쓴다 — 7절).

---

### 3. 서식 판정 — 앞 7단계는 환자 갈래와 같은 코드, 뒤는 내 서식 저장 검증을 그대로 쓴다

#### 3-1. 함수 자리

- 새 모듈 `importformula.py`에 `classify_formula(conn, source, template, *, preview) -> tuple[FileResult, FormulaRecord | None]`를 둔다.
  `importing.classify`는 고치지 않는다. 미리보기·가져오기 함수(`importing.check`·`commit`)는 `source.kind`로 둘 중 하나를 부른다.
- 1~7단계(아래 표)는 `importing`에서 떼어 낸 `open_sheet(source, template) -> Opened(entries, sheet)` 하나를 두 갈래가 함께 지난다.
  지금 `read_file`의 열기·시트 검사·서식 일치 부분을 그대로 옮긴 것이고, `open_workbook`이 버리던 `read_entries`의 항목 목록을
  돌려주게 바꾸는 것 말고는 동작이 같다(복용주의 읽기가 그 항목을 다시 쓴다 — 6절). 이 구간의 예외를 `unreadable`로 모으는 규칙도 같다.
- 모듈 순환을 피한다: `importformula`는 `importing`(`open_sheet`·`Skip`·`FileResult`)을 모듈 머리에서 불러오고, `importing.check`·`commit`은
  `importformula`를 **함수 안에서** 불러온다.

#### 3-2. 순서와 사유 코드

| 순서 | 판정 | 사유 코드 | 문구(`MESSAGES`) |
|---|---|---|---|
| 1~7 | 환자 갈래와 같다(`not_xlsx`·`too_large`·`unreadable`·`locked_or_old`·`multi_sheet`·`form_mismatch`) | 같음 | 같음 |
| 8 | 칸 읽기(4-1). 예외는 `unreadable` | `unreadable` | 같음 |
| 9 | `userformula.check(draft, settings)`(3-3)의 첫 문제 | `no_formula_name`·`no_herbs`·`too_many_herbs`·`too_long`·`not_number` | 저장 검증 문장 그대로(여럿이면 기존 `invalid`처럼 모두 잇는다) |
| 10 | 이 세션의 **아직 가져오지 않은** 다른 서식 파일과 이름이 같음(3-4) | `name_repeated` | 넣을 파일 가운데 같은 이름의 서식이 둘 이상입니다 — 하나만 남겨 주세요 |
| 11 | 내 서식에 같은 이름이 있음(이름은 `textnorm.clean` 정확 일치 — 저장의 `UNIQUE`와 같은 기준) | `name_taken` | 같은 이름의 내 서식이 이미 있습니다 — 덮어쓰려면 체크해 주세요 |
| 사후 | 덮어쓰기를 고른 파일의 대상 번호·지문이 가져오기 때 미리보기 때와 다름(대상이 지워졌으면 새로 넣는다 — 4-4) | `formula_changed` | 미리보기 뒤 같은 이름의 내 서식이 바뀌어 덮어쓰지 않았습니다 |
| 사후 | 저장의 예기치 못한 예외(5-3) | `import_failed` | 같음 |

- 새 사유 코드는 여덟이다: `no_formula_name`·`no_herbs`·`too_many_herbs`·`too_long`·`not_number`·`name_repeated`·`name_taken`·`formula_changed`.
  `importing.MESSAGES`·`routes_import.Reason`·`fields.ts`의 `REASON_LABELS` 세 곳에 함께 더한다(기존 규칙).
- 환자 전용 사유(`missing_required`·`invalid`·`name_mismatch`·`chart_conflict`·`duplicate`)는 서식 갈래에서 나오지 않는다. 서식에는
  필수 4항목 검사가 없고 처방명 하나만 저장 검증이 본다.
- 순서 9가 10·11보다 앞이다 — 저장할 수 없는 파일은 이름 다툼에 끼지 않는다(묶음 안 중복으로 세지 않는다).
- 복용주의 읽기(6절)는 판정 순서에 들지 않는다 — 어떤 읽기 결과도 파일을 건너뛰게 하지 않는다.
- **「환자 정보 있음」은 건너뜀 사유가 아니라 표시다.** 순서 8에서 정해지고, 그 뒤 어느 결과(가져올 수 있음·건너뜀·가져옴)에도 붙는다.
  결과의 별도 칸 `patient_info: bool`로 싣는다(`notes`는 「못 읽은 칸 이름」 목록이라 뜻을 섞지 않는다). 1~7에서 걸린 파일은
  칸을 읽지 않았으므로 `False`다.

#### 3-3. 저장 검증의 사유 코드 — `userformula`가 낸다

- `userformula._validate`가 문장 대신 `Problem(code, message)` 목록을 내게 바꾸고, `Blocked`에 `codes: list[str]`를 더한다.
  `Blocked.reasons`(문장 목록)는 그대로다 — HTTP 422 `blocking`·확장 `FormulaBlocked(reasons)`는 바뀌지 않는다.
- 공개 함수 `userformula.check(draft, *, settings) -> list[Problem]` = `_compute` + `_validate`. `save`도 이 함수를 지난다.
  미리보기는 이 함수로, 가져오기는 `save`로 판정한다 — 같은 검증 하나다. 가져오기 쪽에 길이·줄 수·숫자 규칙을 따로 두지 않는다.
- 코드 대응: 처방명 빔 → `no_formula_name`, 약재 0줄 → `no_herbs`, 30줄 초과 → `too_many_herbs`, 40자 초과(처방명·출전·약재명·수치) →
  `too_long`, `rules.compute` 경고(숫자로 못 읽음·너무 큼) → `not_number`. 결과의 `reason`은 `_validate` 순서상 첫 문제의 코드다.

#### 3-4. 묶음 안 중복(`name_repeated`)

- 기준은 **이 세션에 넣은 서식 파일 전체**다(차례·요청 단위가 아니다). `PreviewState.formula_names: dict[str, int]`(정리한 이름 →
  처음 그 이름을 가진 파일 번호)를 미리보기가 채운다.
- 미리보기에서 이미 있는 이름을 만나면 새 파일을 `name_repeated`로 적고, **먼저 본 파일의 결과도 `name_repeated`로 고쳐 적는다**
  (`ok`·`name_taken`이던 것 — 덮어쓰기 체크와 대상도 지운다).
- 범위는 **아직 가져오지 않은** 서식 파일이다. 같은 이름의 파일이 이미 가져와졌으면(`imported`) 그 이름은 `formula_names`에서 빠지고, 새 파일은
  순서 10을 지나 순서 11(내 서식에 같은 이름 — DB에 이미 들어갔다)에 걸려 `name_taken`이 된다. 덮어쓰기 체크로 고칠 수 있다.
- **차례 경계·중간 가져오기.** 미리보기는 한 차례(최대 `ROUND_SIZE`)씩 돌고, 확인된 파일이 하나라도 있으면 가져오기를 누를 수 있다. 그 상태에서
  같은 이름의 짝이 아직 확인되지 않은 서식 파일을 먼저 넣으면 확정 전제(묶음 안 중복은 어느 것도 넣지 않음)가 깨진다. 그래서 둘을 정한다.
  1. `next_round("check")`는 **확인되지 않은 서식 파일을 먼저**(넣은 순서대로), 그다음 환자 파일을 고른다.
  2. `next_round("commit")`는 세션에 확인되지 않은 서식 파일이 하나라도 남아 있으면 **서식 파일을 고르지 않는다**(환자 파일만). 그 서식은
     `ok`로 남고 저장되지 않는다(「보류」). 화면은 `counts.by_kind.formula.unchecked`가 0이 아니고 `ok`가 남았을 때 「서식은 미리보기를 끝까지
     마친 뒤 들어갑니다」를 보인다(문장은 서버 문구 표에 둔다). 화면 구동 `drive`는 빈 차례에서 멈추므로 끝없이 돌지 않는다.
- 가져오기가 끝난 뒤 새로 넣은 서식 파일은 새 묶음이다 — 앞서 들어간 같은 이름은 순서 11의 `name_taken`(덮어쓰기 체크)으로 본다.
- `name_repeated`는 덮어쓰기 체크 대상이 아니다. 사람이 파일을 고쳐(지우거나 처방명을 바꿔) 세션을 다시 연다.
- `forget_checks()`(템플릿 저장)는 `formula_names`도 비운다 — 이미 가져온 서식은 범위 밖이고 DB에 있으므로 순서 11이 본다.

#### 3-5. 서식 결과에 싣는 처방명

서식 결과(`kind="formula"`)에만 `formula_name`(정리한 이름)을 싣는다. 덮어쓰기·묶음 안 중복을 사람이 가리려면 이름이 필요하다.
1~8에서 걸린 파일은 `None`이다. 환자 결과에는 지금처럼 싣지 않는다. 서식 이름은 화면에만 가고 로그에는 남기지 않는다(8절).

---

### 4. 서식 칸 읽기와 `userformula.save` 호출

#### 4-1. 칸 읽기 — 샘플 템플릿 칸 그대로

| 템플릿 항목 | 서식에서 | `Draft` 칸 |
|---|---|---|
| `formula_name`·`formula_source` | 읽는다 | 같은 이름 |
| `chub_count`·`dose_cc`·`po_count`·`don_to_gram` | 읽는다 | 같은 이름 |
| 약재 표 `herb_name`·`processing`·`don` | 읽는다 | `items`(`DraftItem`) |
| 약재 표 `gram`, `total_herb_g`·`total_liquid_cc`·`total_liquid2_cc`·`payment_amount` | **읽지 않는다** | — (그램·합계는 서버가 돈수·환산으로 계산) |
| `date`·`chart_no`·`name` | 있음 여부만 본다 | — (버린다, 4-3) |

- **모든 칸**(글자·숫자·돈)은 환자 갈래와 같은 셀→글자 함수 `tpl.cell_text` → `textnorm.clean` 한 경로를 지난다(ADR-003 §4-4 — 참/거짓은 빈 칸,
  날짜 셀은 ISO 날짜 글자, 시각·무한은 빈 칸, 정수 값 실수는 정수 글자). 서식 갈래에 자체 숫자 정리를 두지 않는다. 숫자로 읽을 수 있는지는
  저장 검증(`rules.parse_number`) 한 곳이 정한다 — 날짜로 바뀐 첩수 칸 같은 값은 `not_number`가 된다. 가져오기 쪽에서 숫자를 고치거나 버리지 않는다.
- 약재 줄은 템플릿 범위를 위에서 아래로 읽고, 세 칸이 모두 빈 줄만 뺀다(남은 줄은 순서대로). 약재명이 비고 돈만 있는 줄은 남겨
  저장이 지금 규칙대로 다루게 한다. 약재 이름은 바꾸지 않는다.
- 오류 값 셀(`#REF!` 등)은 기존 `Sheet.raw_at` 규칙대로 빈 칸이다. 서식 갈래는 `notes`(못 읽은 칸)를 쓰지 않는다 — 못 읽은 숫자는
  글자 그대로 넘어가 `not_number`가 된다.

#### 4-2. `Draft` 채우기

`Draft(formula_name, formula_source, chub_count, dose_cc, po_count, don_to_gram, items, caution_tags, caution_kept)` — 복용주의 두 칸은 6절의
읽기 결과로 채운다(`read`면 키 목록·`False`, `none`이면 `()`·`False`, `unknown`이면 `()`·`True`). `settings`는 요청마다
`settings.load_snapshot(conn)` 하나를 쓴다.

#### 4-3. 환자 칸

`date`·`chart_no`·`name` 칸의 `raw_at` 값이 있고 `clean(cell_text)`가 비지 않으면 `patient_info=True`. 값은 그 자리에서 버린다 —
`FormulaRecord`·결과·세션·로그 어디에도 싣지 않는다. 날짜·차트번호로 해석하지 않는다(있음 여부만).

#### 4-4. 덮어쓰기 선택 — API와 저장 호출

- 미리보기가 `name_taken`을 내면 세션에 그 파일의 **덮어쓸 대상** `(내 서식 번호, userformula.fingerprint)`를 적는다
  (`Session.formula_targets: dict[int, tuple[int, str]]`). 결과는 `status="skipped"`, `reason="name_taken"`, `overwrite=False`.
- `POST /api/import/overwrite` — 요청 `OverwriteIn{ids: list[int] (≤50), on: bool}`, 응답 `ResultsOut`(바뀐 결과만).
  - `on=True`: `reason="name_taken"`이고 대상이 적혀 있는 파일만 `status="ok"`, `overwrite=True`로 바꾼다. `reason`은 `name_taken`으로 둔다.
  - `on=False`: 되돌린다(`skipped`, `overwrite=False`).
  - 조건에 맞지 않는 번호(가져옴·다른 사유·그 사이 결과가 비워짐)는 바꾸지 않고 응답에서 뺀다. 오류로 막지 않는다.
  - 템플릿 저장(`forget_checks`)으로 결과가 비워지면 선택과 대상도 함께 비워진다.
- **전체 선택(007-N3 결정).** `OverwriteIn`에 `all: bool = False`를 더한다. `all=True`면 `ids`를 보지 않고 세션의 `reason="name_taken"`·대상 있는 서식 결과 전부에 `on`을 적용한다(50개 한도는 `ids`에만). 응답은 바뀐 개수와 처음 50개 결과다.
- `GET /skipped`는 `reason="name_taken"`인 결과를 체크 여부와 무관하게 싣는다(화면이 체크 상자를 다시 그릴 수 있게).
  `by_reason["name_taken"]`도 둘을 합쳐 센다.
- 가져오기의 저장 호출:
  - 덮어쓰기 안 함: `userformula.save(conn, draft, settings=s, overwrite=False)`.
  - 덮어쓰기 선택: `userformula.save(conn, draft, settings=s, overwrite=False, expect=formula_targets[id])`. 맹목 덮어쓰기
    (`overwrite=True`)는 쓰지 않는다 — 확장 창구와 같은 규칙(ADR-004).
  - `NameTaken`: 덮어쓰기 안 함이면 `skipped`·`name_taken`(그 사이 같은 이름이 생김 — 새 대상을 적어 체크할 수 있게 한다). 덮어쓰기
    선택이면 `skipped`·`formula_changed`(미리보기 뒤 대상의 번호·지문이 바뀜). 대상이 지워졌으면 `save`는 지문 대조 없이 새로 넣는다
    (`userformula.save`의 `exists is None` 길 — `NameTaken`이 나지 않는다). 결과는 `imported`·`replaced=False`다. 가져오기 때 다시 판정하면 순서 11에도
    걸리지 않으므로 대개 이 길로 가지 않는다. `formula_changed`는 체크 대상이 아니다 — 세션을 다시 열어
    미리보기하면 새 지문으로 `name_taken`이 된다.
  - `Blocked`: 미리보기 뒤 설정(환산)이 바뀐 경우 등. `Blocked.codes[0]`을 사유로 `skipped`.
  - 성공: `status="imported"`, 결과 칸 `replaced: bool`에 `Saved.replaced`를 싣는다.
- 덮어쓰기 선택 상태는 `counts().ok`에 든다 — 가져오기 차례(`next_round("commit")`)가 `ok`만 고르는 규칙을 그대로 쓴다.
- 가져오기는 미리보기 결과를 재사용하지 않고 파일을 다시 읽는다(ADR-003 7-3과 같음). 다시 읽은 판정이 `ok`가 아니면 그 결과로 적는다.

---

### 5. 세션·결과·차례·가져오기 — 환자와 서식은 한 목록, 한 차례, 다른 저장

#### 5-1. 결과·응답 칸(모두 더하기만 한다 — 기존 칸의 뜻은 그대로)

- `FileResult`·`FileResultOut`: `kind: "patient" | "formula"`(기본 `patient`), `patient_info: bool = False`, `formula_name: str | None = None`,
  `overwrite: bool = False`, `replaced: bool = False`, `caution: "read" | "none" | "unknown" | None = None`,
  `caution_note: str | None = None`(못 읽었을 때 서버 문장, 6-4). 환자 결과는 새 칸이 모두 기본값이다.
- `SourceOut`: `{id, display, kind}`. `first_sources`·`GET /next` 응답에 갈래가 실린다.
- `CountsOut`: 기존 다섯 칸(두 갈래 합)은 그대로 두고 `by_kind: {patient: KindCounts, formula: KindCounts}`를 더한다(`KindCounts`는 같은
  다섯 칸). 화면은 갈래별 수를 빼서 셈하지 않고 이 칸을 그대로 보인다.
- 결과 스키마가 바뀌므로 `npm run gen:api`로 생성 타입을 다시 만든다(커밋하지 않음 — 기존 규칙).

- **표시 달린 서식 결과 목록(007-N3 결정).** 화면 B안의 서식 칸은 표시(`patient_info`·`caution="unknown"`)가 달린 서식을 상태와 무관하게 보인다. `GET /formula-flags`(응답 `ResultsOut`, 최대 200건 + `truncated`)를 더해 세션의 서식 결과 중 표시가 하나라도 있는 것을 돌려준다. 화면은 차례 결과를 쌓지 않는다.
- **사양서 계약 보충(007-N3 결정).** ① `SkippedOut`에 `by_kind_reason: {patient: dict[str,int], formula: dict[str,int]}`(갈래별 사유 개수, 기존 `by_reason`은 합계 그대로) ② `CountsOut`에 `overwrite_selected: int`(세션 전체에서 덮어쓰기로 고른 서식 수) ③ `GET /session` 응답에 `formula_hold_note: str | None`(서식 보류 중일 때 서버 문장 「서식은 미리보기를 끝까지 마친 뒤 들어갑니다」, 아니면 `None`).
- **서식 찾기 딱지(007-N3 결정).** 서식 찾기 후보 `FormulaCandidate`와 내 서식 목록 응답에 `caution_kept: bool`을 더하고, 화면은 참이면 강조색 없는 작은 딱지 「복용주의 그대로」를 단다.

#### 5-2. 차례

- `ROUND_SIZE`·`IMPORT_CHUNK`·`drive`는 바꾸지 않는다. `next_round`는 3-4의 두 규칙(확인은 서식 먼저, 확인 안 된 서식이 남았으면 가져오기에서
  서식 보류)만 더한다 — 서식 파일이 없는 세션에서는 지금과 같은 순서다. 요청 하나(≤50)에 두 갈래가 함께 실릴 수 있다.
- `unrecorded`(이미 결과가 있는 파일을 다시 판정하지 않음)·`record`(가져온 결과를 덮지 않음, 세대가 다르면 적지 않음)도 그대로다.
  미리보기의 `name_repeated` 고쳐 적기(3-4)는 `record`로 한다 — 가져온 결과는 덮이지 않는다.

#### 5-3. `importing.commit` — 요청 하나 = 환자 트랜잭션 하나 + 서식 저장 여럿

- 받은 번호를 갈래로 나눈다. **환자 몫은 지금 `commit` 본문을 그대로 지난다**(같은 `BEGIN IMMEDIATE` 묶음·같은 `BatchFailed` 규칙). 환자
  묶음이 커밋된 **뒤에** 서식 몫을 파일마다 `userformula.save`로 저장한다. `save`가 자체 트랜잭션·커밋을 하므로 바깥 트랜잭션 안에서
  부르지 않는다(코드 사실).
- 환자 묶음이 `BatchFailed`·`OperationalError`로 실패하면 서식 몫은 손대지 않고 예외를 그대로 올린다 — 서식 파일은 `ok`로 남아 다시 누르면
  이어서 저장된다.
- 서식 저장 하나의 예기치 못한 예외: `save`가 자기 트랜잭션을 되돌린 상태다. `OperationalError`면 그때까지의 결과를 `record`한 뒤 그대로
  올린다(DB 탓 — 파일을 빼 두지 않음). 그 밖의 예외면 그 파일만 `import_failed`로 적고 **다음 서식 파일로 잇는다** — 앞서 저장한 서식은
  되돌릴 것이 없으므로 `BatchFailed`(「이번 묶음을 되돌렸습니다」)를 올리지 않는다.
- 가져오기 때 다시 판정한 서식이 11단계(같은 이름)에 걸리면 `overwrite=True`인 파일만 4-4의 `expect` 저장으로 가고, 아니면 `name_taken`이다.
- 결과는 환자 몫 다음 서식 몫 순서로 돌려준다. 화면은 순서에 기대지 않는다.

#### 5-4. 묶음 번호·백업

- 서식만 넣는 가져오기도 `POST /begin`을 지난다 — 가져오기 직전 백업이 서식 덮어쓰기(지우고 다시 넣기)를 되돌릴 유일한 수단이다.
  `/commit`의 묶음 번호 대조도 갈래와 무관하게 같다.
- `user_formula`에는 묶음 번호 칸을 두지 않는다. 묶음 번호는 가져온 **처방**을 알아보는 표시(ADR-003)이고, 서식은 이름이 곧 식별자다.

---

### 6. 복용주의 — 도형 강조를 읽고, 못 읽으면 「복용주의를 건드리지 않는 서식」으로 넣는다

#### 6-1. 그림 파트를 시트 관계로 찾는다 — `drawing.drawing_part_for_first_sheet(parts) -> str | None`

입력은 1~4단계에서 `read_entries`가 낸 항목을 이름→바이트로 묶은 사전이다(압축을 다시 풀지 않는다). XML은 모두 `drawing.PARSER`로 읽는다.

1. `xl/_rels/workbook.xml.rels`에서 관계 목록을 읽는다.
2. `xl/workbook.xml`의 `sheets` 아래 **문서 순서 첫 `sheet`** 의 `r:id`를 관계에서 찾아, 종류가 worksheet인 대상 파트 경로를 얻는다
   (가져오기가 값을 읽는 `wb.worksheets[0]`과 같은 시트. 첫 항목이 차트 시트면 다음 worksheet).
3. 그 시트 파트의 `<drawing r:id>`를 읽고, 시트 관계 파트(`xl/worksheets/_rels/<시트 파일 이름>.rels`)에서 그 대상 경로를 얻는다.
4. 대상 경로는 관계 파트가 속한 폴더 기준 상대 경로로 풀고(`posixpath.normpath`, `/`로 시작하면 꾸러미 뿌리 기준), 꾸러미에 없는 이름·
   꾸러미 밖으로 나가는 이름(`..`이 남음)은 없는 것으로 본다.

어느 단계에서든 파트·관계가 없거나 파싱에 실패하면 `None`이다(예외를 올리지 않는다). 발행(`export`)의 고정 경로 `DRAWING_PART`는
바꾸지 않는다 — 발행은 앱이 가진 서식만 여는 쪽이라 이 문서의 범위가 아니다.

#### 6-2. 강조 판정 — `drawing.run_emphasized(run) -> bool`

발행의 강조 쓰기(`export._patch_drawing_xml`)와 같은 모듈 쪽에 읽기 규칙을 둔다. 런(`a:r`)의 `a:rPr`가 다음 중 하나면 강조다(합집합, 007-N1).

1. `b`가 `1` 또는 `true`.
2. `u`가 있고 `none`이 아님.
3. `a:solidFill`의 첫 자식 색이 검정이 아님 — `srgbClr`는 `val`(대소문자 무시)이 `000000`이 아니면, `sysClr`는 `val="windowText"` 또는
   `lastClr="000000"`이 아니면, `schemeClr`·`prstClr` 등 그 밖의 색 요소는 비검정. `rPr`·`solidFill`이 없으면 색으로는 강조가 아니다.

도형 하나는 **런 하나라도** 강조면 강조다.

#### 6-3. 읽기 — `importformula.read_cautions(parts) -> CautionRead`

- 도형 순회는 `drawing.iter_shapes`를 그대로 쓴다 — 도형 글자(런을 이은 NFC 글자)를 라벨과 **정확 일치**로 짚는다. 발행이 짚는 규칙과
  같다(앞뒤 공백을 자르지 않음). 라벨→키는 `sheetmap.CAUTION_ITEMS`에서 `{textnorm.nfc(label): key}`로 만든다(정본은 그 목록 하나).
- 대상은 **복용주의 9개뿐**이다. 참고 3개(응급·택배·CALL)는 내 서식에 칸이 없으므로 짚지도 세지도 않는다. 라벨에 맞지 않는 도형은 무시한다.
- 결과 `CautionRead(state, keys, problem)`:

| `state` | 조건(위에서부터 처음 맞는 것) | `keys` | 저장 |
|---|---|---|---|
| `unknown`·`problem="no_drawing"` | 6-1이 `None`, 또는 도형 XML 파싱 실패 | `()` | `caution_kept=1`, `caution_tags=''` |
| `unknown`·`problem="label_missing"` | 9개 라벨 중 하나라도 도형을 못 찾음 | `()` | 같음 |
| `unknown`·`problem="duplicate_label"` | 같은 라벨 도형이 둘 이상 | `()` | 같음 |
| `unknown`·`problem="all_emphasized"` | 9개가 모두 강조(서식 기본 모양으로 본다) | `()` | 같음 |
| `read` | 그 밖에 강조가 하나 이상 | 강조된 키(`CAUTION_ITEMS` 순서) | `caution_kept=0`, 키 문자열 |
| `none` | 그 밖에 강조 0개 | `()` | `caution_kept=0`, `''`(얹을 때 전부 해제) |

- 일부만 읽힌 결과로 넣지 않는다 — 하나라도 못 짚으면 파일 전체가 `unknown`이다(「강조 없음」과 「못 찾음」을 섞지 않는다).
- 읽기는 판정에 영향이 없다(3-2). 미리보기와 가져오기가 같은 함수로 읽는다.

#### 6-4. 화면에 싣는 것

결과 칸 `caution`에 상태를 싣고, `unknown`이면 `caution_note`에 서버 문장을 싣는다. 문장은
「복용주의를 읽지 못했습니다(<사유>) — 이 서식은 얹을 때 복용주의를 건드리지 않습니다.」이고 사유는 `no_drawing` 「복용주의 도형 없음」,
`label_missing` 「복용주의 도형 글자가 서식과 다름」, `duplicate_label` 「같은 복용주의 도형이 둘 이상」, `all_emphasized` 「복용주의 9개가
모두 강조됨」이다. 화면은 이 문장을 그대로 보인다(화면에 판정 규칙을 두지 않는다). `read`·`none`이면 `caution_note`는 `None`이다.

#### 6-5. 내 서식의 표현 — 칸 하나 더하기(스키마 판 4)

- **마이그레이션.** `db.py`에 `Migration(4, _v4_caution_kept)`:
  `ALTER TABLE user_formula ADD COLUMN caution_kept INTEGER NOT NULL DEFAULT 0 CHECK (caution_kept IN (0, 1))`.
  `schema.sql`의 `user_formula`에 같은 글자로 칸을 더하고 `PRAGMA user_version = 4;`, `SCHEMA_VERSION = 4`. 기존 행은 `0` — 지금 동작 그대로다.
- **뜻.** `caution_kept=1` = 「얹을 때 복용주의를 건드리지 않음」. 이때 `caution_tags`는 언제나 `''`이다(`save`가 지킨다 — `caution_kept`가
  참이면 `caution_tags` 입력을 버린다). `caution_tags`의 기존 뜻(`''` = 전부 해제)은 바꾸지 않는다.
- **저장.** `userformula.Draft`에 `caution_kept: bool = False`. HTTP `FormulaDraftIn`·확장 `_draft`는 이 칸을 받지 않으므로 언제나 `False`다 —
  화면·확장으로 덮어쓰면 사람이 정한 복용주의 값으로 바뀐다(의도된 동작).
  - *개정(ADR-009 결정 8-3, 2026-11-28)*: 「언제나 `False`」는 **요청 입력**에 대한 문장이다. 찾기 결과 줄 창구(`POST /api/formula/user/from-prescription`)는
    이 칸을 입력으로 받지 않지만, 가져온 뒤 다시 저장하지 않은 처방을 옮길 때 서버가 장부 사실로 참을 넣는다 — HTTP 창구에서 참인 서식이 생기는 길은 그 하나다.
- **지문.** `userformula.fingerprint`는 `SELECT *`라 새 칸이 저절로 든다. `caution_kept`가 바뀌면 지문이 바뀐다. 판 4로 올라갈 때 모든 기존
  지문이 한 번 바뀐다 — 옛 지문으로 덮으려는 확장은 `NameTaken`으로 새 지문을 받는다(ADR-004의 기존 동작).
- **얹기.** `userformula.applied`: `caution_tags = None if row["caution_kept"] else caution_keys(row["caution_tags"] or "")`. 화면 얹기 계약
  (`null` = 건드리지 않음)·`draft.ts`의 `??`·`routes_rx.applied_out`은 기본 서식이 이미 지나는 길이라 고치지 않는다. 비교 탭의 내 서식 읽기도
  같은 `Applied`를 지난다.
- **확장 창구.** `FormulaFull` 끝에 `cautions_kept: bool = False`를 더한다(기본값 있는 칸 — 기존 생성 호출은 그대로). `cautions`는
  `tuple[str, ...]` 그대로이고 `cautions_kept`가 참이면 `()`이다. `_full`이 행에서 채운다. 확장 서식 얹기의 복용주의 불변(ADR-004 결정 11)은
  이 칸과 무관하다.
- **판 대조.** `extension._Formulas._open`의 판 대조는 그대로 — 판 4 DB를 앱이 만들기 전 MCP 입구는 「앱을 한 번 켜 주세요」로 거절한다.
- **화면 표시 칸.** 이 문서는 가져오기 결과의 `caution_note`만 정한다. 서식 찾기 후보·내 서식 목록에 표시를 달지는 007-N3이 정한다
  (달면 `FormulaCandidate`에 `caution_kept` 칸 하나를 더한다 — 「확정하지 않은 것」).

---

### 7. 샘플 템플릿 — 서식도 같은 템플릿 하나

- 서식 파일은 저장된 샘플 템플릿(`import_template` 한 행)의 칸 위치·이름표를 그대로 쓴다. 서식 전용 템플릿·항목을 더하지 않고
  `TEMPLATE_VERSION`·`FIELD_LABELS`·`FieldKey`·화면 `FIELDS`는 바뀌지 않는다. 그래서 `form_mismatch`(서식 일치)도 같은 이름표로 본다.
- 템플릿이 없으면 `/check`·`/commit`·`/overwrite`는 지금처럼 409다. 템플릿을 저장하면 `forget_checks`가 서식 판정·덮어쓰기 선택·대상·
  `formula_names`까지 비운다(3-4·4-4).
- 환자 칸(`date`·`chart_no`·`name`)은 템플릿 검증상 필수로 남는다 — 서식 갈래는 그 칸을 **읽기만 해서** 있음 여부를 정한다(4-3).
- 복용주의는 템플릿 칸이 아니라 도형이라 템플릿과 무관하다(6절). 도형 글자는 앱 서식의 라벨(`sheetmap`)과 같아야 읽힌다.

---

### 8. 로그 — 서식 이름도 파일 이름처럼 남기지 않는다

- 서식 처방명·파일 이름·약재 이름·도형 글자를 로그 문구·예외 메시지에 싣지 않는다. 예외는 `type(exc).__name__`만 남긴다(ADR-003 9절과 같음).
- 서식 저장 묶음은 개수만: `logger.info("서식 가져오기 (saved=%d replaced=%d skipped=%d)", …)`. 파일 하나의 건너뜀·복용주의 못 읽음은
  남기지 않는다(사용자 자료의 문제이지 앱 오류가 아니다).
- `userformula.save`는 로그를 남기지 않는다(덮어쓰기 번호 로그는 확장 창구 `extension._Formulas.save`에만 있다). 가져오기의 덮어쓰기는 위 묶음 로그의
  `replaced` 개수로만 남는다 — 이름·번호를 더 싣지 않는다.
- `/overwrite`·`kind` 질의 인자는 이름·경로를 담지 않는다. `formula_name` 결과 칸은 응답에만 실리고 접속 로그는 꺼져 있다.

---

### 9. 환자 갈래 동작 불변 — 무엇으로 보장하는가

- **구조.** 환자 판정 `importing.classify`·`read_record`·`rules.validate_imported`·`prescriptions.insert_imported`·`patients` 호출은 고치지 않는다.
  `Source.kind`의 기본값이 `patient`라 지금 `Source`를 만드는 자리는 모두 환자 갈래다. 바뀌는 환자 쪽 코드는 `open_sheet` 떼어 내기(동작 같음),
  `open_workbook`이 검사한 항목 목록을 돌려주게 바뀌는 것(호출처는 가져오기 판정과 샘플 열기 `routes_import`의 샘플 읽기 둘 — 샘플 쪽은 목록을 버린다),
  `commit`이 받은 번호를 갈래로 나누는 첫 줄, `next_round`의 서식 규칙(서식 파일이 없으면 동작 같음)뿐이다.
- **응답.** 환자 결과의 기존 칸 값은 같고, 새 칸은 모두 기본값이다. 기존 사유 코드 12개의 뜻·문구는 그대로다.
- **시험(007-N4가 쓴다).**
  1. 기존 가져오기·다리·라우트 시험이 고치지 않고(응답 전체 비교라면 새 칸 기본값만 더해) 통과한다. 다리 공개 메서드 넷 단언도 그대로 통과한다.
  2. `서식` 폴더가 없는 폴더를 넣으면 모든 `Source.kind`가 `patient`이고 결과가 이 판 이전과 같다.
  3. 환자 파일과 서식 파일을 섞은 세션의 환자 결과(상태·사유·문구·새 환자 여부)가 같은 환자 파일만 넣은 세션의 결과와 같다.
  4. `서식` 폴더 안의 환자 처방전(날짜·차트번호·이름이 찬 파일)은 처방·환자 행을 하나도 만들지 않고 `patient_info=True`인 서식 결과가 된다.
  5. 같은 요청에 두 갈래가 섞이고 환자 묶음이 실패하면 서식이 하나도 저장되지 않는다(5-3).
  6. 서식 파일이 없는 세션에서 `next_round("check")`·`next_round("commit")`이 고르는 번호와 순서가 이 판 이전과 같다.
- **E2E.** 기존 가져오기 E2E가 그대로 통과한다. 서식 갈래 E2E는 007-N5가 더한다.

---

## Consequences

### Positive

- 서식 폴더를 정한 대로 둔 사용자는 폴더 하나만 고르면 환자 처방과 서식이 한 번에 들어간다. 안내를 안 읽은 사용자도 따로 고르기로 같은 결과를 얻는다.
- 서식 검증이 내 서식 저장 검증 하나다 — 화면 「내 서식 저장」·확장 창구·가져오기가 같은 문장으로 막고, 막는 규칙이 갈라지지 않는다.
- 덮어쓰기는 사람이 고른 파일을 미리보기 때 본 판에만 한다(지문 대조). 그 사이 바뀐 서식을 조용히 덮지 않는다.
- 「복용주의를 건드리지 않음」이 기본 서식과 같은 얹기 계약(`null`)으로 표현돼 화면·비교 탭이 고칠 곳이 없다.
- 환자 갈래는 판정·트랜잭션 코드가 그대로이고 시험이 그 불변을 직접 단언한다.

### Negative

- **스키마 판 4.** 업데이트 직후 앱을 한 번 켜기 전까지 MCP 입구가 거절하고, 모든 내 서식의 지문이 한 번 바뀐다(옛 지문으로 덮으려던 확장은 한 번 더 확인해야 한다).
- **한 요청이 둘로 커밋된다.** 환자 묶음과 서식 저장이 같은 트랜잭션이 아니다 — 서식 저장 중 앱이 꺼지면 같은 요청의 환자 처방은 들어갔고
  서식은 일부만 들어간 상태가 남는다. 다시 가져오면 들어간 서식은 `name_taken`이 되어 사람이 다시 봐야 한다.
- **보수적 복용주의 읽기.** 9개 라벨 중 하나만 글자가 달라도, 9개를 모두 강조한 진짜 서식도 `unknown`이 된다 — 읽을 수 있는 정보를 버리는 쪽으로 틀린다.
- 화면·확장으로 그 서식을 덮어쓰면 「건드리지 않음」 표시가 사라진다(사람이 정한 값으로 바뀐다 — 의도이지만 되돌릴 길은 백업뿐).
- 파일을 직접 고르거나 놓으면 디스크에서 `서식` 폴더 안에 있어도 환자 갈래다 — 안내(README·화면 한 줄)에 기댄다.
- 가져온 서식에는 묶음 표시가 없어 한꺼번에 되돌릴 수 없다(가져오기 직전 백업으로만 되돌린다).
- 엑셀 실물 저장본으로 강조 판정을 확인하지 못한 채 정한다(007-N6이 확인한다).
- 서식 미리보기를 끝까지 마치지 않고 가져오기를 누르면 서식은 들어가지 않고 보류된다(3-4) — 환자만 들어간 것을 보고 사람이 미리보기를 한 번 더 눌러야 한다.
- 확장(창구)으로 읽고 다시 저장한 서식은 「건드리지 않음」 표시를 잃고 `''`(얹을 때 전부 해제)이 된다 — 확장 초안이 그 칸을 받지 않기 때문이다(「미룬 방어」).

### Alternatives Considered

**복용주의 「모름」 표현(저장 형식 변경 — 되돌리기 어려움)**

| 대안 | 실패하는 방식 | 판정 |
|---|---|---|
| 새 칸 `caution_kept`(채택) | 칸 하나를 빼먹은 새 읽기 자리가 「전부 해제」로 얹는다 — 단 `applied` 한 곳이 얹기 값을 만들어 그런 자리가 생기기 어렵다 | 채택 |
| `caution_tags`를 NULL 허용으로 바꿔 NULL = 모름 | SQLite는 칸 제약을 바꾸려면 표를 다시 만들어야 한다. 기존 `row["caution_tags"] or ""`가 NULL을 조용히 `''`(전부 해제)로 접는다 — 바로 피하려던 사고다. 기본 서식과 NULL 뜻은 같아지지만 그 표와의 뜻 반대 주석을 깨고 지문 직렬화도 바뀐다 | 기각 |
| `caution_tags`에 표지 문자열(예: `?`) | `caution_keys`가 화이트리스트 밖 키를 버려 표지를 모르는 읽기 자리마다 `()` = 전부 해제가 된다. 마법 값이다 | 기각 |
| 표시 없이 `''`로 넣기 | 얹을 때마다 체크가 꺼진다 — 확정 전제가 이미 막았다 | 기각 |

**덮어쓰기 선택 API(화면과의 계약 — 되돌리기 어려움)**

| 대안 | 실패하는 방식 | 판정 |
|---|---|---|
| 세션에 선택을 두는 `POST /overwrite`(채택) | 세션이 사라지면(앱 종료) 선택도 사라진다 — 다시 미리보기하면 된다 | 채택 |
| `CommitIn`에 덮을 번호 목록을 싣기 | 가져오기는 5개씩 여러 요청으로 나뉜다 — 화면이 어느 번호를 어느 요청에 실을지 들고 다녀야 하고, 선택이 화면 상태에만 있어 다시 읽기(`GET /skipped`) 때 체크가 사라진다 | 기각 |
| 가져오기를 끝낸 뒤 「같은 이름 덮어쓰기」 두 번째 단계 | 한 번의 가져오기가 두 단계로 나뉘고, 두 번째 단계가 백업 없이 돌거나 백업을 한 번 더 뜬다. 지문을 미리보기 때가 아닌 그 단계 때 잡게 돼 사람이 본 판과 어긋날 수 있다 | 기각 |

**가져오기 구조(3개 이상 모듈)**

| 대안 | 실패하는 방식 | 판정 |
|---|---|---|
| 한 세션·한 목록에 갈래 칸(채택) | 결과 모양에 서식 전용 칸이 늘어 환자 결과에 기본값이 붙는다 | 채택 |
| 서식 전용 세션·화면을 따로 | 폴더 하나에 섞인 환자·서식을 자동 분류할 자리가 없다 — 폴더를 두 번 고르게 되고 확정 전제(자동 분류)를 못 지킨다 | 기각 |
| 판정 때 표시 이름으로 갈래를 정함 | 따로 고르기 입구는 경로·이름과 무관하게 서식으로 지정해야 해 그 지정을 실을 칸이 넣을 때 어차피 필요하다. 칸이 있으면 판정 때 다시 정할 까닭이 없다 | 기각 |

**되돌릴 수 있는 결정(두 대안만)**

- 다리: 열거값 둘 추가(채택) vs 메서드 추가 — 메서드는 「공개 메서드 넷」 계약과 시험을 깬다.
- 올리기: `kind` 질의 인자(채택) vs 새 경로 — 새 경로는 본문 읽기·413·409 규칙을 두 벌 둔다.
- 「환자 정보 있음」: 표시(채택, 확정 전제) vs 건너뜀 — 건너뜀이면 환자 칸이 남아 있는 서식(빈칸으로 지우지 않고 쓴 서식)을 못 넣는다.

---

## 확정하지 않은 것

- 화면 모양(007-N3): 서식 단추 줄 문구, 결과 목록에서 갈래 표시, 「같은 이름 있음」 묶음의 체크 상자, 「환자 정보 있음」·복용주의 못 읽음 표시 모양.
- 확장 창구 초안이 `caution_kept`를 싣는 길 — 비공개 확장 쪽이 요청할 때.
- 엑셀 실물 저장본·다른 프로그램이 다시 저장한 파일에서의 관계 구조·강조 판정 — 007-N6 결과로 6-1·6-2를 고친다.
- README 「서식 폴더」 안내 문구 — 007-N4.
- 윈도우 WebView2에서 폴더 드롭이 폴더 경로를 넘기는지(ADR-003이 미확인으로 남김) — 007-N6에서 확인한다. 안 넘기면 자동 분류는 「폴더 고르기」로만 되고,
  드롭 영역 안내 문구를 007-N3이 고친다.

---

## 미룬 방어

- 서식 전용 드롭 영역 — 되살릴 조건: 서식으로 넣으려고 놓은 파일이 환자 갈래로 들어갔다는 보고 1건.
- 파일 직접 고르기·드롭 때 디스크상 부모 폴더 이름 `서식` 검사 — 되살릴 조건: 위와 같은 보고 1건.
- 「환자 정보 있음」 파일을 기본 건너뛰기로 바꾸기 — 되살릴 조건: 환자 처방 파일이 서식으로 들어간 사례 1건(007-N6 포함).
- `all_emphasized` 판정에 참고 3개 도형을 강조 기준선으로 쓰기 — 되살릴 조건: 9개를 모두 강조한 실제 서식이 `unknown`으로 떨어진 사례.
- `mc:AlternateContent`의 Choice·Fallback 중복 도형 걸러내기 — 되살릴 조건: 실물 파일에서 `duplicate_label`이 나온 사례.
- 서식 기본 글자색(테마색) 대비 강조 판정 — 되살릴 조건: 테마색 기본 글자 서식이 `all_emphasized`나 오탐으로 읽힌 사례.
- `user_formula` 가져오기 묶음 칸과 묶음 되돌리기 — 되살릴 조건: 가져온 서식을 한꺼번에 지워 달라는 요청.
- 덮어쓰기 체크 개수가 많을 때 확인 대화 — 되살릴 조건: 잘못 덮어써 백업으로 되돌린 사례.
- 확장 초안에 `cautions_kept`를 받아 왕복 저장에서 「건드리지 않음」을 지키기 — 되살릴 조건: 확장으로 다시 저장한 서식이 표시를 잃은 사례 1건, 또는 비공개 확장이 `FormulaFull.cautions_kept`를 읽기 시작함.
- 환자 묶음과 서식 저장의 부분 반영(Negative 둘째) 정리 장치 — 되살릴 조건: 같은 요청 안에서 서식 일부만 들어간 상태가 실제로 관측됨.

---

## Status

Accepted — ADR-003 개정: 입구(3절)에 서식 갈래 분류·`choose_import` 열거값 둘·올리기 `kind` 질의 인자, 판정(4-5)에 서식 갈래 사유 코드 8개,
API(7절)에 `/overwrite`와 결과·개수 칸 추가, 결과 계약(7-1 「처방명을 싣지 않는다」)에 서식 결과만 처방명을 싣는 예외, 차례(`next_round`)의 서식 먼저·서식 보류 규칙 —
환자 갈래의 판정 순서·트랜잭션은 그대로다. ADR-004 개정: `userformula` 검증 사유 코드(`Blocked.codes`),
`user_formula.caution_kept`(스키마 판 4)와 `FormulaFull.cautions_kept`.

## Date

2026-11-27 (개정 1 2026-11-27: 007-N3 화면 결정 — 덮어쓰기 전체 선택 `all`, `GET /formula-flags`, 서식 찾기 딱지 `caution_kept`)
