"""처방 비교 시험 — compare.py 순수 함수 + 비교 창구 + 약재만 얹기 경로. ADR-005 결정 2·3·4-4.

가짜 값만 쓴다. 흉내 확장의 아이디·문구도 가짜다.
"""
from __future__ import annotations

import logging
import threading
import time
import unicodedata
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from yakdong_rx import app as app_module
from yakdong_rx import compare, db, exthost, routes_formula, routes_rx
from yakdong_rx import extension as ext
from yakdong_rx.compare import Herb

TOKEN = "test-token-0123456789"
AUTH = {"x-yakdong-token": TOKEN, "sec-fetch-site": "same-origin"}
GONE_FORMULA = "그 서식을 찾지 못했습니다 — 다시 찾아 담아 주세요"
GONE_PRESCRIPTION = "그 처방이 지워져 불러오지 못했습니다"


def H(no, name, don="", gram=""):
    return Herb(no=no, herb_name=name, don=don, gram=gram)


# ── 순수 함수: herbs · display_number · don_mark ─────────────────────────────────


def test_herbs_skips_blank_names_but_keeps_original_numbers_and_grams():
    found = compare.herbs([("황기", "3"), ("  ", "1"), ("감초", None)], ["12", "0", None])

    assert [(h.no, h.herb_name, h.don, h.gram) for h in found] == [(1, "황기", "3", "12"), (3, "감초", "", "")]


def test_herbs_matches_nfd_name_to_nfc_name():
    nfd = unicodedata.normalize("NFD", "감초")

    found = compare.herbs([(nfd, "1")], ["4"])

    assert found[0].herb_name == "감초"
    assert nfd != "감초"


def test_herbs_tolerates_grams_shorter_than_items():
    assert compare.herbs([("황기", "1")], [])[0].gram == ""


@pytest.mark.parametrize(
    "text, expected",
    [("1.50", "1.5"), ("3", "3"), ("", ""), ("적당량", "적당량")],
)
def test_display_number_formats_numbers_and_keeps_unreadable_text(text, expected):
    assert compare.display_number(text) == expected


@pytest.mark.parametrize(
    "base, other, expected",
    [
        ("1.50", "1.5", None),
        ("1", "2", compare.MORE),
        ("2", "1", compare.LESS),
        ("적당량", "적당량", None),
        ("적당량", "약간", compare.DIFF),
        ("1", "약간", compare.DIFF),
        ("약간", "1", compare.DIFF),
    ],
)
def test_don_mark_compares_by_number_when_both_read_else_by_text(base, other, expected):
    assert compare.don_mark(base, other) == expected


# ── 순수 함수: align ────────────────────────────────────────────────────────────


def test_align_marks_extra_more_less_and_counts_missing():
    draft = [H(1, "황기", "3"), H(2, "감초", "1"), H(3, "인삼", "2"), H(4, "당귀", "2")]
    col = [H(1, "황기", "3.0"), H(2, "감초", "2"), H(3, "인삼", "1"), H(4, "계피", "1")]

    result = compare.align(draft, [col])

    assert result.marks == [[None, compare.MORE, compare.LESS, compare.EXTRA]]
    assert result.counts[0] == compare.Counts(same=1, diff=2, extra=1, missing=1)


def test_align_does_not_join_synonyms():
    result = compare.align([H(1, "계피", "1")], [[H(1, "육계", "1")]])

    assert result.marks == [[compare.EXTRA]]
    assert result.counts[0].missing == 1
    assert [cells for cells, _ in result.rows] == [[1, None], [None, 1]]
    assert result.same_rows == 0


def test_align_pairs_duplicate_names_by_kth_occurrence():
    draft = [H(1, "황기", "1"), H(2, "황기", "2")]
    col = [H(1, "황기", "2"), H(2, "황기", "2"), H(3, "황기", "5")]

    result = compare.align(draft, [col])

    assert result.marks == [[compare.MORE, None, compare.EXTRA]]
    assert [cells for cells, _ in result.rows] == [[1, 1], [2, 2], [None, 3]]


