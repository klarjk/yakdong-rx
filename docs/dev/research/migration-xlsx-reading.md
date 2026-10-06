---
title: 남이 만든 xlsx 저장 없이 읽기 조사 (002-N2)
status: done
created: 2026-10-06
project: yakdong-rx
tags: [research, dev-plan-002]
---

# 남이 만든 xlsx 저장 없이 읽기 (002-N2)

DEV_PLAN-002의 「샘플 템플릿」 읽기와 폴더 가져오기가 쓸 읽기 방법을 실측했다. 시험 파일은 전부
`처방전.xlsx`(처방전 서식) 사본이나 `export_prescription`이 만든 발행물에 가짜 값(`홍길동`·`0001`)만
넣어 만들었고, 저장소 밖과 실제 환자 파일은 보지 않았다. 환경: Python 3.12.14, openpyxl 3.1.5, lxml(설치됨),
expat 2.8.3. 시험 스크립트는 세션 작업 폴더에만 두었고 저장소 코드는 고치지 않았다.

## 결론 (먼저)

1. **openpyxl 읽기는 쓸 만하다.** `load_workbook(BytesIO, data_only=True)`(저장 안 함, 파일당 약 10ms)로 수식 캐시값·병합 범위·
   열 너비·행 높이가 다 나온다. 「openpyxl 저장 금지」는 쓰기에만 걸린다(읽기는 도형을 읽지도, 고치지도 않는다).
2. **차단은 이미 있는 부품으로 충분하다.** defusedxml은 설치돼 있지 않다(`ModuleNotFoundError`). openpyxl은 lxml이 있으면
   `fromstring`(workbook·styles 등)만 `resolve_entities=False` 파서로 읽고, **셀 데이터(시트·공유 문자열)는 표준 라이브러리
   `iterparse`(expat)** 로 읽는다. 실측에서 외부 개체 `file:///etc/hosts`는 어느 경로로도 풀리지 않았고(정의되지 않은 개체
   `ParseError`), 개체 폭탄은 expat·lxml 모두 증폭 한도로 거절했다. 그래도 `export._parse_part`와 같은 규칙(DOCTYPE 있으면
   거절)을 **openpyxl에 넘기기 전 사전 검사**로 두기를 권한다 — 엑셀이 만든 xlsx 파트에는 DOCTYPE이 없다.
3. **압축 해제 상한은 `export._read_template` 방식을 재사용하되, 그대로 부르지는 못한다.** 그 함수는 비공개이고 처방전 서식 전용
   메시지·`ExportRejected`를 던진다. openpyxl에는 자체 상한이 없다(60MB 가짜 파트가 있는 zip을 그대로 로드함).
   헤더에 거짓으로 줄여 적은 크기는 읽을 때 `BadZipFile`(CRC)로 잡힌다 — 선언 크기 합계 검사는 유효하다.
4. **함정 다섯.** ① 앱이 발행한 파일의 차트번호는 **숫자 셀·표시형식 General**이라 `0001`이 `1`로 와서 앞의 0을 파일에서 복원할
   수 없다. ② 처방전 서식은 **시트가 3개**(뒤 둘은 값이 없음)라 「시트 둘 이상이면 건너뜀」이 앱 자신의 발행물을 건너뛴다.
   ③ 날짜 셀은 `datetime`으로 오는데 기존 파서에 그대로 넣으면 `None`이다. ④ openpyxl로 다시 저장된 파일은 수식 캐시가 없어
   `data_only=True`에서 그램·총량이 `None`이다. ⑤ 열 너비 사전은 지정 없는 열을 13.0으로 만들어 낸다(실제 기본은 8.83).
5. **정규화는 기존 함수를 부르면 된다**(아래 6절 위치). 새 자체 정규화는 필요 없다. 다만 「값은 원본 그대로 저장(다시 계산하지 않음)」은
   `prescriptions.save`가 그램·총량을 다시 계산하는 구조와 부딪친다 — 002-N3 판단 거리(아래 「계획 변경 제안」은
   `docs/dev/plan/nodes/002-N2.md`).

## 1. openpyxl 읽기

시험 대상은 `처방전.xlsx`와 `export_prescription`이 만든 발행물(가짜 값).

