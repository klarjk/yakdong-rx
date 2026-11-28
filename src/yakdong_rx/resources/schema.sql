-- yakdong-rx 스키마 v5 (공개 배포판). v1 → v2는 `app_setting.name_format` 한 칸이다.
-- v2 → v3은 차트번호 앞 0 정리 · `prescription.import_batch` · `import_template` 표다(ADR-003 §2).
-- v3 → v4는 `user_formula.caution_kept` 한 칸(ADR-007 6-5), v4 → v5는 `builtin_formula_state` 표다(ADR-008 2-2).
--
-- 테이블 13개다. 새 DB는 이 파일 하나로 **완전한 모양을 한 번에** 만든다 —
-- 컬럼을 나중에 붙이는 `ALTER TABLE` 목록이 없다. 이미 쓰던 사용자의 DB에 컬럼이
-- 늘어나는 경우는 `db.MIGRATIONS`가 맡고, 이 파일은 그때도 손대지 않는다.
--
-- 그래서 인덱스도 전부 여기 있다. 원본은 일부 인덱스를 파이썬 쪽 `ALTER TABLE` 뒤로
-- 미뤘는데, 그 이유(인덱스가 참조하는 컬럼이 아직 없을 수 있다)가 여기서는 성립하지 않는다.

PRAGMA foreign_keys = ON;

-- 환자 마스터. 키는 **차트번호 단독**이고 이름은 속성이다.
-- 이름을 키의 일부로 두면 번호를 맞게 치고 이름을 잘못 친 순간 조용히 새 행이 생겨
-- 한 번호에 두 사람이 앉는다. 이름 불일치는 키가 아니라 화면 경고로 다룬다.
--
-- 생년월일·성별·연락처를 두지 않는다(요청받지 않았고 개인정보 표면만 늘린다).
-- 삭제 표시 컬럼도 두지 않는다 — 환자 삭제 기능이 이번 범위에 없고, 처방이 FK로
-- 매달려 있어 물리 삭제는 애초에 불가능하다.
CREATE TABLE IF NOT EXISTS patient (
    id         INTEGER PRIMARY KEY,
    -- **숫자로만 된 번호는 앞의 0을 뺀 값이 정본이다.** `0123`과 `123`은 같은 차트번호이고,
    -- 앞 0 제거는 `textnorm.chart_no` 한 곳에서만 한다(ADR-003 §1). 정리(v3) 때 같은 번호가 된
    -- 환자는 합치지 않아 앞 0이 남은 행이 있을 수 있다(정리 대기).
    --
    -- ⚠ **타입 이름을 일부러 적지 않았다. `TEXT`를 도로 붙이면 아래 CHECK가 죽는다.**
    -- 선언 타입에 `TEXT`가 들어가면 그 컬럼은 TEXT 친화성을 갖고, SQLite는 CHECK를
    -- 평가하기 **전에** 들어온 정수를 문자열로 바꿔 넣는다 — 그래서 `typeof(...)='text'`가
    -- 언제나 참이 되어 아무것도 막지 못한다(실측 확인). 타입 이름이 없으면 친화성이
    -- 없어 값이 들어온 타입 그대로 남고, 그때 비로소 이 CHECK가 파이썬이 `int`·`float`로
    -- 바인딩하는 경로를 그 자리에서 실패시킨다.
    --
    -- 이 CHECK가 **못 막는 것**도 적어 둔다: 문자열인 채로 앞의 0이 벗겨지는 경로
    -- (`str(int(v))`·`lstrip("0")`)는 결과가 TEXT라 그대로 통과한다. 그 벗기기가
    -- `textnorm.chart_no` 밖에서 일어나지 않게 지키는 것은 코드의 계약이다.
    chart_no   NOT NULL UNIQUE CHECK(typeof(chart_no) = 'text'),
    name       TEXT NOT NULL,
    created_at TEXT,   -- ISO8601
    updated_at TEXT    -- ISO8601
);