def test_align_row_order_is_draft_first_then_new_herbs_by_column_then_position():
    draft = [H(1, "가", "1"), H(2, "나", "1")]
    col_a = [H(1, "다", "1"), H(2, "나", "1")]
    col_b = [H(1, "라", "1"), H(2, "다", "1"), H(3, "가", "1")]

    result = compare.align(draft, [col_a, col_b])

    assert [cells for cells, _ in result.rows] == [
        [1, None, 3],  # 가
        [2, 2, None],  # 나
        [None, 1, 2],  # 다
        [None, None, 1],  # 라
    ]


def test_align_all_same_needs_every_visible_column_to_have_the_herb_with_equal_don():
    draft = [H(1, "황기", "3"), H(2, "감초", "1"), H(3, "인삼", "1")]
    a = [H(1, "황기", "3.0"), H(2, "감초", "2"), H(3, "인삼", "1")]
    b = [H(1, "황기", "3"), H(2, "감초", "1")]

    result = compare.align(draft, [a, b])

    assert [same for _, same in result.rows] == [True, False, False]
    assert result.same_rows == 1


def test_align_single_column_alone_is_never_all_same():
    result = compare.align(None, [[H(1, "황기", "3")]])

    assert result.rows == [([None, 1], False)]
    assert result.same_rows == 0


def test_align_without_draft_gives_no_marks_and_no_counts():
    result = compare.align(None, [[H(1, "황기", "1")], None])

    assert result.marks == [[None], []]
    assert result.counts == [None, None]


def test_align_unreadable_column_adds_no_rows_and_stays_empty():
    result = compare.align([H(1, "황기", "1")], [None, [H(1, "황기", "1")]])

    assert result.marks == [[], [None]]
    assert result.counts[0] is None
    assert result.rows == [([1, None, 1], True)]


# ── 도구 ────────────────────────────────────────────────────────────────────────


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "rx.db"


@pytest.fixture
def make_client(tmp_path: Path, boot_settings, db_path: Path):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    boot_settings({"db_path": str(db_path), "backup_dir": str(backup_dir)})
    clients: list[TestClient] = []

    def make(*extensions) -> TestClient:
        application = app_module.create_app(web_dir=None, extensions=list(extensions))
        application.state.api_token = TOKEN
        client = TestClient(application, base_url="http://127.0.0.1")
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


def _sample(get, *, ext_id="fakeext", label="예시출처", search=None) -> ext.Extension:
    source = ext.FormulaSource(label=label, search=search or (lambda q, n: []), get=get)
    return ext.Extension(id=ext_id, title="예시 확장", api_version=ext.API_VERSION, formula_source=source)


def _formula(*herbs, name="가짜탕", **kw) -> ext.SourceFormula:
    return ext.SourceFormula(
        name=name, items=[ext.SourceHerb(h[0], h[1] if len(h) > 2 else "", h[-1]) for h in herbs], **kw
    )


def _register(client, chart_no="90210", name="홍길동") -> int:
    res = client.post("/api/patients", json={"chart_no": chart_no, "name": name}, headers=AUTH)
    assert res.status_code == 201, res.text
    return res.json()["id"]


def _draft(*items, **over) -> dict:
    body = {
        "pres_date": "2026.1.5",
        "chub_count": "2",
        "dose_cc": "100",
        "po_count": "3",
        "don_to_gram": "4",
        "items": [{"herb_name": n, "processing": "", "don": d} for n, d in items],
        "liquid": {"liquid_source": "auto"},
    }
    body.update(over)
    return body


def _save_rx(client, patient_id, *items, name="가짜탕", **over) -> int:
    draft = _draft(*items, formula_name=name, formula_source="가짜출전", **over)
    res = client.post("/api/prescription", json={"patient_id": patient_id, "draft": draft}, headers=AUTH)
    assert res.status_code == 200, res.text
    return res.json()["prescription"]["id"]