| 항목 | 실측 | 비고 |
|------|------|------|
| 시트 수 | `wb.worksheets` → `Sheet1`·`Sheet2`·`Sheet3`(처방전 서식 자체가 3개) | 발행물도 3개. 값 있는 셀: 1번 99~111개, 2·3번 0개(2번은 서식만 있는 `C30:C103`) |
| 병합 범위 | `ws.merged_cells.ranges` — `C1:E1`·`G1:I1`·`B2:E2`·`G12:G14`·`H12:I14`·`G17:I22`·`A4:A34` 등 15개 | 값은 **왼쪽 위 셀에만** 있다. 나머지는 `MergedCell`이고 `.value`가 `None` — 읽을 때 병합 범위의 왼쪽 위로 보정해야 한다 |
| 수식 캐시값 | `data_only=True`: `F5`·`H28`·`H30`·`H31`에 숫자(예: 총량 75, 3600). `False`: 수식 문자열, `F5:F34`는 `ArrayFormula` 객체 | `False`로 읽으면 배열수식이 객체로 와 값 비교에 못 쓴다 — 항상 `True` |
| 캐시 없는 파일 | `openpyxl.load_workbook(x).save(y)`로 다시 쓴 파일을 `data_only=True`로 읽으면 `F5`·`H28`·`H30` 모두 `None` | 다른 프로그램(또는 openpyxl)이 저장한 파일은 캐시가 비었을 수 있다. 「읽히지 않음」으로 다루고 **계산해 채우지 않는다** |
| 열 너비 | `ws.column_dimensions[...]`에 `B`~`P` 일부만 있음(예: `C`=12.83, `E`=5.16). 시트 기본 `ws.sheet_format.defaultColWidth`=8.83 | **함정**: `column_dimensions["G"]`를 읽으면 기본 항목이 만들어져 `width==13.0`·`customWidth True`로 나온다. 키가 없는 열은 `sheet_format.defaultColWidth`를 써야 한다 |
| 열 범위 | `<col min=3 max=5>`는 `column_dimensions["C"]`(`min=3,max=5`) 하나로 온다 | 그릴 때 `min..max`로 펼쳐야 한다 |
| 행 높이 | `ws.row_dimensions[r].height`(예: 1~3행 22.5, 4~35행 18.75). 없으면 `ws.sheet_format.defaultRowHeight`(20.25) | 열 너비 글자수→픽셀은 대략 `폭×7+5`(화면 그리기용 근사) |
| 숨김 | `column_dimensions[...].hidden`·`row_dimensions[...].hidden`·`ws.sheet_state`로 읽힘 | 서식에는 숨김 열·행 없음 |
| 먼 서식 셀 | `XFD1048576`에만 서식이 있는 파일: `ws.dimensions == "A1:XFD1048576"`, `max_row`=1048576 | 로드는 0.00초지만 `iter_rows()`를 범위 없이 돌리면 100만 행을 돈다. **`max_row`·`dimensions`를 믿지 말고 읽을 칸 좌표를 직접 지정**한다 |
| 속도 | `data_only=True` 100회 1.03초 | 수백 파일 일괄도 문제 없음 |

`read_only=True`는 쓰지 않는다 — 병합 범위를 주지 않고 `dimensions`도 믿기 어렵다(칸 모양을 그리려면 병합이 필요).
도형(발행물의 강조 도형)은 openpyxl이 읽지 않고, 저장하지 않으므로 잃을 것도 없다. 도형 글자 대조가 필요하면
`drawing.py`의 파서를 쓴다(이번 조사 범위 밖).

## 2. 외부 개체 차단

- `import defusedxml` → `ModuleNotFoundError`. `pyproject.toml`에는 `openpyxl>=3.1.5,<3.2.0`·`lxml>=6.0.0,<7.0.0`이
  있고 defusedxml은 없다(`pyproject.toml` 26·28행 부근).
- openpyxl 3.1.5의 `openpyxl/xml/functions.py`: lxml이 있으면 `fromstring`이 `XMLParser(resolve_entities=False)`다.
  그러나 시트 데이터와 공유 문자열은 `iterparse`(= `xml.etree.ElementTree.iterparse`, defusedxml이 있을 때만 교체)로 읽는다.
  `openpyxl.LXML=True`, `openpyxl.DEFUSEDXML=False`가 실측값이다.