-- 처방 장부. **물리 삭제를 두지 않는다** — 삭제는 `deleted_at` 묘비와
-- `prescription_deletion` 장부로만 한다.
CREATE TABLE IF NOT EXISTS prescription (
    id              INTEGER PRIMARY KEY,
    -- 마스터 참조. NOT NULL이라 마스터 행 없이 처방을 저장할 방법이 애초에 없다 —
    -- 이것이 "차트번호 조회 0건이면 등록 확인 단계를 지난다"를 떠받치는 구조다.
    patient_id      INTEGER NOT NULL REFERENCES patient(id),
    -- 비정규화 유지다. 발행한 종이에 찍힌 이름이 그 처방의 사실이므로, 발행·화면은
    -- 마스터가 아니라 이 두 칸을 읽는다. 개명 뒤 옛 처방을 열면 두 값이 어긋나고
    -- **그것이 의도다**(화면은 표시만 하고 자동 갱신하지 않는다).
    patient_no      TEXT NOT NULL,
    patient_name    TEXT NOT NULL,
    date            TEXT NOT NULL,
    formula_name    TEXT,
    formula_source  TEXT,              -- 처방의 출전(G2:I2)
    chub_count      REAL,
    dose_cc         REAL,
    po_count        INTEGER,
    don_to_gram     REAL,              -- 환산 1돈. 처방마다 저장된다(설정은 새 처방의 기본값일 뿐)
    total_herb_g    REAL,              -- 약재총량
    total_liquid_cc REAL,              -- 총물량 첫 줄
    -- 총물량 둘째 줄. 원본에는 이 칸이 없어 발행 때 그 자리에서 다시 계산했는데,
    -- 계수를 설정으로 뺀 뒤에는 그 비대칭이 "저장된 처방을 열어 발행하기만 해도 둘째
    -- 줄만 조용히 바뀐다"로 터진다. 두 줄을 대칭으로 두고 발행에서 계산을 없앤다.
    total_liquid2_cc REAL,
    -- 총물량 두 줄을 **함께** 지배하는 출처 하나. 줄별로 두면 화면에 없는 상태
    -- (첫 줄 자동 + 둘째 줄 수동)를 DB가 표현할 수 있게 되고, 발행이 그 상태를 만나면
    -- 무엇을 해야 하는지 아무도 정하지 않았다.
    total_liquid_source TEXT NOT NULL DEFAULT 'auto'
        CHECK(total_liquid_source IN ('auto', 'manual')),
    -- 약종 슬롯 1~5. 원본은 영문 키 문자열이었으나 공개판의 약종은 사용자가 채우는
    -- 5칸이라 이름이 바뀔 수 있다 — 이름을 저장하면 설정에서 약종명을 고친 순간
    -- 과거 저장분이 끊긴다. 슬롯 번호는 안 바뀐다.
    medicine_kind_slot INTEGER CHECK(medicine_kind_slot BETWEEN 1 AND 5),
    reference       TEXT,              -- 상단 '참고' 입력란
    etc_caution     TEXT,              -- 우측 '기타주의'
    memo            TEXT,              -- 우측 '메모'
    -- 태그 2종은 화면 항목의 **영문 키**를 쉼표로 이어 저장한다. 한글 문구를 키로 쓰면
    -- 문구 교정 한 번에 과거 저장분이 끊긴다.
    caution_tags    TEXT,
    reference_tags  TEXT,
    -- 결제 칸이 넷인 것이 의도다 — 금액·대체 문자열·결제일·결제수단은 서로 다른 칸이다.
    -- `payment_amount`가 TEXT가 아니라 REAL인 이유: 금액은 숫자다. TEXT로 두면 표시용
    -- "200,000"과 저장값 200000이 같은 칸에 섞이는 경로가 구조적으로 남는다. 숫자로
    -- 읽히지 않는 원문(`건보`·`자보` 등)은 `payment_text`가 받는다.
    payment_amount  REAL,
    payment_text    TEXT,
    payment_date    TEXT,              -- ISO8601 날짜
    payment_method  TEXT CHECK(payment_method IN ('cash', 'card')),
    exported_file   TEXT,              -- 발행 xlsx 경로. 유일성은 아래 부분 유니크 인덱스가 맡는다
    revision        INTEGER NOT NULL DEFAULT 1,   -- 재저장마다 +1
    created_at      TEXT,              -- ISO8601
    updated_at      TEXT,              -- ISO8601
    deleted_at      TEXT,              -- 묘비. NULL=살아있음
    -- 가져온 묶음 번호(v3). NULL = 앱에서 쓴 처방. 출처와 묶음을 이 칸 하나가 함께 말한다(ADR-003 §2).
    -- 재저장 UPDATE의 칸 목록에 없어 다시 저장해도 남는다.
    import_batch    TEXT
);