def _delete_rx(client, patient_id, rx_id) -> None:
    res = client.post(f"/api/prescription/{rx_id}/delete", json={"patient_id": patient_id}, headers=AUTH)
    assert res.status_code == 200, res.text


def _save_user(client, name, *items) -> int:
    body = {
        "formula": {
            "formula_name": name,
            "items": [{"herb_name": n, "processing": "", "don": d} for n, d in items],
        },
        "overwrite": False,
    }
    assert client.post("/api/formula/user", json=body, headers=AUTH).status_code == 200
    found = client.get("/api/formula/search", params={"q": name}, headers=AUTH).json()["candidates"]
    return next(c["id"] for c in found if c["origin"] == "user")


def _compare(client, picks, draft=None, patient_id=None):
    return client.post(
        "/api/prescription/compare", json={"draft": draft, "patient_id": patient_id, "picks": picks}, headers=AUTH
    )


def _ext_pick(ref="r1", ext_id="fakeext") -> dict:
    return {"kind": "ext", "ext_id": ext_id, "ref": ref}


def _counts(db_path) -> tuple:
    with db.connect(db_path) as conn:
        rows = tuple(
            conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("prescription", "prescription_item", "patient", "user_formula", "formula_template")
        )
        revisions = conn.execute("SELECT COALESCE(SUM(revision), 0) FROM prescription").fetchone()[0]
        return (*rows, revisions)


# ── 비교 창구: 줄 맞춤·표시 ─────────────────────────────────────────────────────


def test_compare_aligns_same_name_synonym_nfd_and_hides_processing(make_client):
    nfd = unicodedata.normalize("NFD", "감초")
    found = ext.SourceFormula(
        name="가짜탕",
        items=[
            ext.SourceHerb("황기", "비밀법제", "3"),
            ext.SourceHerb(nfd, "", "1.50"),
            ext.SourceHerb("육계", "", "1"),
        ],
    )
    client = make_client(_sample(lambda ref: found))
    draft = _draft(("황기", "3"), ("감초", "1.5"), ("계피", "1"))

    res = _compare(client, [_ext_pick()], draft=draft)

    assert res.status_code == 200, res.text
    body = res.json()
    column = body["columns"][0]
    assert [(i["herb_name"], i["don"], i["mark"]) for i in column["items"]] == [
        ("황기", "3", None),
        ("감초", "1.5", None),  # NFD도 같은 줄, "1.50"="1.5"
        ("육계", "1", "extra"),  # 계피와 육계는 다른 줄
    ]
    assert column["counts"] == {"same": 2, "diff": 0, "extra": 1, "missing": 1}
    assert column["summary"] == "같음 2 · 다름 0 · 더 있음 1 · 없음 1"
    assert "비밀법제" not in res.text
    assert "processing" not in res.text
    assert [r["cells"] for r in body["rows"]] == [[1, 1], [2, 2], [3, None], [None, 3]]


def test_compare_shows_don_without_display_rounding(make_client):
    # 돈은 사람이 친 값 그대로 견준다 — 0.75를 그램 표시처럼 0.8로 반올림하면 다른 용량으로 보인다
    found = _formula(("계피", "0.75"), ("감초", "1.50"))
    client = make_client(_sample(lambda ref: found))
    draft = _draft(("계피", "0.75"), ("감초", "0.125"))

    body = _compare(client, [_ext_pick()], draft=draft).json()

    assert [(i["herb_name"], i["don"]) for i in body["draft"]["items"]] == [("계피", "0.75"), ("감초", "0.125")]
    assert [(i["herb_name"], i["don"]) for i in body["columns"][0]["items"]] == [("계피", "0.75"), ("감초", "1.5")]