- 실측(가짜 xlsx에 DOCTYPE 주입):

| 시험 | 결과 |
|------|------|
| `sharedStrings.xml`에 `<!ENTITY xxe SYSTEM "file:///etc/hosts">`, 문자열에 `&xxe;` | `ParseError: undefined entity &xxe;` — 내용이 풀리지 않음, **파일 내용 유출 없음** |
| 같은 방식을 `sheet1.xml`의 인라인 문자열에 | 같은 `ParseError` |
| `workbook.xml`(lxml 경로)에 DOCTYPE | 통과, 개체 값 치환 없음(유출 없음) |
| 개체 폭탄(8단계, 전개 시 약 1GB) 공유 문자열·시트 | `ParseError: limit on input amplification factor ... breached`(expat 2.8.3) |
| 같은 폭탄을 `drawing.PARSER`(lxml)로 | `XMLSyntaxError: Maximum entity amplification factor exceeded` |
| 같은 외부 개체 파트를 `drawing.PARSER`로 | 파싱은 되고 `docinfo.doctype`이 참 — `export._parse_part`가 이것으로 거절한다 |

결론: 이 환경에서는 유출·폭탄 모두 막힌다. 다만 설치본이 번들하는 expat 판은 환경마다 다르다(증폭 한도는 expat 2.4.1부터). 그래서
**전제에 기대지 않는 사전 검사**를 권한다. zip의 모든 `.xml`·`.rels` 파트를 한 번 읽어 앞쪽에서 `<!DOCTYPE`·`<!ENTITY`를 찾으면
거절한다(`export._parse_part`의 「DOCTYPE 있으면 거절」과 같은 규칙, `export.py:424`). 이 검사는 아래 3절의 크기 상한 검사와 같은 한
번의 읽기에서 한다. defusedxml을 새 의존성으로 들일 필요는 없다(표준 `iterparse` 대체만 하고 lxml 경로는 이미 안전).

주의: 이 사전 검사는 **읽기 전 위협 모델의 실측 확인이 아니라 방어 규칙 권고**다. openpyxl이 외부 링크(`externalLinks`)나 `xl/media`를 따라가
네트워크를 여는 경로는 만나지 못했고(읽기만, 값 해석 안 함), 그 부분은 코드를 읽지 않았다 — ADR-003에서 필요하면 파트 이름 허용 목록(`xl/worksheets/*`·
`xl/sharedStrings.xml`·`xl/styles.xml`·`xl/workbook.xml` 등)으로 닫는 안을 검토한다.

## 3. 압축 해제 크기 상한

- 기존: `export.py:117` `_MAX_TEMPLATE_BYTES = 50 * 1024 * 1024`, `export.py:123` `_TEMPLATE_READ_ERRORS`(`OSError`·`BadZipFile`·`zlib.error`·
  `NotImplementedError`·`RuntimeError` — 마지막 둘이 암호화·미지원 압축), `export.py:531` `_read_template`(선언 크기 합계가 상한을 넘으면 거절,
  항목을 **한 번에 전부 메모리로** 읽음).
- 실측: 선언 63MB짜리 zip → `_read_template`이 `ExportRejected`(「처방전 서식 파일이 너무 큽니다」). 디스크에는 75KB. openpyxl 단독은 거절 없이 로드한다.
  헤더 크기를 1000으로 거짓 기재한 zip은 `zipfile`이 읽을 때 `BadZipFile: Bad CRC-32`로 잡는다(선언 크기가 실제 읽는 양의 상한).
- 재사용 방법(권고): `_read_template`은 서식 전용 문구·예외라 가져오기가 직접 부르지 않는다. 같은 구조(선언 합계 검사 → 한 번 읽기)를 가져오기 모듈에 두거나,
  상한 상수와 읽기 예외 묶음을 공용으로 올린다 — 002-N4의 결정. **읽은 바이트를 `io.BytesIO`로 openpyxl에 넘기면** 파일을 두 번 열지 않아 검사한 바이트와 파싱하는 바이트가
  같아진다(`BytesIO` 로드는 시험에서 정상).
