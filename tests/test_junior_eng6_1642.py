"""Английский язык 6 класса на младшем пути (umedu 1.6.42)."""
import re
from datetime import date

from app import config, junior, theory
from app.db import connect
from test_app import client, sid_of  # noqa: F401
from test_primary import _child


SATURDAY = date(2026, 12, 5)


def _umedu(monkeypatch, today=SATURDAY):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    monkeypatch.setattr(config, "today", lambda: today)


def _login_child(client, login_name, password="kot-luna-27"):
    client.cookies.clear()
    r = client.post("/login", data={"username": login_name, "password": password}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r


def _sid(login_name):
    return connect().execute("SELECT id FROM users WHERE username = ?", (login_name,)).fetchone()[0]


def _main_subjects(day):
    return [g["subject"] for g in day["groups"]]


def _csrf(page):
    return re.search(r'name="csrf" content="([^"]+)"', page).group(1)


def test_grade6_english_subject_topics_and_theory(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    assert [s["id"] for s in junior.subjects_for(6)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert [s["id"] for s in junior.subjects_for(5)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert "eng" in [s["id"] for s in junior.subjects_for(7)]
    assert "eng" in [s["id"] for s in junior.subjects_for(8)]

    eng6 = junior.tasks_for(6, "eng")
    assert len(eng6) == 24
    topics = list(dict.fromkeys(t["topic"] for t in eng6))
    assert topics == [
        "Past Simple",
        "Present Continuous",
        "Степени сравнения прилагательных",
        "Future Simple: will",
    ]
    # темы 6 класса отличаются от тем 5 класса
    topics5 = list(dict.fromkeys(t["topic"] for t in junior.tasks_for(5, "eng")))
    assert not set(topics) & set(topics5)

    for topic in topics:
        block = [t for t in eng6 if t["topic"] == topic]
        assert len(block) == 6
        assert {t["grade"] for t in block} == {6}
        assert {t["subject"] for t in block} == {"eng"}
        assert all(t.get("hint") for t in block)
        assert all(t.get("explain") for t in block)
        assert all(t["prompt"] for t in block)

    keys = junior.topic_keys(6, "eng")
    for n, topic in enumerate(topics, 1):
        assert keys[topic] == n
        item = theory.get("jr-eng-6", n)
        assert item is not None
        assert item["status"] == "verified"
        assert item["topic"] == topic

    _child(client, 6, "eng6th", "Таня")
    _login_child(client, "eng6th")
    for n in range(1, 5):
        r = client.get("/u2/learn/jr-eng-6/%s" % n)
        assert r.status_code == 200, (n, r.status_code)
        assert "Разобраться" in r.text


def test_grade6_english_lessons_pages_and_answers(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 6, "eng6a", "Аня")
    _child(client, 7, "eng7ok", "Олег")
    _child(client, 8, "eng8ok", "Паша")
    with connect() as conn:
        conn.execute("UPDATE users SET subjects='junior' WHERE username='eng8ok'")

    _login_child(client, "eng6a")
    lessons = client.get("/u2/subjects")
    assert lessons.status_code == 200
    assert "Английский язык" in lessons.text

    page = client.get("/u2/p/eng")
    assert page.status_code == 200
    assert "Past Simple" in page.text
    assert "Present Continuous" in page.text

    task = next(t for t in junior.tasks_for(6, "eng") if t["choices"])
    task_page = client.get("/u2/p/eng/%s" % task["id"])
    assert task_page.status_code == 200

    csrf = _csrf(client.get("/u2/today").text)
    bad = client.post("/u2/p/eng/%s" % task["id"], data={"answer": "___нет___", "csrf": csrf})
    assert bad.status_code == 200
    assert "Почти" in bad.text or "Не совсем" in bad.text or "Ответ" in bad.text

    ok = client.post("/u2/p/eng/%s" % task["id"], data={"answer": task["accept"][0], "csrf": csrf})
    assert ok.status_code == 200
    assert "Верно" in ok.text

    # проверка через модуль: верный и неверный для всех заданий 6 класса
    for t in junior.tasks_for(6, "eng"):
        assert junior.check(t, t["accept"][0]), t["id"]
        for alt in t["accept"][1:]:
            assert junior.check(t, alt), (t["id"], alt)
        assert not junior.check(t, "___нет___"), t["id"]

    _login_child(client, "eng7ok")
    assert client.get("/u2/p/eng").status_code == 200
    _login_child(client, "eng8ok")
    assert client.get("/u2/p/eng").status_code == 200


def test_grade6_day_plan_contains_eng_even_for_old_saved_plan(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 6, "old6", "Коля")
    sid = _sid("old6")
    day = config.today().isoformat()
    math = next(t for t in junior.tasks_for(6, "math"))
    rus = next(t for t in junior.tasks_for(6, "russian"))
    conn = connect()
    with conn:
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 0, ?)", (sid, day, math["id"]))
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 1, ?)", (sid, day, rus["id"]))
        plan = junior.today_plan(conn, sid, 6, extra=junior.day_extra(conn, sid, grade=6))

    assert "eng" in _main_subjects(plan)
    assert set(_main_subjects(plan)) == {"math", "russian", "eng", "inf", "geo"}
    ids = [it["id"] for it in plan["recommended"] if it["kind"] == "task"]
    assert any(junior.get_task(i)["subject"] == "eng" for i in ids)
    assert math["id"] in ids
    assert rus["id"] in ids

    # повторный вызов не дублирует
    with connect() as conn:
        plan2 = junior.today_plan(conn, sid, 6, extra=junior.day_extra(conn, sid, grade=6))
    eng_ids = [it["id"] for it in plan2["recommended"] if it["kind"] == "task" and it["subject"] == "eng"]
    assert len(eng_ids) == 1


def test_parent_sees_english_in_grade6_label(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 6, "engp6", "Петя")
    conn = connect()
    sid = conn.execute("SELECT id FROM users WHERE username='engp6'").fetchone()[0]
    card = client.get("/family/child/%d" % sid).text
    assert "Математика, русский, информатика, английский, биология, география, история, литература и обществознание, без ОГЭ и ЕГЭ. Каждый день короткие задания и шаг «Разобраться»." in card


def test_weekly_check_excludes_eng_and_keeps_count(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 6, "engwc6", "Вася")
    sid = _sid("engwc6")
    from app import weekly_check

    conn = connect()
    try:
        st = dict(conn.execute("SELECT * FROM users WHERE id = ?", (sid,)).fetchone())
        subjects = [s["id"] for s in weekly_check._subjects(6)]
        assert subjects == ["math", "russian"]
        items = weekly_check.pick_items(conn, sid, st, config.today())
    finally:
        conn.close()
    assert items
    assert {it["subject"] for it in items} == {"math", "russian"}
    assert len(items) == 4  # 2 предмета * 2 задания, как раньше
