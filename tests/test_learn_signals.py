"""Как подсказки меняют срок повтора, а отметки до первой попытки — прогноз ОГЭ."""
from datetime import timedelta

import pytest

from app import config, exam_model, forecast, junior, knowledge, learn_aid, primary, russian, students
from app.db import connect
from test_app import client, login, sid_of  # noqa: F401
from test_junior import _umedu

EXAM = "oge-math-2026"


@pytest.mark.parametrize("mod,grade,path", [(primary, 4, "primary"), (junior, 8, "junior")])
def test_school_review_after_hint(client, monkeypatch, mod, grade, path):
    _umedu(monkeypatch)
    conn, sid = connect(), sid_of()
    with conn:
        conn.execute("UPDATE users SET grade = ?, subjects = ? WHERE id = ?", (grade, path, sid))
    csrf = login(client, "student")
    task = mod.tasks_for(grade, "math")[0]
    url = f'/u2/p/math/{task["id"]}'
    scope = learn_aid.school_scope(grade, "math", mod is primary)
    for ok in (True, False):
        for level in range(3):
            with conn:
                conn.execute("INSERT OR REPLACE INTO primary_review (student_id, task_id, box, due) "
                             "VALUES (?, ?, 1, ?)", (sid, task["id"], config.today().isoformat()))
            for _ in range(level):
                assert client.post(url + "/hint", data={"csrf": csrf}, follow_redirects=False).status_code == 303
            data = {"csrf": csrf, "answer": task["accept"][0] if ok else "ошибка"}
            page = client.post(url, data=data)
            if not ok and learn_aid.hint_used(conn, sid, scope, task["id"]):
                page = client.post(url, data=data)
            assert page.status_code == 200 and learn_aid.hint_used(conn, sid, scope, task["id"]) == 0
            row = conn.execute("SELECT box, due FROM primary_review WHERE student_id = ? AND task_id = ?",
                               (sid, task["id"])).fetchone()
            days = (7, 3, 1)[level] if ok else 1
            assert tuple(row) == ((2 - level) if ok else 0, (config.today() + timedelta(days=days)).isoformat())


def test_russian_due_after_hint(client):
    conn, sid = connect(), sid_of()
    item = next(it for it in russian.ITEMS.values() if it["kind"] == "spell")
    for box in (0, 1, 3):
        for ok in (True, False):
            for level in range(3):
                with conn:
                    conn.execute("INSERT OR REPLACE INTO ru_review (student_id, item_id, box, due) "
                                 "VALUES (?, ?, ?, ?)", (sid, item["id"], box, config.today().isoformat()))
                    for _ in range(level):
                        learn_aid.hint_next(conn, sid, "ru", item["id"])
                res = russian.answer(conn, sid, item["id"], item["answer"] if ok else "ошибка", "review")
                assert res["ok"] == ok and learn_aid.hint_used(conn, sid, "ru", item["id"]) == 0
                row = conn.execute("SELECT box, due FROM ru_review WHERE student_id = ? AND item_id = ?",
                                   (sid, item["id"])).fetchone()
                expected = max(0, box + 1 - level) if ok else 0
                if expected == len(russian.INTERVALS):
                    assert row is None and res["review"] == "mastered"
                else:
                    due = config.today() + timedelta(days=russian.INTERVALS[expected])
                    assert tuple(row) == (expected, due.isoformat())


@pytest.mark.parametrize("ok", [True, False])
def test_oge_attempt_after_hint(client, monkeypatch, ok):
    from app import u2_web
    _umedu(monkeypatch)
    csrf = login(client, "student")
    conn, sid = connect(), sid_of()
    with conn:
        knowledge.enroll(conn, sid, EXAM, 4)
    url = f"/u2/train/{EXAM}/9"
    data = {"seed": 11, "csrf": csrf}
    answer = u2_web._variant(EXAM, 9, 11)["answer"] if ok else "ошибка"
    assert 1 == learn_aid.hint_weight(0) > learn_aid.hint_weight(1) > learn_aid.hint_weight(2) > 0
    for level in range(3):
        with conn:
            conn.execute("DELETE FROM skill_state WHERE student_id = ?", (sid,))
        for _ in range(level):
            assert client.post(url + "/hint", data=data, follow_redirects=False).status_code == 303
        assert client.post(url, data={**data, "answer": answer, "hint": 1}).status_code == 200
        weight = learn_aid.hint_weight(level) if ok else 1.0
        assert knowledge.load_states(conn, sid, EXAM)[9] == knowledge.update(None, int(ok), influence=weight)
    assert learn_aid.hint_stats(conn, sid)["answers"] == 2


def _mark(conn, sid, exam, number, status="know"):
    conn.execute("INSERT INTO entry_check (student_id, scope, topic, tasks, status, created_at, finished_at) "
                 "VALUES (?, ?, ?, '[]', ?, '2026-01-01', '2026-01-01')", (sid, exam, str(number), status))