-- 샘플 템플릿(v3). **한 행만 존재한다**(갈아 끼움). 행이 없으면 템플릿 없음.
-- 본문은 칸 좌표와 이름표 글자뿐이다 — 샘플의 환자 정보 칸을 담지 않는다(ADR-003 §5-1).
CREATE TABLE IF NOT EXISTS import_template (
    id       INTEGER PRIMARY KEY CHECK(id = 1),
    body     TEXT NOT NULL,   -- JSON(판 번호 있음)
    saved_at TEXT NOT NULL    -- ISO8601
);

-- 삭제·복구 조작 이력 (append-only).
-- 복구가 `deleted_at = NULL` 한 줄이면 "한때 삭제됐었다"가 DB 어디에도 남지 않는다.
-- 외래키를 걸지 않는 것은 의도다 — 수동 정리 절차가 참조 제약에 막히지 않게 한다.
CREATE TABLE IF NOT EXISTS prescription_deletion (
    id              INTEGER PRIMARY KEY,
    prescription_id INTEGER NOT NULL,
    action          TEXT NOT NULL,     -- 'delete' | 'restore'
    acted_at        TEXT NOT NULL      -- ISO8601
);

CREATE TABLE IF NOT EXISTS prescription_item (
    id              INTEGER PRIMARY KEY,
    prescription_id INTEGER NOT NULL REFERENCES prescription(id) ON DELETE CASCADE,
    item_no         INTEGER NOT NULL,
    herb_name       TEXT NOT NULL,
    processing      TEXT,
    don             REAL,
    gram            REAL,
    note            TEXT
);

-- 저장·삭제 직전 스냅샷 (append-only).
CREATE TABLE IF NOT EXISTS prescription_history (
    id              INTEGER PRIMARY KEY,
    prescription_id INTEGER NOT NULL,
    revision        INTEGER NOT NULL,
    schema_version  INTEGER NOT NULL,  -- 스냅샷 포맷 버전
    snapshot_json   TEXT NOT NULL,
    saved_at        TEXT NOT NULL,
    UNIQUE(prescription_id, revision)
);

-- 기본 탑재 처방 서식. `user_formula`와 **합치지 않는다** — 이름의 정본 규칙이 다르고,
-- 한 테이블에 두면 한쪽만 고쳐지는 날이 온다.
-- 원본에 있던 `source_file`·`source_mtime`·`imported_at`이 **없다**: 파일이 정본이던
-- 개념이고, 공개판에는 그 파일을 훑는 경로가 없다.
CREATE TABLE IF NOT EXISTS formula_template (
    id              INTEGER PRIMARY KEY,
    formula_name    TEXT NOT NULL,
    formula_source  TEXT,
    chub_count      REAL,
    dose_cc         REAL,
    po_count        INTEGER,
    total_herb_g    REAL,
    total_liquid_cc REAL,
    don_to_gram     REAL,
    -- 복용주의 3택이다. NULL=모름(화면을 건드리지 않는다) · ''=봤고 강조 없음(전부 해제)
    -- · 'coffee,...'=강조 있음. `user_formula.caution_tags`와 NULL의 뜻이 **정반대**라
    -- 두 테이블을 합치지 않는 근거의 하나다.
    caution_tags    TEXT
);

-- `prescription_item`과 달리 `note`(비고) 컬럼이 없다 — 처방전 화면에 비고 칸 자체가 없다.
CREATE TABLE IF NOT EXISTS formula_template_item (
    id          INTEGER PRIMARY KEY,
    template_id INTEGER NOT NULL REFERENCES formula_template(id) ON DELETE CASCADE,
    item_no     INTEGER NOT NULL,
    herb_name   TEXT NOT NULL,
    processing  TEXT,
    don         REAL,
    gram        REAL
);

-- 기본 서식 적재 상태. 한 행만 있다. fingerprint = 지금 formula_template에 실린 자료 파일 묶음의 지문,
-- '' = 아무것도 싣지 않았다. builtinformula.sync만 쓴다.
CREATE TABLE IF NOT EXISTS builtin_formula_state (
    id          INTEGER PRIMARY KEY CHECK(id = 1),
    fingerprint TEXT NOT NULL
);