- 폴더 일괄에서는 파일 하나의 상한과 별도로 파일 수·누적 읽기량 상한은 이번에 시험하지 않았다(이름만 출력하는 건너뜀 사유 목록은 화면에만 둔다는 계획과 무관).

## 4. 날짜 칸

`openpyxl`이 돌려주는 값과, 기존 `rules.parse_pres_date_input`(`rules.py:146`)에 넣었을 때의 결과(`str()`로 넣은 결과도 같았다).

| 셀 내용 | openpyxl 값 | 기존 파서 결과 |
|---------|-------------|----------------|
| 날짜 서식 + 일련번호 / `datetime` / 시각 포함 / `yyyy"년" m"월" d"일"` / `[$-412]yyyy-mm-dd` | `datetime(2024,3,5[,시각])`, `data_type 'd'`, `is_date` 참 | **`None`** — `datetime` 객체나 `str(datetime)`(`2024-03-05 00:00:00`)은 못 읽는다 |
| 일련번호, 서식 General (`45356`) | `int 45356`, `is_date` 거짓 | `None` |
| 일련번호, 서식 `0.00` | `int 45356` | `None` |
| 글자 `2024.3.5` · `2024-03-05` · ` 2024.03.05 ` · `2024.03.05<NBSP>` · 전각 숫자 `２０２４.３.５` | `str` | 읽힘 (`date(2024,3,5)`) |
| 글자 `24-03-05` | `str` | 읽힘 (두 자리 연도는 2000년대) |
| 글자 `20240305`, 숫자 `20240305`, 숫자 `240305` | `str`/`int` | 읽힘 (8자리·6자리) |
| 글자 `2024/3/5` | `str` | **`None`** — 슬래시 거절 |
| 글자 `2024. 3. 5.`(한국 엑셀 식 점+공백) · `2024.3.5 (화)` · `2024년 3월 5일` | `str` | `None` |
| 서식 `mm-dd`(연도 없음) | `datetime(1900,1,5)` | — `None`이지만 변환하면 **1900년**이 나온다 |
| 일련번호 60 | `datetime(1900,2,28)` | 엑셀의 1900-02-29 허구일. 의미 없는 값이라 무시 가능 |
| 범위 밖 일련번호(99999999) | `data_type 'e'`, 값 `'#VALUE!'`, `UserWarning` | — |
| 1904 날짜 체계 파일 | `wb.epoch == 1904-01-01`이고 `datetime`으로 올바로 옴 | — |

함정과 권고:

- **`datetime`을 `.date()`로 바꾼 뒤 `isoformat()`으로 넣는다.** `datetime`을 그대로 `str()`/`isoformat()`하면 `2024-03-05T00:00:00` 꼴이 되어 ISO 날짜가 아니다. 저장 경로의
  `_record`(`prescriptions.py:333`)와 `validate_for_save`(`rules.py:446`~)는 **문자열**을 받으므로 `date.isoformat()`(`2024-03-05`)으로 넘기면 같은 파서가 읽는다.
- 일련번호는 **셀 표시형식이 날짜일 때만** 날짜다(openpyxl이 `is_date`로 판정해 `datetime`을 줌). General 서식의 `45356`을 날짜로 짐작해 바꾸지 않는다(8자리 `20240305`와
  구분이 안 되는 자릿수 대역이 있다). 읽히지 않으면 필수 항목 「날짜」가 비었다는 건너뜀으로 둔다(성공 조건 4).
- 연도 없는 서식(`mm-dd`)은 1900년으로 읽혀 **미래 날짜 차단도 통과**한다(과거). 연도가 합리적 하한(예: 1990) 미만이면 읽히지 않음으로 다룬다.
- 슬래시 `2024/3/5`와 `2024. 3. 5.`·`2024년 3월 5일`은 현재 파서가 거절한다. 읽으려면 `rules.py`의 **공용 파서에** 형식을 더해야 한다(가져오기 전용 자체 정규화를 두면
  CLAUDE.md의 「읽기와 쓰기가 같은 정규화 함수」 규칙과 어긋난다). 이번 범위에서는 「읽지 못함」 사유로 두고 N6(실물 확인)에서 빈도를 보고 정할 것을 권한다.