def test_compare_rows_cells_and_same_rows_follow_draft_order(make_client):
    found = _formula(("황기", "3"), ("감초", "2"), ("육계", "1"))
    client = make_client(_sample(lambda ref: found))
    draft = _draft(("황기", "3"), ("감초", "1"), ("계피", "1"))

    body = _compare(client, [_ext_pick()], draft=draft).json()

    assert [r["cells"] for r in body["rows"]] == [[1, 1], [2, 2], [3, None], [None, 3]]
    assert [r["all_same"] for r in body["rows"]] == [True, False, False, False]
    assert body["same_rows"] == 1
    assert body["columns"][0]["items"][1]["mark"] == "more"


def test_compare_unreadable_don_text_marks_diff(make_client):
    found = _formula(("황기", "약간"), ("감초", "적당량"))
    client = make_client(_sample(lambda ref: found))
    draft = _draft(("황기", "3"), ("감초", "적당량"))

    items = _compare(client, [_ext_pick()], draft=draft).json()["columns"][0]["items"]

    assert [i["mark"] for i in items] == ["diff", None]


def test_compare_pairs_duplicate_names_by_kth_occurrence(make_client):
    found = _formula(("황기", "2"), ("황기", "2"), ("황기", "5"))
    client = make_client(_sample(lambda ref: found))
    draft = _draft(("황기", "1"), ("황기", "2"))

    body = _compare(client, [_ext_pick()], draft=draft).json()

    assert [i["mark"] for i in body["columns"][0]["items"]] == ["more", None, "extra"]
    assert [r["cells"] for r in body["rows"]] == [[1, 1], [2, 2], [None, 3]]


def test_compare_without_draft_or_with_only_blank_names_gives_no_draft_column_and_no_marks(make_client):
    found = _formula(("황기", "3"))
    client = make_client(_sample(lambda ref: found))

    for draft in (None, _draft(("", "3"), ("  ", "1"))):
        body = _compare(client, [_ext_pick()], draft=draft).json()

        assert body["draft"] is None
        column = body["columns"][0]
        assert column["summary"] is None and column["counts"] is None
        assert [i["mark"] for i in column["items"]] == [None]
        assert body["rows"][0]["cells"] == [None, 1]
        assert body["same_rows"] == 0


def test_compare_draft_column_summary_and_title_fallback(make_client):
    client = make_client()

    body = _compare(client, [], draft=_draft(("황기", "3"), ("감초", "1"))).json()

    assert body["draft"]["summary"] == "약재 2종 · 2첩"
    assert body["draft"]["title"] == "이름 없는 처방"
    assert body["draft"]["badge"] == "작성 중 · 기준"
    assert all(i["mark"] is None for i in body["draft"]["items"])
    assert body["columns"] == [] and body["rows"][0]["cells"] == [1]


def test_compare_blank_name_lines_are_not_counted_and_keep_original_numbers(make_client):
    found = _formula(("황기", "3"))
    client = make_client(_sample(lambda ref: found))
    draft = _draft(("", "1"), ("황기", "3"))

    body = _compare(client, [_ext_pick()], draft=draft).json()

    assert [i["no"] for i in body["draft"]["items"]] == [2]
    assert body["draft"]["herb_count"] == "1"
    assert body["rows"][0]["cells"] == [2, 1]


# ── 비교 창구: 그램·읽기 길 ──────────────────────────────────────────────────────


def test_compare_ext_column_grams_use_draft_chub_and_conversion(make_client):
    found = _formula(("황기", "1"))
    client = make_client(_sample(lambda ref: found))

    column = _compare(client, [_ext_pick()], draft=_draft(("황기", "1"), chub_count="2", don_to_gram="4")).json()[
        "columns"
    ][0]

    assert column["chub_count"] == "2"
    assert column["items"][0]["gram"] == "8"  # 1돈 × 4g × 2첩
    assert column["total_herb_g"] == "8"


def test_compare_ext_column_without_draft_has_empty_chub_and_setting_conversion(make_client):
    found = _formula(("황기", "1"))
    client = make_client(_sample(lambda ref: found))

    column = _compare(client, [_ext_pick()]).json()["columns"][0]

    assert column["chub_count"] == ""
    assert column["status"] == "ok" and column["apply_as"] is None and column["apply_note"] is None