@pytest.mark.parametrize("score", [0, 1])
def test_forecast_replaces_self_assessment(client, monkeypatch, score):
    _umedu(monkeypatch)
    login(client, "student")
    conn, sid = connect(), sid_of()
    exam = exam_model.load(EXAM)
    with conn:
        token = students.new_parent_token(conn, sid)
        knowledge.enroll(conn, sid, EXAM, 4)
        _mark(conn, sid, "jr-math-8", 9)
        _mark(conn, sid, "oge-phys-2026", 9)

    def fc():
        return knowledge.forecast(exam, knowledge.load_states(conn, sid, EXAM))

    def pages(show):
        for url in (f"/u2/subject/{EXAM}", "/u2/progress", f"/parent/{token}"):
            page = client.get(url)
            assert page.status_code == 200
            assert ("Часть прогноза основана на отметке «знаю»" in page.text) == show

    base = fc()
    assert base["self_based"]["count"] == 0
    pages(False)
    with conn:
        _mark(conn, sid, EXAM, 9)
    marked = fc()
    p = knowledge.PRIOR + knowledge.SELF_WEIGHT * (knowledge.SELF_P - knowledge.PRIOR)
    assert p < knowledge.MASTER_P
    assert marked["self_based"] == {"count": 1, "know_count": 1, "points": round(p, 2)}
    assert marked["primary"] > base["primary"] and marked["attempts"] == marked["confidence"] == 0
    assert marked["low"] <= base["low"] and marked["high"] >= base["high"]
    pages(True)

    with conn:
        # Та же тема отмечена и в анкете. Вклад учитывается один раз.
        knowledge.seed(conn, sid, EXAM, 9, 0.85)
        assert fc() == marked
        _mark(conn, sid, EXAM, 9, "gap")
        assert fc()["self_based"]["know_count"] == 0
        _mark(conn, sid, EXAM, 9)
        knowledge.record(conn, sid, EXAM, 9, score)
    expected = knowledge.forecast(exam, {9: knowledge.update(None, score)})
    assert fc() == expected and expected["self_based"]["count"] == expected["self_based"]["points"] == 0
    if score:
        assert expected["primary"] > marked["primary"]
    else:
        assert expected["primary"] < base["primary"]
    pages(False)


def test_legacy_forecast_prefers_attempts(client):
    from app import oge_drill
    from app.main import oge_progress
    conn, sid = connect(), sid_of()
    with conn:
        _mark(conn, sid, "oge-inf-2026", 4)
    fc = forecast.forecast(oge_progress(conn, sid))
    assert fc["self_based"]["count"] == 1 and not fc["enough_data"]
    assert fc["known"][4] == round(fc["self_based"]["points"] * 100)
    oge_drill.answer(conn, sid, 4, 17, "ошибка")
    confirmed = forecast.forecast(oge_progress(conn, sid))
    assert confirmed["self_based"]["count"] == 0 and confirmed["known"][4] < fc["known"][4]
    with conn:
        conn.execute("UPDATE oge_drill SET created_at = '2000-01-01' WHERE student_id = ?", (sid,))
    assert forecast.forecast(oge_progress(conn, sid))["self_based"]["count"] == 0


def test_russian_open_rule_counts_as_full_hint(client):
    conn, sid = connect(), sid_of()
    item = russian.ITEMS["c01"]
    with conn:
        conn.execute("UPDATE users SET subjects = 'russian' WHERE id = ?", (sid,))
        conn.execute("INSERT INTO ru_review (student_id, item_id, box, due) VALUES (?, ?, 2, ?)",
                     (sid, item["id"], config.today().isoformat()))
    csrf = login(client, "student")
    res = client.post("/api/ru/answer", headers={"X-CSRF-Token": csrf},
                      json={"mode": "rule", "id": item["id"], "answer": item["gaps"], "rule_shown": True})
    assert res.status_code == 200 and res.json()["review"] == "next:3"
    assert learn_aid.hint_stats(conn, sid)["full"] == 1


def test_section_assessment_and_weighted_numbers(client):
    from app.content import onsite_extra
    conn, sid = connect(), sid_of()
    exam = exam_model.load(EXAM)
    practice = next(iter(onsite_extra.practice_keys(EXAM)), None)
    assert practice is not None and onsite_extra.weight(EXAM, practice) == 0
    with conn:
        knowledge.seed(conn, sid, EXAM, 9, 0.85)
        _mark(conn, sid, EXAM, 19)
        # №20 и practice-номера — развёрнутые: вес 0, в прогноз они не входят.
        _mark(conn, sid, EXAM, 20)
        _mark(conn, sid, EXAM, practice)
    fc = knowledge.forecast(exam, knowledge.load_states(conn, sid, EXAM))
    pts = exam_model.points(exam)
    know = knowledge.PRIOR + knowledge.SELF_WEIGHT * (knowledge.SELF_P - knowledge.PRIOR)
    section = knowledge.PRIOR + knowledge.SELF_WEIGHT * (0.85 - knowledge.PRIOR)
    expected = section * pts[9] + know * pts[19] * onsite_extra.weight(EXAM, 19)
    assert fc["self_based"] == {"count": 2, "know_count": 1, "points": round(expected, 2)}
    assert fc["attempts"] == 0
    with conn:
        assert knowledge.record(conn, sid, EXAM, 9, 0) == knowledge.update(None, 0)
    assert knowledge.forecast(exam, knowledge.load_states(conn, sid, EXAM))["self_based"]["count"] == 1


def test_seeded_attempt_combines_mock_and_hint_weights(client):
    conn, sid = connect(), sid_of()
    with conn:
        learn_aid.hint_next(conn, sid, EXAM, "9:11")
        learn_aid.hint_next(conn, sid, EXAM, "9:11")
        other = knowledge.record(conn, sid, EXAM, 9, 1, seed=12, influence=0.5)
        result = knowledge.record(conn, sid, EXAM, 9, 1, seed=11, influence=0.5)
    assert other == knowledge.update(None, 1, influence=0.5)
    assert result == knowledge.update(other, 1, influence=0.5 * learn_aid.hint_weight(2))
    assert learn_aid.hint_used(conn, sid, EXAM, "9:11") == 0