- 미래 날짜는 `validate_for_save`가 막는다(`rules.py:455`) — 가져오기의 건너뜀 사유가 된다.
- 시각이 섞인 `datetime`은 시각을 버린다(날짜만 필요).

## 5. 숫자로 저장된 차트번호

| 셀 내용 | openpyxl | 복원 |
|---------|----------|------|
| 글자 `0001` | `str '0001'` | 그대로 |
| 숫자 1, 표시형식 `0000` | `int 1`, `number_format '0000'` | `0001`로 복원 가능(`0`만 n개인 형식이면 n자리로 0 채움) |
| 숫자 7, 표시형식 `00000` | `int 7` | `00007` |
| 숫자 7, 표시형식 `"No."0000` | `int 7` | 형식이 복잡 — 복원하지 않고 경고(또는 `0`만 센 단순 규칙만 지원) |
| 숫자 1, General / `@` / `#,##0` / `0.00` | `int 1` | **복원 불가** — 경고 |
| 숫자 123, 표시형식 `0000` | `int 123` | `0123` |
| 숫자 1.5 | `float 1.5` | 차트번호로 부적합 — 읽히지 않음 처리 권장 |
| 숫자 12345678901234567890 | `float 1.2345678901234567e+19` | 15자리 초과, 복원 불가 — 경고/거절 |
| 글자 `0001 ` | 뒤 공백 | `textnorm.clean`이 공백을 지움 |

- 결정적 사실: **앱이 만든 발행물의 `C1`(차트번호)은 숫자 셀이고 표시형식이 General이다** — `0001`이 `int 1`로 저장된다. `export._chart_value`(`export.py:191`)의 의도된 표시 손실이다(ADR-001 §2-2:
  DB의 차트번호는 이 변환을 지나지 않는다). 그러므로 앱 발행물을 다시 가져올 때 차트번호의 앞 0은 **파일에서 복원할 수 없다**.
  성공 조건 9의 「숫자로 저장돼 0이 사라졌을 수 있는 차트번호는 경고한다」는 앱 발행물 전부에 해당할 수 있다는 뜻이다. `1`과 `0001`은 다른 환자다(`textnorm.clean` 설명) —
  한쪽으로 합치지 않는다.
- 판별 규칙(권고): 셀 `data_type == 'n'`이면 숫자 저장이다. `isinstance(v, int)` 또는 `float`이고 `v.is_integer()`면 `str(int(v))` — **`str(1.0)`은 `1.0`이 되므로 `float`을 그대로 `str()` 하지 않는다.**
  `number_format`이 `^0+$`이면 그 길이로 `zfill`(복원, 경고는 생략 가능), 아니면 「숫자로 저장됨」 경고를 붙인다.
- 길이 상한: `patients.MAX_CHART_NO = 20`(`patients.py:23`), `MAX_NAME = 40`.

## 6. 파일 종류별 예외

`openpyxl.load_workbook(path, data_only=True)`에 넣었을 때. 확장자 검사가 먼저 돌고, 그 뒤 zip을 연다.

| 입력 | 예외 |
|------|------|
| `old.xls`(OLE2 머리) / 이름이 `.xls`인 진짜 xlsx | `openpyxl.utils.exceptions.InvalidFileException`(「old .xls file format」) — **확장자만 본다**. 진짜 xlsx를 `.xls`로 이름 붙이면 거절된다 |
| `.xlsb` / `.csv` | `InvalidFileException` |
| 암호 걸린 xlsx(OLE2 컨테이너, 시험은 OLE2 머리 바이트로 대용) | `zipfile.BadZipFile: File is not a zip file` — 「암호」와 「손상」을 구별하지 못한다 |
| `~$이름.xlsx`(엑셀 잠금 임시 파일) · 0바이트 · 평문 | `zipfile.BadZipFile` |
| zip이지만 xlsx 아님 | `KeyError: There is no item named '[Content_Types].xml'` |
| 없는 파일 | `FileNotFoundError` |
| 값 없는 시트 하나 | 예외 없음. `ws.dimensions == "A1:A1"`, `max_row == 1`, 값 0개 |
| 다시 저장된 비정상 차트시트(빈 차트시트를 가진 파일) | `AttributeError`(openpyxl 내부, 시험용 가짜 파일에서 발생) |