def test_compare_user_and_template_columns_read_like_apply(make_client, db_path):
    client = make_client()
    user_id = _save_user(client, "가짜내서식", ("황기", "3"), ("감초", "1"))
    with db.connect(db_path) as conn:
        conn.execute("INSERT INTO formula_template (id, formula_name, chub_count, don_to_gram) VALUES (5, '가짜기본', 7, 3.75)")
        conn.commit()

    body = _compare(client, [{"kind": "user", "id": user_id}, {"kind": "template", "id": 5}]).json()

    user_col, template_col = body["columns"]
    assert (user_col["title"], user_col["badge"]) == ("가짜내서식", "내 서식")
    assert [(i["herb_name"], i["don"]) for i in user_col["items"]] == [("황기", "3"), ("감초", "1")]
    assert (template_col["title"], template_col["badge"]) == ("가짜기본", "기본 서식")
    assert template_col["chub_count"] == "7"  # 그 칸의 값이 있으면 그 값


def test_compare_gone_for_missing_numbers_and_deleted_prescription(make_client):
    client = make_client()
    pid = _register(client)
    rx = _save_rx(client, pid, ("황기", "3"))
    _delete_rx(client, pid, rx)

    body = _compare(
        client,
        [{"kind": "user", "id": 999}, {"kind": "template", "id": 999}, {"kind": "prescription", "id": rx}],
    ).json()

    user, template, prescription = body["columns"]
    assert user == {"status": "unreadable", "reason": "gone", "message": GONE_FORMULA, "retry": False}
    assert template["reason"] == "gone" and template["message"] == GONE_FORMULA
    assert prescription == {"status": "unreadable", "reason": "gone", "message": GONE_PRESCRIPTION, "retry": False}
    assert body["rows"] == []


def test_compare_prescription_same_patient_is_copy_and_other_or_no_patient_is_formula(make_client):
    client = make_client()
    mine = _register(client, "90210", "홍길동")
    other = _register(client, "90211", "김철수")
    rx = _save_rx(client, mine, ("황기", "3"), ("감초", "1"), chub_count="5", don_to_gram="3")
    pick = [{"kind": "prescription", "id": rx}]
    draft = _draft(("황기", "3"), chub_count="2", don_to_gram="4")

    same = _compare(client, pick, draft=draft, patient_id=mine).json()["columns"][0]
    elsewhere = _compare(client, pick, draft=draft, patient_id=other).json()["columns"][0]
    nobody = _compare(client, pick, draft=draft, patient_id=None).json()["columns"][0]

    assert same["apply_as"] == "copy" and same["apply_note"] is None
    assert same["badge"] == "과거 처방 2026.1.5"
    assert same["chub_count"] == "5"  # 처방 자기 값 그대로
    assert same["items"][0]["gram"] == "45"  # 3돈 × 3g × 5첩 — 처방 자기 환산
    for column in (elsewhere, nobody):
        assert column["apply_as"] == "formula"
        assert column["apply_note"] == routes_rx.APPLY_NOTE_FORMULA
        assert column["chub_count"] == "2"  # 초안 첩수로 계산
        assert column["items"][0]["gram"] == "24"  # 3돈 × 4g × 2첩


def test_compare_response_never_carries_patient_name_or_chart_number(make_client):
    client = make_client()
    mine = _register(client, "90210", "홍길동")
    other = _register(client, "90211", "김철수")
    rx = _save_rx(client, mine, ("황기", "3"))

    for patient_id in (mine, other, None):
        res = _compare(client, [{"kind": "prescription", "id": rx}], patient_id=patient_id)

        assert "홍길동" not in res.text
        assert "90210" not in res.text


# ── 비교 창구: 확장 칸의 실패 ────────────────────────────────────────────────────


def _unavailable(column, reason, retry):
    assert column["status"] == "unreadable"
    assert (column["reason"], column["retry"]) == (reason, retry)


