"""서식 출처 자리(서버) 시험 — 004-N3. ADR-004 결정 11-1~11-9.

흉내 확장만 쓴다. 아이디·문구는 명백한 가짜 값이다.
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
from yakdong_rx import db, exthost, formulary, routes_formula
from yakdong_rx import extension as ext

TOKEN = "test-token-0123456789"
AUTH = {"x-yakdong-token": TOKEN, "sec-fetch-site": "same-origin"}
NOT_FOUND_MSG = "서식을 찾지 못했습니다 — 다시 찾아 주세요"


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


def _no_list_resolve(ref: str):
    return ext.Gone()


def _sample(source: ext.FormulaSource | None, *, ext_id: str = "sample") -> ext.Extension:
    return ext.Extension(id=ext_id, title="예시 확장", api_version=ext.API_VERSION, formula_source=source)


def _source(search=None, get=None, label: str = "예시출처") -> ext.FormulaSource:
    return ext.FormulaSource(
        label=label,
        search=search or (lambda q, limit: []),
        get=get or (lambda ref: None),
    )


def _hits(count: int, **kw) -> list[ext.SourceHit]:
    return [ext.SourceHit(ref=f"ref{n}", name=f"가짜탕{n}", **kw) for n in range(1, count + 1)]


def _save_user(client: TestClient, name: str) -> None:
    body = {
        "formula": {
            "formula_name": name,
            "items": [{"herb_name": "가짜약", "processing": "", "don": "1"}],
        },
        "overwrite": False,
    }
    res = client.post("/api/formula/user", json=body, headers=AUTH)
    assert res.status_code == 200, res.text


def _insert_templates(db_path: Path, names: list[str]) -> None:
    with db.connect(db_path) as conn:
        for name in names:
            conn.execute("INSERT INTO formula_template (formula_name) VALUES (?)", (name,))
        conn.commit()


def _search(client: TestClient, q: str = "가짜") -> dict:
    res = client.get("/api/formula/search", params={"q": q}, headers=AUTH)
    assert res.status_code == 200, res.text
    return res.json()


def _origins(body: dict) -> list[str]:
    return [c["origin"] for c in body["candidates"]]


def _apply(client: TestClient, ref: str = "r1", memo: str = "", ext_id: str = "sample"):
    return client.post(f"/api/ext/{ext_id}/formula/apply", json={"ref": ref, "memo": memo}, headers=AUTH)


def _with_formula(found) -> ext.FormulaSource:
    return _source(get=lambda ref: found)


# ── 1. 확장 없는 앱 ─────────────────────────────────────────────────────────────


def test_search_without_extension_lists_user_then_template_with_template_cap_of_20_minus_user(
    make_client, db_path
):
    client = make_client()
    for n in range(3):
        _save_user(client, f"가짜내서식{n}")
    _insert_templates(db_path, [f"가짜기본{n:02d}" for n in range(25)])

    body = _search(client)

    origins = _origins(body)
    assert origins == ["user"] * 3 + ["template"] * 17
    assert body["unavailable"] == []
    assert all(
        set(c) == {"origin", "id", "formula_name", "formula_source", "caution_kept"} for c in body["candidates"]
    )


def test_slots_formula_source_is_null_without_extension(make_client):
    client = make_client()

    body = client.get("/api/ext/slots", headers=AUTH).json()

    assert body["formula_source"] is None


def test_apply_of_user_and_template_formula_keeps_existing_response_shape(make_client, db_path):
    client = make_client()
    _save_user(client, "가짜내서식")
    _insert_templates(db_path, ["가짜기본"])
    user_id = _search(client, "가짜내서식")["candidates"][0]["id"]
    template_id = _search(client, "가짜기본")["candidates"][0]["id"]

    user = client.get(f"/api/formula/user/{user_id}", headers=AUTH)
    template = client.get(f"/api/formula/template/{template_id}", headers=AUTH)

    keys = {"formula_name", "formula_source", "chub_count", "dose_cc", "po_count", "don_to_gram",
            "caution_tags", "items"}
    assert set(user.json()) == keys
    assert set(template.json()) == keys
    assert user.json()["items"] == [{"herb_name": "가짜약", "processing": "", "don": "1"}]
    assert "unfamiliar" not in user.json() and "unfamiliar" not in template.json()


def test_ext_tagged_openapi_paths_are_exactly_five_and_hold_no_extension_text(make_client):
    sample = _sample(_source(search=lambda q, n: _hits(1)), ext_id="fakeext")
    plain = make_client()
    with_ext = make_client(sample)

    def ext_routes(client) -> set[tuple[str, str]]:
        spec = client.app.openapi()
        return {
            (method.upper(), path)
            for path, ops in spec["paths"].items()
            for method, op in ops.items()
            if "ext" in op.get("tags", [])
        }

    expected = {
        ("GET", "/api/ext/slots"),
        ("GET", "/api/ext/{ext_id}/list"),
        ("POST", "/api/ext/{ext_id}/list/pick"),
        ("POST", "/api/ext/{ext_id}/actions/{action_id}/step"),
        ("POST", "/api/ext/{ext_id}/formula/apply"),
    }
    assert ext_routes(plain) == expected
    assert ext_routes(with_ext) == expected
    for client in (plain, with_ext):
        text = str(client.app.openapi())
        assert "fakeext" not in text
        assert "예시 확장" not in text
        assert "예시출처" not in text


# ── 2. 흉내 확장 — 배분·자르기·줄 모양 ─────────────────────────────────────────


def test_extension_rows_follow_user_and_template_with_sequential_ids_and_ext_fields(make_client, db_path):
    hits = [
        ext.SourceHit(ref="a1", name="가짜탕A", source="가짜출전", badge="별표"),
        ext.SourceHit(ref="a2", name="가짜탕B"),
    ]
    client = make_client(_sample(_source(search=lambda q, n: hits)))
    _save_user(client, "가짜내서식")
    _insert_templates(db_path, ["가짜기본"])

    body = _search(client)

    assert _origins(body) == ["user", "template", "ext", "ext"]
    first, second = body["candidates"][2:]
    assert first == {
        "origin": "ext", "id": 1, "formula_name": "가짜탕A", "formula_source": "가짜출전",
        "ext_id": "sample", "ref": "a1", "badge": "별표",
    }
    assert (second["id"], second["ref"], second["badge"], second["formula_source"]) == (2, "a2", "예시출처", None)
    assert body["unavailable"] == []


def test_source_registered_without_user_formulas_gives_template_cap_10_and_rest_to_extension(
    make_client, db_path
):
    client = make_client(_sample(_source(search=lambda q, n: _hits(20))))
    _insert_templates(db_path, [f"가짜기본{n:02d}" for n in range(15)])

    body = _search(client)

    assert _origins(body) == ["template"] * routes_formula.TEMPLATE_LIMIT_WITH_SOURCE + ["ext"] * 10
    assert [c["id"] for c in body["candidates"] if c["origin"] == "ext"] == list(range(1, 11))


def test_extension_share_is_zero_when_user_and_template_fill_all_20(make_client, db_path):
    client = make_client(_sample(_source(search=lambda q, n: _hits(5))))
    for n in range(10):
        _save_user(client, f"가짜내서식{n}")
    _insert_templates(db_path, [f"가짜기본{n:02d}" for n in range(15)])

    body = _search(client)

    assert _origins(body) == ["user"] * 10 + ["template"] * 10
    assert body["unavailable"] == []


def test_extension_is_always_asked_with_total_cap_20_and_normalized_query(make_client):
    seen: list[tuple[str, int]] = []

    def search(q, limit):
        seen.append((q, limit))
        return []

    client = make_client(_sample(_source(search=search)))
    _save_user(client, "가짜내서식")

    _search(client, unicodedata.normalize("NFD", "가짜내"))

    assert seen == [(formulary.normalize_query("가짜내"), 20)]


def test_blank_query_does_not_call_extension(make_client):
    calls: list[str] = []
    client = make_client(_sample(_source(search=lambda q, n: calls.append(q) or [])))

    body = _search(client, "   ")

    assert body == {"candidates": [], "unavailable": []}
    assert calls == []


# ── 3. 확장이 죽거나 느릴 때 ───────────────────────────────────────────────────


def _assert_user_kept_and_source_unavailable(client: TestClient) -> None:
    _save_user(client, "가짜내서식")
    body = _search(client)
    assert _origins(body) == ["user"]
    assert body["unavailable"] == ["예시출처"]


def test_search_slower_than_one_second_leaves_user_rows_and_marks_unavailable(make_client):
    release = threading.Event()

    def search(q, limit):
        release.wait(10)
        return _hits(3)

    client = make_client(_sample(_source(search=search)))
    try:
        started = time.monotonic()
        _assert_user_kept_and_source_unavailable(client)
        elapsed = time.monotonic() - started
    finally:
        release.set()

    assert 0.9 < elapsed < 4


def test_all_workers_busy_leaves_user_rows_and_marks_unavailable_without_waiting(make_client, monkeypatch):
    monkeypatch.setattr(routes_formula, "SOURCE_SEARCH_TIMEOUT", 0.2)
    release = threading.Event()
    client = make_client(_sample(_source(search=lambda q, n: release.wait(10) or _hits(1))))
    try:
        for _ in range(exthost.WORKERS):  # 일꾼 넷을 매단다
            assert _search(client)["unavailable"] == ["예시출처"]
        started = time.monotonic()
        _assert_user_kept_and_source_unavailable(client)
        elapsed = time.monotonic() - started
    finally:
        release.set()

    assert elapsed < 0.15 + 1  # 기다리지 않고 바로 돌려보낸다


def test_search_raising_leaves_user_rows_and_marks_unavailable(make_client):
    def search(q, limit):
        raise RuntimeError("boom")

    client = make_client(_sample(_source(search=search)))

    _assert_user_kept_and_source_unavailable(client)


def test_search_raising_not_ready_marks_unavailable_without_logging(make_client, caplog):
    def search(q, limit):
        raise ext.FormulaSourceNotReady()

    client = make_client(_sample(_source(search=search)))
    caplog.set_level(logging.DEBUG)

    _assert_user_kept_and_source_unavailable(client)

    assert "formula_search" not in caplog.text


@pytest.mark.parametrize("returned", [None, "가짜탕", {"a": 1}, 5])
def test_search_returning_non_sequence_is_treated_like_failure(make_client, returned):
    client = make_client(_sample(_source(search=lambda q, n: returned)))

    _assert_user_kept_and_source_unavailable(client)


# ── 4. 상한 넘는 확장 줄 ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "bad",
    [
        ext.SourceHit(ref="bad", name="가" * 81),
        ext.SourceHit(ref="", name="가짜탕빈참조"),
        ext.SourceHit(ref="r" * 65, name="가짜탕긴참조"),
        ext.SourceHit(ref="bad", name="가짜탕", source="가" * 81),
        ext.SourceHit(ref="bad", name="가짜탕", badge="가" * 13),
        "SourceHit 아님",
        {"ref": "x", "name": "y"},
    ],
)
def test_one_overlong_or_malformed_extension_row_is_dropped_and_others_stay(make_client, bad):
    good_a = ext.SourceHit(ref="ok1", name="가짜탕A")
    good_b = ext.SourceHit(ref="ok2", name="가짜탕B")
    client = make_client(_sample(_source(search=lambda q, n: [good_a, bad, good_b])))

    body = _search(client)

    assert [c["ref"] for c in body["candidates"]] == ["ok1", "ok2"]
    assert [c["id"] for c in body["candidates"]] == [1, 2]
    assert body["unavailable"] == []


def test_name_of_exactly_80_chars_is_kept(make_client):
    hit = ext.SourceHit(ref="edge", name="가" * 80)
    client = make_client(_sample(_source(search=lambda q, n: [hit])))

    body = _search(client, "가")

    assert [c["ref"] for c in body["candidates"]] == ["edge"]


# ── 5. 서식 출처 둘째 선언 ──────────────────────────────────────────────────────


def test_second_formula_source_is_dropped_as_partial_and_first_stays_in_slots(make_client):
    client = make_client(
        _sample(_source(label="첫출처"), ext_id="first"),
        _sample(_source(label="둘출처"), ext_id="second"),
    )

    body = client.get("/api/ext/slots", headers=AUTH).json()

    assert body["formula_source"] == {"ext_id": "first", "label": "첫출처"}
    status = {s["ext_id"]: s for s in body["status"]}
    assert status["first"]["state"] == "ok"
    assert status["second"]["state"] == "partial"
    assert "서식 출처" in status["second"]["message"]
    assert _apply(client, ext_id="second").status_code == 404


def test_formula_source_label_of_13_chars_is_dropped_but_12_is_accepted(make_client):
    bad = make_client(_sample(_source(label="가" * 13)))
    ok = make_client(_sample(_source(label="가" * 12)))

    bad_body = bad.get("/api/ext/slots", headers=AUTH).json()
    ok_body = ok.get("/api/ext/slots", headers=AUTH).json()

    assert bad_body["formula_source"] is None
    assert bad_body["status"][0]["state"] == "partial"
    assert ok_body["formula_source"] == {"ext_id": "sample", "label": "가" * 12}


def test_extension_without_source_declaration_gets_no_extension_rows(make_client):
    client = make_client(_sample(None))

    body = _search(client)

    assert body == {"candidates": [], "unavailable": []}


# ── 6. 얹기 ─────────────────────────────────────────────────────────────────────


def test_apply_rebuilds_formula_with_normalized_values_and_untouched_fields_null(make_client):
    nfd_herb = unicodedata.normalize("NFD", "가짜약재")
    found = ext.SourceFormula(
        name=unicodedata.normalize("NFD", "가짜탕"),
        source="가짜출전",
        items=[
            ext.SourceHerb(herb_name=nfd_herb, processing="가짜포제", don="1.50"),
            ext.SourceHerb(herb_name="가짜약둘", don="한줌"),
            ext.SourceHerb(herb_name="가짜약셋", don=""),
        ],
    )
    client = make_client(_sample(_with_formula(found)))

    res = _apply(client)

    assert res.status_code == 200, res.text
    body = res.json()
    formula = body["formula"]
    assert formula["formula_name"] == unicodedata.normalize("NFC", "가짜탕")
    assert formula["formula_source"] == "가짜출전"
    assert formula["items"] == [
        {"herb_name": "가짜약재", "processing": "가짜포제", "don": "1.5"},
        {"herb_name": "가짜약둘", "processing": "", "don": "한줌"},
        {"herb_name": "가짜약셋", "processing": "", "don": None},
    ]
    for key in ("chub_count", "dose_cc", "po_count", "don_to_gram", "caution_tags"):
        assert formula[key] is None
    assert body["memo"] is None


def test_apply_with_empty_source_gives_null_formula_source(make_client):
    found = ext.SourceFormula(name="가짜탕", items=[ext.SourceHerb(herb_name="가짜약", don="1")])
    client = make_client(_sample(_with_formula(found)))

    assert _apply(client).json()["formula"]["formula_source"] is None


def test_apply_refuses_when_merged_memo_exceeds_request_field_cap(make_client):
    # 합친 메모가 처방전 요청 칸 상한(1,000자)을 넘으면 다음 미리보기가 문장 없이 막히므로 얹지 않는다.
    note = "가" * 600
    found = ext.SourceFormula(name="가짜탕", items=[ext.SourceHerb(herb_name="가짜약")], memo_note=note)
    client = make_client(_sample(_with_formula(found)))

    over = _apply(client, memo="나" * 400)
    within = _apply(client, memo="나" * 399)

    assert over.status_code == 502
    assert over.json()["message"] == "확장 서식을 얹지 못했습니다 — 칸이 너무 깁니다"
    assert within.status_code == 200
    assert len(within.json()["memo"]) == 1000


def test_apply_does_not_substitute_herb_names(make_client):
    found = ext.SourceFormula(name="가짜탕", items=[ext.SourceHerb(herb_name="가짜이명", don="2")])
    client = make_client(_sample(_with_formula(found)))

    assert _apply(client).json()["formula"]["items"][0]["herb_name"] == "가짜이명"


def test_apply_unknown_ref_is_404_with_retry_message(make_client):
    client = make_client(_sample(_source(get=lambda ref: None)))

    res = _apply(client, ref="gone")

    assert res.status_code == 404
    assert res.json() == {"message": NOT_FOUND_MSG}


def test_apply_passes_ref_to_get_unchanged(make_client):
    seen: list[str] = []
    client = make_client(_sample(_source(get=lambda ref: seen.append(ref))))

    _apply(client, ref="abc-1")

    assert seen == ["abc-1"]


def test_apply_404_without_source_declaration_or_extension_and_never_names_extension(make_client):
    client = make_client(_sample(None))

    no_source = _apply(client)
    missing = _apply(client, ext_id="nothere")

    for res in (no_source, missing):
        assert res.status_code == 404
        assert "sample" not in res.text
        assert "nothere" not in res.text


def test_apply_404_when_no_extension_at_all(make_client):
    client = make_client()

    res = _apply(client)

    assert res.status_code == 404
    assert "sample" not in res.text


def test_apply_requires_token(make_client):
    client = make_client(_sample(_source()))

    res = client.post("/api/ext/sample/formula/apply", json={"ref": "r1", "memo": ""})

    assert res.status_code == 401


def test_apply_with_31_herbs_is_502_too_long(make_client):
    found = ext.SourceFormula(name="가짜탕", items=[ext.SourceHerb(herb_name="가짜약", don="1")] * 31)
    client = make_client(_sample(_with_formula(found)))

    res = _apply(client)

    assert res.status_code == 502
    assert "칸이 너무 깁니다" in res.json()["message"]


def test_apply_with_30_herbs_is_accepted(make_client):
    found = ext.SourceFormula(name="가짜탕", items=[ext.SourceHerb(herb_name="가짜약", don="1")] * 30)
    client = make_client(_sample(_with_formula(found)))

    res = _apply(client)

    assert res.status_code == 200
    assert len(res.json()["formula"]["items"]) == 30


@pytest.mark.parametrize(
    "found",
    [
        ext.SourceFormula(name="가" * 81, items=[ext.SourceHerb(herb_name="가짜약")]),
        ext.SourceFormula(name="가짜탕", source="가" * 81, items=[ext.SourceHerb(herb_name="가짜약")]),
        ext.SourceFormula(name="가짜탕", items=[ext.SourceHerb(herb_name="가" * 81)]),
        ext.SourceFormula(name="가짜탕", items=[ext.SourceHerb(herb_name="가짜약", processing="가" * 81)]),
        ext.SourceFormula(name="가짜탕", items=[ext.SourceHerb(herb_name="가짜약")], memo_note="가" * 2001),
    ],
)
def test_apply_with_over_limit_text_is_502_too_long(make_client, found):
    client = make_client(_sample(_with_formula(found)))

    res = _apply(client)

    assert res.status_code == 502
    assert "칸이 너무 깁니다" in res.json()["message"]


@pytest.mark.parametrize(
    "found",
    [
        ext.SourceFormula(name="", items=[ext.SourceHerb(herb_name="가짜약")]),
        ext.SourceFormula(name="   ", items=[ext.SourceHerb(herb_name="가짜약")]),
        ext.SourceFormula(name="가짜탕", items=[]),
        {"name": "가짜탕"},
        "가짜탕",
    ],
)
def test_apply_with_empty_or_non_formula_result_is_502_empty(make_client, found):
    client = make_client(_sample(_with_formula(found)))

    res = _apply(client)

    assert res.status_code == 502
    assert "내용이 비어 있습니다" in res.json()["message"]


def test_apply_get_raising_is_503(make_client):
    def get(ref):
        raise RuntimeError("boom")

    client = make_client(_sample(_source(get=get)))

    assert _apply(client).status_code == 503


def test_apply_get_raising_not_ready_is_503(make_client):
    def get(ref):
        raise ext.FormulaSourceNotReady()

    client = make_client(_sample(_source(get=get)))

    assert _apply(client).status_code == 503


# ── 7. 메모 덧붙임 ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("current", "note", "expected"),
    [
        ("지금 메모", "", None),
        ("지금 메모", "   ", None),
        ("", "덧붙일 글", "덧붙일 글"),
        ("   ", "덧붙일 글", "덧붙일 글"),
        ("앞 메모 덧붙일 글 뒤 메모", "덧붙일 글", None),
        ("지금 메모", "덧붙일 글", "지금 메모\n덧붙일 글"),
        ("", "", None),
    ],
)
def test_append_memo_covers_four_cases(current, note, expected):
    assert formulary.append_memo(current, note) == expected


def test_append_memo_cleans_nfd_before_comparing():
    nfd = unicodedata.normalize("NFD", "덧붙일 글")

    assert formulary.append_memo("앞 덧붙일 글", nfd) is None
    assert formulary.append_memo("앞", nfd) == "앞\n" + unicodedata.normalize("NFC", "덧붙일 글")


def test_apply_route_joins_current_memo_with_note_and_skips_when_already_present(make_client):
    found = ext.SourceFormula(
        name="가짜탕", items=[ext.SourceHerb(herb_name="가짜약", don="1")], memo_note="가짜부가문"
    )
    client = make_client(_sample(_with_formula(found)))

    joined = _apply(client, memo="지금 메모")
    empty = _apply(client, memo="")
    already = _apply(client, memo="지금 메모 가짜부가문")

    assert joined.json()["memo"] == "지금 메모\n가짜부가문"
    assert empty.json()["memo"] == "가짜부가문"
    assert already.json()["memo"] is None


# ── 8. 로그에 값이 실리지 않음 ─────────────────────────────────────────────────


def test_logs_never_carry_query_formula_name_or_herb_name_from_failing_calls(make_client, caplog):
    caplog.set_level(logging.DEBUG)

    def search(q, limit):
        raise RuntimeError(f"비밀질의 {q}")

    def get(ref):
        raise RuntimeError(f"비밀참조 {ref}")

    client = make_client(_sample(_source(search=search, get=get)))

    _search(client, "비밀질의")
    _apply(client, ref="비밀참조")

    assert "formula_search" in caplog.text  # 종류는 남는다
    assert "비밀질의" not in caplog.text
    assert "비밀참조" not in caplog.text


def test_logs_never_carry_names_when_rows_are_dropped_or_formula_is_refused(make_client, caplog):
    caplog.set_level(logging.DEBUG)
    bad_hit = ext.SourceHit(ref="비밀ref", name="비밀처방" + "가" * 80)
    bad_formula = ext.SourceFormula(name="비밀처방명", items=[])
    client = make_client(_sample(_source(search=lambda q, n: [bad_hit], get=lambda ref: bad_formula)))

    _search(client, "비밀")
    res = _apply(client)

    assert res.status_code == 502
    assert caplog.text  # 뺀 줄·거절은 종류만 남는다
    for secret in ("비밀처방", "비밀ref", "비밀처방명", "비밀"):
        assert secret not in caplog.text


# ── 얹기의 낯선 약재 (ADR-004 결정 17-4) ─────────────────────────────────────


def _seed_history(db_path: Path, names: list[str]) -> None:
    with db.connect(db_path) as conn:
        conn.execute("INSERT INTO patient (id, chart_no, name) VALUES (1, '0001', '홍길동')")
        conn.execute(
            "INSERT INTO prescription (id, patient_id, patient_no, patient_name, date) "
            "VALUES (1, 1, '0001', '홍길동', '2026-08-07')"
        )
        for no, name in enumerate(names, start=1):
            conn.execute(
                "INSERT INTO prescription_item (prescription_id, item_no, herb_name, don) "
                "VALUES (1, ?, ?, 1)",
                (no, name),
            )
        conn.commit()


def _found_with(*names: str) -> ext.SourceFormula:
    return ext.SourceFormula(name="가짜탕", items=[ext.SourceHerb(herb_name=n, don="1") for n in names])


def test_apply_lists_only_herbs_missing_from_history_in_line_order_without_renaming(make_client, db_path):
    client = make_client(_sample(_with_formula(_found_with("가짜새약", "황기", "가짜둘째", "감초"))))
    _seed_history(db_path, ["황기", "감초"])

    body = _apply(client).json()

    assert body["unfamiliar"] == ["가짜새약", "가짜둘째"]
    assert [i["herb_name"] for i in body["formula"]["items"]] == ["가짜새약", "황기", "가짜둘째", "감초"]


def test_apply_matches_nfd_herb_against_nfc_history_and_answers_in_nfc(make_client, db_path):
    nfd = unicodedata.normalize("NFD", "황기")
    client = make_client(_sample(_with_formula(_found_with(nfd, "가짜새약"))))
    _seed_history(db_path, ["황기"])

    body = _apply(client).json()

    assert body["unfamiliar"] == ["가짜새약"]
    assert body["formula"]["items"][0]["herb_name"] == "황기"


def test_apply_with_empty_history_lists_every_herb(make_client):
    client = make_client(_sample(_with_formula(_found_with("가짜하나", "가짜둘"))))

    assert _apply(client).json()["unfamiliar"] == ["가짜하나", "가짜둘"]