- openpyxl이 던지는 예외 종류가 제각각이므로(`InvalidFileException`·`BadZipFile`·`KeyError`·`AttributeError`·…) **파일 하나의 읽기 전체를 넓게 잡아** 「읽지 못함」 한 사유로 모으고,
  예외 메시지·파일명을 로그에 남기지 않는다(CLAUDE.md 「로그에 환자 이름·차트번호·처방 파일명」 — 종류와 위치만). 그 파일 하나의 실패가 폴더 전체를 멈추지 않게 한다.
- **이름 규칙으로 먼저 거른다**: `~$`로 시작하는 파일(엑셀 잠금 임시 파일)과 맥의 `._` 접두 파일은 열기 전에 건너뛴다(`BadZipFile`로 떨어지긴 하지만 사유를 「읽지 못함」이 아니라 「임시 파일」로 구분할 수 있다).
  `.xls`는 확장자로 사유를 가를 수 있다(「구형 .xls — 엑셀에서 .xlsx로 다시 저장」 안내).
- 암호 파일은 openpyxl 예외로는 손상과 구별되지 않는다. 구분하려면 OLE2 매직(`D0 CF 11 E0 A1 B1 1A E1`)을 먼저 읽는다 — 확장자가 `.xlsx`인데 매직이 OLE2이면 「암호 또는 구형 형식」(실제 암호 걸린 xlsx는 시험하지
  못했고 OLE2 머리 바이트로 대용했다).
- **빈 시트**는 예외가 아니다. 「필수 4항목이 비어 있음」 건너뜀으로 자연히 걸린다(성공 조건 4).
- 시트 수: 값이 있는 시트를 센다. 아래 계획 변경 제안 참조(처방전 서식 자체가 시트 3개).
- 숨김 시트·값 없는 탭: `ws.sheet_state`와 값 셀 수로 구별된다(시험: 값 있는 숨김 시트 1개 + 값 없는 탭 1개를 만들어 확인, `wb.active`는 첫 시트).

## 7. 기존 정규화·저장 검증 위치 (가져오기가 그대로 지나게 하려면)

| 일 | 부를 곳 | 위치 |
|----|---------|------|
| 글자 정규화(NFC + 앞뒤 공백) — 사람이 친 글자 전부 | `textnorm.clean` | `textnorm.py:39` (`textnorm.nfc`는 `:23`) |
| 처방일 해석(점·하이픈·ISO·축약 6/8자리) | `rules.parse_pres_date_input` (4자리 연도는 `parse_pres_date`에 위임) | `rules.py:146` (`parse_pres_date` `:109`) |
| 숫자 칸 읽기(빈·비숫자·무한대는 `None`) | `rules.parse_number` | `rules.py:82` |
| 결제금액·글자 분리 | `rules.parse_amount`·`rules.split_payment` | `rules.py:220`·`:264` |
| 저장 전 검증(날짜 미래·약재 0줄·길이 상한·같은 약재 경고) | `rules.validate_for_save` | `rules.py:426` |
| 편집 상태 하나를 만들어 검증+저장(정규화·계산·약재 정리·트랜잭션) | `prescriptions.save` (`_validate` `:251`, `_record` `:304`) | `prescriptions.py:395` |
| 편집 상태 자료형 | `prescriptions.Draft`·`DraftItem`(날짜·숫자 칸도 **문자열**) | `prescriptions.py:91`·`:84`(`_form_data` `:118`) |
| 차트번호 정규화·길이 검사(앞 0 보존) | `patients._checked`(등록·고치기가 지남) → `patients.register` | `patients.py:100`·`:117` |
| 차트번호로 찾기 + 이름 대조 → `FOUND`·`NAME_MISMATCH`·`NOT_FOUND` | `patients.lookup_by_chart_no` | `patients.py:76` |
| 자동 백업(가져오기 직전 한 번) | `backup.dated_backup` · `backup.make_backup` | `backup.py:272`·`:196` |
| zip·XML 읽기 상한·DOCTYPE 거절(참고) | `export._MAX_TEMPLATE_BYTES`·`_TEMPLATE_READ_ERRORS`·`_read_template`·`_parse_part` | `export.py:117`·`:123`·`:531`·`:424`; 파서 `drawing.PARSER` `drawing.py:36` |