def test_compare_ext_get_slower_than_one_second_is_busy_and_other_columns_still_compare(make_client):
    release = threading.Event()

    def get(ref):
        release.wait(10)
        return _formula(("황기", "3"))

    client = make_client(_sample(get))
    user_id = _save_user(client, "가짜내서식", ("황기", "3"))
    try:
        started = time.monotonic()
        body = _compare(client, [_ext_pick(), {"kind": "user", "id": user_id}], draft=_draft(("황기", "3"))).json()
        elapsed = time.monotonic() - started
    finally:
        release.set()

    assert 0.9 < elapsed < 4
    busy, ok = body["columns"]
    _unavailable(busy, "busy", True)
    assert busy["message"] == "예시출처 서식을 지금 불러오지 못했습니다"
    assert ok["status"] == "ok" and ok["counts"]["same"] == 1
    assert [r["cells"] for r in body["rows"]] == [[1, None, 1]]  # 못 읽은 칸은 줄을 보태지 않는다


def test_compare_when_all_workers_are_busy_ext_column_is_busy_without_waiting(make_client, monkeypatch):
    monkeypatch.setattr(routes_formula, "SOURCE_SEARCH_TIMEOUT", 0.2)
    release = threading.Event()
    client = make_client(
        _sample(lambda ref: _formula(("황기", "1")), search=lambda q, n: release.wait(10) or [])
    )
    try:
        for _ in range(exthost.WORKERS):
            client.get("/api/formula/search", params={"q": "가짜"}, headers=AUTH)
        started = time.monotonic()
        column = _compare(client, [_ext_pick()]).json()["columns"][0]
        elapsed = time.monotonic() - started
    finally:
        release.set()

    _unavailable(column, "busy", True)
    assert elapsed < 0.9


def test_compare_ext_get_raising_is_busy_and_logs_kind_only(make_client, caplog):
    def get(ref):
        raise RuntimeError(f"비밀참조 {ref} 비밀처방")

    client = make_client(_sample(get))
    caplog.set_level(logging.DEBUG)

    column = _compare(client, [_ext_pick("비밀참조")]).json()["columns"][0]

    _unavailable(column, "busy", True)
    assert "formula_compare" in caplog.text
    assert "비밀참조" not in caplog.text
    assert "비밀처방" not in caplog.text


def test_compare_ext_not_ready_is_busy_without_logging(make_client, caplog):
    def get(ref):
        raise ext.FormulaSourceNotReady()

    client = make_client(_sample(get))
    caplog.set_level(logging.DEBUG)

    column = _compare(client, [_ext_pick()]).json()["columns"][0]

    _unavailable(column, "busy", True)
    assert "formula_compare" not in caplog.text


def test_compare_ext_none_and_unknown_extension_are_gone(make_client):
    client = make_client(_sample(lambda ref: None))

    known, unknown = _compare(client, [_ext_pick(), _ext_pick(ext_id="nosuchext")]).json()["columns"]

    for column in (known, unknown):
        _unavailable(column, "gone", False)
        assert column["message"] == GONE_FORMULA


def test_compare_ext_refused_by_rebuild_is_invalid_with_rebuild_message(make_client, caplog):
    client = make_client(_sample(lambda ref: ext.SourceFormula(name="비밀처방명", items=[])))
    caplog.set_level(logging.DEBUG)

    column = _compare(client, [_ext_pick()]).json()["columns"][0]

    _unavailable(column, "invalid", False)
    assert column["message"] == "확장 서식을 얹지 못했습니다 — 내용이 비어 있습니다"
    assert "비밀처방명" not in caplog.text


def test_compare_ext_get_is_called_again_on_every_request(make_client):
    calls = []

    def get(ref):
        calls.append(ref)
        return _formula(("황기", "1"), name=f"가짜탕{len(calls)}")

    client = make_client(_sample(get))

    titles = [_compare(client, [_ext_pick()]).json()["columns"][0]["title"] for _ in range(2)]

    assert titles == ["가짜탕1", "가짜탕2"]