-- 사용자가 처방전 화면에서 직접 저장하는 처방 서식.
-- 환자 식별정보 칸이 **없다** — 서식은 환자 기록이 아니고, 컬럼이 없으므로 이 테이블로
-- 환자 정보가 새어 들어갈 통로 자체가 없다.
CREATE TABLE IF NOT EXISTS user_formula (
    id             INTEGER PRIMARY KEY,
    -- NFC 정규화 후 저장한다 — 아래 UNIQUE는 바이트 비교라, 입력기가 흘린 분해형(NFD)을
    -- 그대로 넣으면 눈에 같은 이름이 두 행이 되고 덮어쓰기가 조용히 실패한다.
    -- 저장과 조회가 **같은 정규화 함수**를 지나야 한다.
    formula_name   TEXT NOT NULL,
    formula_source TEXT,
    chub_count     REAL,
    dose_cc        REAL,
    po_count       INTEGER,
    -- 환산 1돈. **기본값 리터럴을 박지 않는다** — 처방마다 다를 수 있고, 폼에 값이 없으면
    -- NULL이다(그 경우 얹기가 화면의 현재 환산값을 그대로 둔다).
    don_to_gram    REAL,
    -- **빈 문자열이 "전부 해제"라는 값이다.** 그래서 NULL을 허용하지 않는다 — 얹을 때 이
    -- 값이 화면 체크 상태를 통째로 갈아끼우므로 "값 없음"이라는 제3의 상태가 있으면 그
    -- 자리에서 무엇을 해야 하는지가 정의되지 않는다.
    caution_tags   TEXT NOT NULL DEFAULT '',
    -- 1 = 얹을 때 복용주의를 건드리지 않는다(가져올 때 복용주의 도형을 못 읽은 서식, ADR-007 6-5).
    -- 이때 `caution_tags`는 언제나 ''이다. 판 4 마이그레이션(`db._v4_caution_kept`)과 같은 글자다.
    caution_kept   INTEGER NOT NULL DEFAULT 0 CHECK (caution_kept IN (0, 1)),
    -- 같은 이름의 서식은 하나뿐이다("물어본 뒤 덮어쓴다"가 성립하는 근거).
    -- SQLite가 이 제약에 인덱스를 자동으로 붙이므로 검색용 인덱스를 따로 만들지 않는다.
    UNIQUE(formula_name)
);

CREATE TABLE IF NOT EXISTS user_formula_item (
    id         INTEGER PRIMARY KEY,
    formula_id INTEGER NOT NULL REFERENCES user_formula(id) ON DELETE CASCADE,
    item_no    INTEGER NOT NULL,   -- 저장 시점에 1부터 다시 매긴다(빈 줄은 싣지 않는다)
    herb_name  TEXT NOT NULL,
    processing TEXT,
    don        REAL,
    gram       REAL                -- 저장 시점의 서버 재계산분. 얹기 경로는 읽지 않는다
);