사실 관계(002-N3가 정할 때 참고):

- `prescriptions.save`는 `Draft`(문자열 필드)를 받아 `rules.compute`로 그램·약재총량·총물량을 **다시 계산해 저장한다**(`_record`가 `computed.raw_grams`·`raw_total_herb_g`를 씀). 성공 조건 9의 「파일 원본
  그대로 저장(다시 계산하지 않음)」은 이 경로를 그대로 지나면 지켜지지 않는다. 총물량을 직접 입력(`LIQUID_MANUAL`)으로 넣는 길은 있지만 그램은 항상 계산이다. 「같은 저장 함수를 지난다」와
  「원본 그대로」 중 어느 쪽을 우선할지는 N3 결정이다(그램을 파일 값으로 받으려면 저장 함수에 입력을 더하는 변경이 필요 — 이 조사의 범위 밖이므로 제안만 한다).
- `_validate`는 환산 1돈 비어 있음·`약재 이름 없는 줄`·`약재 0줄`·미래 날짜를 **차단**한다 — 가져오기의 건너뜀 사유가 된다. 선택 항목 `환산 1돈`이 파일에 없는 경우(성공 조건상 선택)와 충돌한다.
- `validate_for_save`는 문자열을 받으므로 날짜는 `date.isoformat()`(또는 점 표기)으로, 숫자 칸은 `rules.parse_number`가 읽을 수 있는 문자열(셀 `int`/`float`은 `numfmt.format_exact`로 문자열화)로 넘긴다.

## 8. 권고 요약 (002-N3·N4)

1. 읽기: `zip 선언 크기 합계 → 모든 xml·rels 파트 DOCTYPE/ENTITY 검사 → BytesIO → load_workbook(data_only=True)`. 순서와 사유 문구는 ADR-003에서 정한다. `read_only` 금지.
2. 좌표는 샘플 템플릿의 칸 위치를 직접 읽는다. `dimensions`·`max_row`는 쓰지 않는다. 병합은 왼쪽 위로 보정한다.
3. 시트 판정: **값이 있는 시트**를 센다(처방전 서식의 빈 2·3번은 제외). 숨김 시트는 값이 있어도 따로 판단한다.
4. 날짜: `datetime`→`.date().isoformat()`, 글자는 `rules.parse_pres_date_input`. 연도 하한 검사. General 일련번호는 읽히지 않음.
5. 차트번호: 글자는 그대로 / 숫자는 `^0+$` 표시형식이면 zfill, 아니면 `str(int(v))`와 경고 / 소수·15자리 초과는 읽히지 않음. 앱 발행물은 항상 경고 대상이다.
6. 오류는 한 사유로 모은다(넓게 잡음, 값·파일명 로그 금지). `~$`·`._` 이름과 `.xls`·OLE2 매직은 열기 전에 사유를 가른다.
7. 열 너비·행 높이: 키가 없는 열·행은 `sheet_format` 기본값을 쓴다.

## 한계

- 실제 한의원이 쓰는 다른 프로그램(한컴 셀·LibreOffice·구글 시트)이 만든 xlsx는 표본이 없어 읽기를 시험하지 못했다(N6에서 원장님이 확인).
- 암호 걸린 진짜 xlsx(MS-OFFCRYPTO)는 만들 도구가 없어 OLE2 머리 바이트로 대용했다. 예외 종류(`BadZipFile`)는 같을 것으로 보이나 미실측.
- 외부 링크·이미지 파트의 네트워크 접근은 openpyxl 코드를 끝까지 읽지 않았다(읽기만 하고 값을 해석하지 않는 것으로 알려져 있음, 미검증).
- `.xls`를 진짜 BIFF 파일로 시험하지 못했다(확장자 검사가 먼저 걸려 실제 내용은 읽히지도 않는다는 사실만 확인).