# ── 비교 창구: 입력 문턱·읽기 전용 ───────────────────────────────────────────────


def test_compare_four_picks_is_422_and_three_is_fine(make_client):
    client = make_client()
    pick = {"kind": "user", "id": 999}

    assert _compare(client, [pick] * 4).status_code == 422
    three = _compare(client, [pick] * 3)
    assert three.status_code == 200 and len(three.json()["columns"]) == 3


def test_compare_leaves_database_untouched_and_logs_no_names(make_client, db_path, caplog):
    client = make_client(_sample(lambda ref: _formula(("비밀약재", "1"), name="비밀처방")))
    pid = _register(client)
    rx = _save_rx(client, pid, ("비밀약재", "3"), name="비밀처방")
    _save_user(client, "비밀내서식", ("비밀약재", "1"))
    before = _counts(db_path)
    caplog.set_level(logging.DEBUG)

    res = _compare(
        client,
        [_ext_pick("비밀ref"), {"kind": "prescription", "id": rx}],
        draft=_draft(("비밀약재", "1")),
        patient_id=pid,
    )

    assert res.status_code == 200
    assert _counts(db_path) == before
    for secret in ("비밀약재", "비밀처방", "비밀내서식", "비밀ref"):
        assert secret not in caplog.text


# ── 약재만 얹기 경로: GET /api/prescription/{id}/applied ─────────────────────────


def _applied(client, rx_id):
    return client.get(f"/api/prescription/{rx_id}/applied", headers=AUTH)


def test_applied_returns_name_source_and_herb_lines_only_with_null_numbers(make_client):
    client = make_client()
    pid = _register(client, "90210", "홍길동")
    rx = _save_rx(
        client, pid, ("황기", "3.75"), ("감초", "1"), memo="비밀메모", payment_amount="200000", payment_method="cash"
    )

    res = _applied(client, rx)

    assert res.status_code == 200, res.text
    body = res.json()
    assert body == {
        "formula_name": "가짜탕",
        "formula_source": "가짜출전",
        "chub_count": None,
        "dose_cc": None,
        "po_count": None,
        "don_to_gram": None,
        "caution_tags": None,
        "items": [
            {"herb_name": "황기", "processing": "", "don": "3.75"},
            {"herb_name": "감초", "processing": "", "don": "1"},
        ],
    }
    for leaked in ("비밀메모", "200000", "홍길동", "90210", "payment", "memo"):
        assert leaked not in res.text


def test_applied_is_404_for_deleted_or_missing_prescription(make_client):
    client = make_client()
    pid = _register(client)
    rx = _save_rx(client, pid, ("황기", "3"))
    _delete_rx(client, pid, rx)

    for number in (rx, 9999):
        res = _applied(client, number)

        assert res.status_code == 404
        assert res.json() == {"message": "그 처방을 찾지 못했습니다."}


def test_applied_drops_blank_name_lines_and_matches_compare_column_items(make_client, db_path):
    client = make_client()
    mine = _register(client, "90210", "홍길동")
    other = _register(client, "90211", "김철수")
    rx = _save_rx(client, mine, ("황기", "3"), ("감초", "1"))
    with db.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO prescription_item (prescription_id, item_no, herb_name, don) VALUES (?, 3, '  ', 2)", (rx,)
        )
        conn.commit()

    applied = _applied(client, rx).json()["items"]
    column = _compare(client, [{"kind": "prescription", "id": rx}], patient_id=other).json()["columns"][0]

    assert [i["herb_name"] for i in applied] == ["황기", "감초"]
    assert [(i["herb_name"], i["don"]) for i in applied] == [(i["herb_name"], i["don"]) for i in column["items"]]


def test_applied_leaves_database_untouched(make_client, db_path):
    client = make_client()
    pid = _register(client)
    rx = _save_rx(client, pid, ("황기", "3"))
    before = _counts(db_path)

    _applied(client, rx)
    _applied(client, 9999)

    assert _counts(db_path) == before
