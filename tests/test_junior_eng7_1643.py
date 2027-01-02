"""Английский язык 7 класса на младшем пути (umedu 1.6.43)."""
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


def test_grade7_english_subject_topics_and_theory(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    assert [s["id"] for s in junior.subjects_for(7)] == ["math", "phys", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert [s["id"] for s in junior.subjects_for(5)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert [s["id"] for s in junior.subjects_for(6)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert "eng" in [s["id"] for s in junior.subjects_for(8)]

    eng7 = junior.tasks_for(7, "eng")
    assert len(eng7) == 24
    topics = list(dict.fromkeys(t["topic"] for t in eng7))
    assert topics == [
        "Present Perfect",
        "Модальные глаголы: must, have to, should",
        "Past Continuous",
        "Условные предложения первого типа (First Conditional)",
    ]
    topics5 = list(dict.fromkeys(t["topic"] for t in junior.tasks_for(5, "eng")))
    topics6 = list(dict.fromkeys(t["topic"] for t in junior.tasks_for(6, "eng")))
    assert not set(topics) & set(topics5)
    assert not set(topics) & set(topics6)

    for topic in topics:
        block = [t for t in eng7 if t["topic"] == topic]
        assert len(block) == 6
        assert {t["grade"] for t in block} == {7}
        assert {t["subject"] for t in block} == {"eng"}
        assert all(t.get("hint") for t in block)
        assert all(t.get("explain") for t in block)
        assert all(t["prompt"] for t in block)
        # подсказка направляет к правилу, но не называет ответ
        for t in block:
            hint = (t.get("hint") or "").lower()
            for ans in t["accept"]:
                assert ans.lower() not in hint, (t["id"], ans, t["hint"])

    keys = junior.topic_keys(7, "eng")
    for n, topic in enumerate(topics, 1):
        assert keys[topic] == n
        item = theory.get("jr-eng-7", n)
        assert item is not None
        assert item["status"] == "verified"
        assert item["topic"] == topic

    _child(client, 7, "eng7th", "Таня")
    _login_child(client, "eng7th")
    for n in range(1, 5):
        r = client.get("/u2/learn/jr-eng-7/%s" % n)
        assert r.status_code == 200, (n, r.status_code)
        assert "Разобраться" in r.text


def test_grade7_english_lessons_pages_and_answers(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 7, "eng7a", "Аня")
    _child(client, 8, "eng8yes", "Паша")
    with connect() as conn:
        conn.execute("UPDATE users SET subjects='junior' WHERE username='eng8yes'")

    _login_child(client, "eng7a")
    lessons = client.get("/u2/subjects")
    assert lessons.status_code == 200
    assert "Английский язык" in lessons.text
    assert "Физика" in lessons.text

    page = client.get("/u2/p/eng")
    assert page.status_code == 200
    assert "Present Perfect" in page.text
    assert "Past Continuous" in page.text

    task = next(t for t in junior.tasks_for(7, "eng") if t["choices"])
    task_page = client.get("/u2/p/eng/%s" % task["id"])
    assert task_page.status_code == 200

    csrf = _csrf(client.get("/u2/today").text)
    bad = client.post("/u2/p/eng/%s" % task["id"], data={"answer": "___нет___", "csrf": csrf})
    assert bad.status_code == 200
    assert "Почти" in bad.text or "Не совсем" in bad.text or "Ответ" in bad.text

    ok = client.post("/u2/p/eng/%s" % task["id"], data={"answer": task["accept"][0], "csrf": csrf})
    assert ok.status_code == 200
    assert "Верно" in ok.text

    # проверка через модуль: верный и неверный для всех заданий 7 класса
    for t in junior.tasks_for(7, "eng"):
        assert junior.check(t, t["accept"][0]), t["id"]
        for alt in t["accept"][1:]:
            assert junior.check(t, alt), (t["id"], alt)
        assert not junior.check(t, "___нет___"), t["id"]

    _login_child(client, "eng8yes")
    assert client.get("/u2/p/eng").status_code == 200


def test_grade7_day_plan_contains_eng_and_phys_even_for_old_saved_plan(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 7, "old7", "Коля")
    sid = _sid("old7")
    day = config.today().isoformat()
    math = next(t for t in junior.tasks_for(7, "math"))
    phys = next(t for t in junior.tasks_for(7, "phys"))
    rus = next(t for t in junior.tasks_for(7, "russian"))
    conn = connect()
    with conn:
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 0, ?)", (sid, day, math["id"]))
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 1, ?)", (sid, day, phys["id"]))
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 2, ?)", (sid, day, rus["id"]))
        plan = junior.today_plan(conn, sid, 7, extra=junior.day_extra(conn, sid, grade=7))

    assert "eng" in _main_subjects(plan)
    assert "phys" in _main_subjects(plan)
    assert set(_main_subjects(plan)) == {"math", "phys", "russian", "eng", "geo"}
    ids = [it["id"] for it in plan["recommended"] if it["kind"] == "task"]
    assert any(junior.get_task(i)["subject"] == "eng" for i in ids)
    assert math["id"] in ids
    assert phys["id"] in ids
    assert rus["id"] in ids

    # повторный вызов не дублирует
    with connect() as conn:
        plan2 = junior.today_plan(conn, sid, 7, extra=junior.day_extra(conn, sid, grade=7))
    eng_ids = [it["id"] for it in plan2["recommended"] if it["kind"] == "task" and it["subject"] == "eng"]
    assert len(eng_ids) == 1


def test_parent_sees_english_in_grade7_label(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 7, "engp7", "Петя")
    conn = connect()
    sid = conn.execute("SELECT id FROM users WHERE username='engp7'").fetchone()[0]
    card = client.get("/family/child/%d" % sid).text
    assert "Математика, физика, русский, информатика, английский, биология, география, история, литература и обществознание, без ОГЭ и ЕГЭ. Каждый день короткие задания и шаг «Разобраться»." in card


def test_weekly_check_excludes_eng_and_keeps_count(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 7, "engwc7", "Вася")
    sid = _sid("engwc7")
    from app import weekly_check

    conn = connect()
    try:
        st = dict(conn.execute("SELECT * FROM users WHERE id = ?", (sid,)).fetchone())
        subjects = [s["id"] for s in weekly_check._subjects(7)]
        assert subjects == ["math", "phys", "russian"]
        items = weekly_check.pick_items(conn, sid, st, config.today())
    finally:
        conn.close()
    assert items
    assert {it["subject"] for it in items} == {"math", "phys", "russian"}
    assert len(items) == 6  # 3 предмета * 2 задания, как раньше
