"""1.6.38: старый план 7 класса получает физику, если предмет появился после сохранения плана."""
from datetime import date

from app import config, junior
from app.db import connect
from test_app import client  # noqa: F401
from test_primary import _child


def _umedu(monkeypatch):
    monkeypatch.setattr(config, "today", lambda: date(2026, 12, 5))
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)


def _sid(login_name):
    return connect().execute("SELECT id FROM users WHERE username = ?", (login_name,)).fetchone()[0]


def _login(client, login_name, password="kot-luna-27"):
    client.cookies.clear()
    r = client.post("/login", data={"username": login_name, "password": password}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r


def _main_subjects(day):
    return [g["subject"] for g in day["groups"]]


def _extra_subjects(day):
    return [g["subject"] for g in day["extra_groups"]]


def test_old_two_slot_plan_gets_phys_in_main(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 7, "old2", "Оля")
    sid = _sid("old2")
    day = config.today().isoformat()
    math = next(t for t in junior.tasks_for(7, "math"))
    rus = next(t for t in junior.tasks_for(7, "russian"))
    conn = connect()
    with conn:
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 0, ?)", (sid, day, math["id"]))
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 1, ?)", (sid, day, rus["id"]))
        plan = junior.today_plan(conn, sid, 7, extra=junior.day_extra(conn, sid, grade=7))

    assert set(_main_subjects(plan)) == {"math", "phys", "russian", "eng", "geo"}
    assert "phys" in _main_subjects(plan)
    assert "eng" in _main_subjects(plan)
    assert plan["goal"] == 5
    ids = [it["id"] for it in plan["recommended"] if it["kind"] == "task"]
    assert math["id"] in ids
    assert rus["id"] in ids
    assert any(junior.get_task(i)["subject"] == "phys" for i in ids)
    assert any(junior.get_task(i)["subject"] == "eng" for i in ids)


def test_old_three_slot_plan_gets_phys_main_and_keeps_extra(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 7, "old3", "Олег")
    sid = _sid("old3")
    day = config.today().isoformat()
    math_tasks = junior.tasks_for(7, "math")
    rus = next(t for t in junior.tasks_for(7, "russian"))
    extra_math = math_tasks[1] if len(math_tasks) > 1 else math_tasks[0]
    conn = connect()
    with conn:
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 0, ?)", (sid, day, math_tasks[0]["id"]))
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 1, ?)", (sid, day, rus["id"]))
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 2, ?)", (sid, day, extra_math["id"]))
        plan = junior.today_plan(conn, sid, 7, extra=junior.day_extra(conn, sid, grade=7))

    assert "phys" in _main_subjects(plan)
    assert "eng" in _main_subjects(plan)
    assert plan["goal"] == 5
    main_ids = [it["id"] for it in plan["recommended"] if it["kind"] == "task"]
    extra_ids = [it["id"] for it in plan["extra_items"] if it["kind"] == "task"]
    all_ids = main_ids + extra_ids
    # физика попала именно в основную часть
    assert any(junior.get_task(i)["subject"] == "phys" for i in main_ids)
    # английский есть в плане
    assert any(junior.get_task(i)["subject"] == "eng" for i in all_ids)
    # старые основные задания остались в основной части
    assert math_tasks[0]["id"] in main_ids
    assert rus["id"] in main_ids
    # прежнее дополнительное задание осталось дополнительным
    assert extra_math["id"] in extra_ids
    assert extra_math["id"] not in main_ids


def test_fresh_grade7_plan_has_phys(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 7, "fresh7", "Фёдор")
    sid = _sid("fresh7")
    with connect() as conn:
        plan = junior.today_plan(conn, sid, 7, extra=junior.day_extra(conn, sid, grade=7))
    assert set(_main_subjects(plan)) == {"math", "phys", "russian", "eng", "geo"}
    assert plan["goal"] == 5


def test_repeated_call_does_not_duplicate_phys(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 7, "twice7", "Толя")
    sid = _sid("twice7")
    day = config.today().isoformat()
    math = next(t for t in junior.tasks_for(7, "math"))
    rus = next(t for t in junior.tasks_for(7, "russian"))
    conn = connect()
    with conn:
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 0, ?)", (sid, day, math["id"]))
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 1, ?)", (sid, day, rus["id"]))
        p1 = junior.today_plan(conn, sid, 7, extra=junior.day_extra(conn, sid, grade=7))
        p2 = junior.today_plan(conn, sid, 7, extra=junior.day_extra(conn, sid, grade=7))
    phys1 = [it["id"] for it in p1["recommended"] if it["kind"] == "task" and it["subject"] == "phys"]
    phys2 = [it["id"] for it in p2["recommended"] if it["kind"] == "task" and it["subject"] == "phys"]
    assert len(phys1) == 1
    assert phys1 == phys2
    rows = connect().execute("SELECT task_id FROM primary_day WHERE student_id = ? AND day = ?", (sid, day)).fetchall()
    phys_rows = [r[0] for r in rows if junior.get_task(r[0]) and junior.get_task(r[0])["subject"] == "phys"]
    assert len(phys_rows) == 1


def test_grade5_has_no_phys(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 5, "nop5", "Петя")
    sid = _sid("nop5")
    with connect() as conn:
        plan = junior.today_plan(conn, sid, 5, extra=junior.day_extra(conn, sid, grade=5))
    assert "phys" not in _main_subjects(plan)
    assert "phys" not in _extra_subjects(plan)
    assert set(_main_subjects(plan)) == {"math", "russian", "eng", "bio", "geo"}


def test_parent_lead_mentions_phys_for_grade7_not_grade5(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 7, "lead7", "Семиклассник")
    conn = connect()
    id7 = conn.execute("SELECT id FROM users WHERE username='lead7'").fetchone()[0]
    card7 = client.get("/family/child/%d" % id7).text
    assert "Математика, физика, русский, информатика, английский, биология, география, история, литература и обществознание, без ОГЭ и ЕГЭ. Каждый день короткие задания и шаг «Разобраться»." in card7

    client.cookies.clear()
    _child(client, 5, "lead5", "Пятиклассник")
    conn = connect()
    id5 = conn.execute("SELECT id FROM users WHERE username='lead5'").fetchone()[0]
    card5 = client.get("/family/child/%d" % id5).text
    assert "Математика, русский, информатика, английский, биология, география, история, литература и обществознание, без ОГЭ и ЕГЭ. Каждый день короткие задания и шаг «Разобраться»." in card5
    assert "физика" not in card5.lower()