-- 앱 설정. **한 행만 존재한다.**
-- 전 항목 NOT NULL + DEFAULT다 — "값이 없으면 기본값" 분기 자체를 스키마로 없앤다.
-- **기본값은 여기에만 있다.** 파이썬 코드는 숫자·불리언 기본값 리터럴을 갖지 않는다.
-- 리터럴이 없으면 `값 or 기본값`을 쓸 재료 자체가 없고, 그것이 이 규칙의 실질이다.
CREATE TABLE IF NOT EXISTS app_setting (
    id               INTEGER PRIMARY KEY CHECK(id = 1),
    -- 환산 1돈. **`or`가 아니라 범위 검증으로 0을 막는다.** 응용 검증에 구멍이 나도
    -- DB가 막는지를 테스트가 확인한다 — 0으로 저장되면 그램이 전부 틀린 종이가 나간다.
    don_to_gram      REAL    NOT NULL DEFAULT 4.0 CHECK(don_to_gram > 0),
    liquid1_coef     REAL    NOT NULL DEFAULT 1.35,
    liquid1_const    REAL    NOT NULL DEFAULT 800,
    liquid2_coef     REAL    NOT NULL DEFAULT 2,
    liquid2_const    REAL    NOT NULL DEFAULT 300,
    liquid2_enabled  INTEGER NOT NULL DEFAULT 1 CHECK(liquid2_enabled IN (0, 1)),
    auto_calc_default INTEGER NOT NULL DEFAULT 1 CHECK(auto_calc_default IN (0, 1)),
    payment_print    INTEGER NOT NULL DEFAULT 1 CHECK(payment_print IN (0, 1)),
    mono_print       INTEGER NOT NULL DEFAULT 0 CHECK(mono_print IN (0, 1)),
    -- 경로 2종만 NULL 허용이다 — 스키마 DEFAULT에 절대경로를 심을 수 없기 때문이다.
    -- **NULL은 "앱이 정한 기본 경로를 쓴다"는 뜻**이고 읽는 자리는 `is None`만 쓴다.
    -- 빈 문자열은 저장 시점에 거절한다(빈 값·0을 삼키는 함정이 경로에는 없다).
    export_dir       TEXT,
    template_path    TEXT,
    -- 발행 파일 이름 형식(v2). 자리표시는 `{날짜}`·`{차트번호}`·`{이름}` 셋이다(`publish.file_stem`).
    -- 이 기본값은 `db.MIGRATIONS`의 v2 단계에도 같은 글자로 있다 — 한쪽을 고치면 다른 쪽도 고친다.
    name_format      TEXT    NOT NULL DEFAULT '{날짜}_{차트번호}_{이름}'
);

-- 약종 슬롯 5행. 행을 지우거나 만들지 않고 **값만 고친다.**
-- 이름이 빈 슬롯은 화면 약종 목록에 나타나지 않지만, 읽는 함수는 5행을 그대로 돌려주고
-- 거르는 것은 부르는 쪽 몫이다.
CREATE TABLE IF NOT EXISTS medicine_kind (
    slot           INTEGER PRIMARY KEY CHECK(slot BETWEEN 1 AND 5),
    name           TEXT    NOT NULL DEFAULT '',
    chub_count     REAL    NOT NULL DEFAULT 0,
    dose_cc        REAL    NOT NULL DEFAULT 0,
    po_count       INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_pres_patient    ON prescription(patient_no, patient_name);
-- 마스터 기준 이력 조회용. `idx_pres_patient`(비정규화 칸)와 쓰임이 다르다 —
-- 그쪽은 화면이 친 번호·이름으로 찾을 때, 이쪽은 확정된 환자의 처방을 모을 때다.
CREATE INDEX IF NOT EXISTS idx_pres_patient_id ON prescription(patient_id);
CREATE INDEX IF NOT EXISTS idx_pres_date       ON prescription(date);
CREATE INDEX IF NOT EXISTS idx_pres_formula    ON prescription(formula_name);
-- `WHERE exported_file IS NOT NULL`이 필수다: "발행된 행끼리만 유일"을 뜻한다.
-- 빼면 SQLite가 NULL을 서로 다른 값으로 보는 성질에 유일성 해석을 떠맡기게 되어
-- 의도가 코드에 남지 않는다.
CREATE UNIQUE INDEX IF NOT EXISTS idx_pres_exported ON prescription(exported_file)
    WHERE exported_file IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_item_herb ON prescription_item(herb_name);
CREATE INDEX IF NOT EXISTS idx_item_pres ON prescription_item(prescription_id);
-- 한 처방 안에서 약재 번호가 겹치지 않게 막는다. 겹치면 번호로 줄을 짚는 모든 경로가
-- 어느 줄의 값인지 판정할 수 없다.
CREATE UNIQUE INDEX IF NOT EXISTS idx_item_pres_no
    ON prescription_item(prescription_id, item_no);
CREATE INDEX IF NOT EXISTS idx_formula_template_name ON formula_template(formula_name);
CREATE INDEX IF NOT EXISTS idx_formula_item_template ON formula_template_item(template_id);
CREATE INDEX IF NOT EXISTS idx_user_formula_item     ON user_formula_item(formula_id);

-- 시드. `INSERT OR IGNORE`라 재적용이 멱등이다.
INSERT OR IGNORE INTO app_setting (id) VALUES (1);
INSERT OR IGNORE INTO medicine_kind (slot) VALUES (1), (2), (3), (4), (5);
INSERT OR IGNORE INTO builtin_formula_state (id, fingerprint) VALUES (1, '');

PRAGMA user_version = 5;
