"""Недельная проверка 3–7 классов (app/weekly_check.py, umedu 1.6.39).

Короткий пробник раз в неделю для учеников школьного/младшего пути: 3–4 класс
и 5–7 класс. 8 класс младшего пути уже сдаёт переводной мини-пробник
(app/perevod.py) — его не трогаем и второй пробник не показываем.
"""

import json
import re
from datetime import date, timedelta

from app import config
from test_app import client, login, sid_of  # noqa: F401

SATURDAY = date(2026, 12, 5)
MONDAY = date(2026, 11, 30)


def _umedu(monkeypatch, today=SATURDAY):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    monkeypatch.setattr(config, "today", lambda: today)


def _csrf(page):
    return re.search(r'name="csrf" content="([^"]+)"', page).group(1)


def _student_in(client):
    client.cookies.clear()
    r = client.post("/login", data={"username": "student", "password": "secret123"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    return _csrf(client.get("/u2/today").text)


def _read(fn):
    from app.db import connect

    conn = connect()
    try:
        return fn(conn)
    finally:
        conn.close()


def _one(sql, *args):
    return _read(lambda conn: conn.execute(sql, args).fetchone())


def _rows(sql, *args):
    return [dict(r) for r in _read(lambda conn: conn.execute(sql, args).fetchall())]


def _student_row(sid):
    return dict(_one("SELECT * FROM users WHERE id = ?", sid))


def _set_grade(client, monkeypatch, grade, today=SATURDAY):
    _umedu(monkeypatch, today)
    csrf = login(client, "student")
    r = client.post("/u2/me/grade", data={"csrf": csrf, "grade": grade}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    return csrf


def _set_junior(client, monkeypatch, grade, today=SATURDAY):
    csrf = _set_grade(client, monkeypatch, grade, today)
    r = client.post("/u2/start/junior", data={"csrf": csrf, "grade": grade}, follow_redirects=False)
    if r.status_code == 404:
        # 5-7 могут уже быть на младшем пути автоматически
        st = _student_row(sid_of())
        assert st["grade"] == grade
        return csrf
    assert r.status_code == 303, r.text[:200]
    return csrf


def _week(today=SATURDAY):
    return (today - timedelta(days=today.weekday())).isoformat()


def _pick(client, monkeypatch, grade, today=SATURDAY):
    if grade in (3, 4):
        _set_grade(client, monkeypatch, grade, today)
    else:
        _set_junior(client, monkeypatch, grade, today)
    sid = sid_of()
    from app import weekly_check

    return _read(lambda conn: weekly_check.pick_items(conn, sid, _student_row(sid), today))


def _mock_form(client, csrf, right=None):
    from app import weekly_check

    page = client.get("/u2/weekly-check/mock")
    assert page.status_code == 200, page.text[:300]
    week = re.search(r'name="week" value="([^"]+)"', page.text).group(1)
    sid = sid_of()
    today = config.today()
    st = _student_row(sid)
    items = _read(lambda conn: weekly_check.pick_items(conn, sid, st, today))
    form = {"csrf": csrf, "week": week}
    for i, it in enumerate(items):
        if right is None or i < right:
            from app import primary, junior
            task = primary.get_task(it["id"]) or junior.get_task(it["id"])
            form["a%s" % i] = str((task["accept"] or [""])[0])
        else:
            form["a%s" % i] = "___нет___"
    return form, items, page


def _parent_in(client, login_name="mama", password="dlinnyi-parol"):
    client.cookies.clear()
    r = client.post("/family/login", data={"username": login_name, "password": password}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]


def test_grade4_vpr_name_and_subjects(client, monkeypatch):  # noqa: F811
    items = _pick(client, monkeypatch, 4)
    subjects = {it["subject"] for it in items}
    assert subjects == {"math", "russian", "reading", "world"}
    assert len(items) == 4
    page = client.get("/u2/today").text
    assert "Проверка в формате ВПР" in page
    assert "Переводная проверка" not in page.split("Проверка в формате ВПР")[0] + "Проверка в формате ВПР" + page.split("Проверка в формате ВПР")[1].split("</section>")[0]
    ov = client.get("/u2/weekly-check").text
    assert "Проверка в формате ВПР" in ov
    assert "ВПР" in ov


def test_grade3_perevodnaya_name_and_subjects(client, monkeypatch):  # noqa: F811
    items = _pick(client, monkeypatch, 3)
    subjects = {it["subject"] for it in items}
    assert subjects == {"math", "russian", "world"}
    assert len(items) == 6
    page = client.get("/u2/today").text
    assert "Переводная проверка" in page
    assert "Проверка в формате ВПР" not in page
    ov = client.get("/u2/weekly-check").text
    assert "Переводная проверка в 4 класс" in ov


def test_grade5_6_no_physics(client, monkeypatch):  # noqa: F811
    for grade in (5, 6):
        items = _pick(client, monkeypatch, grade)
        subjects = {it["subject"] for it in items}
        assert subjects == {"math", "russian"}, (grade, subjects)
        assert all(it["subject"] != "phys" for it in items)
        assert len(items) == 4


def test_grade7_has_physics_and_no_extra_subjects(client, monkeypatch):  # noqa: F811
    items = _pick(client, monkeypatch, 7)
    subjects = {it["subject"] for it in items}
    assert subjects == {"math", "russian", "phys"}
    assert len(items) == 6


def test_grade8_junior_keeps_perevod_no_weekly_check(client, monkeypatch):  # noqa: F811
    _set_junior(client, monkeypatch, 8)
    today = client.get("/u2/today").text
    assert "Переводной в 9 класс" in today
    assert "jr-perevod" in today
    assert "/u2/weekly-check/mock" not in today
    assert "Переводная проверка" not in today
    r = client.get("/u2/weekly-check", follow_redirects=False)
    assert r.status_code in (302, 303, 404)
    r = client.get("/u2/weekly-check/mock", follow_redirects=False)
    assert r.status_code in (302, 303, 404)


def test_grade9_10_not_affected(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    csrf = login(client, "student")
    client.post("/u2/me/grade", data={"csrf": csrf, "grade": 9}, follow_redirects=False)
    r = client.get("/u2/weekly-check", follow_redirects=False)
    assert r.status_code in (302, 303, 404)
    client.post("/u2/me/grade", data={"csrf": csrf, "grade": 10}, follow_redirects=False)
    r = client.get("/u2/weekly-check", follow_redirects=False)
    assert r.status_code in (302, 303, 404)


def test_once_a_week_rule(client, monkeypatch):  # noqa: F811
    _set_grade(client, monkeypatch, 3)
    csrf = _student_in(client)
    form, items, page = _mock_form(client, csrf, right=None)
    assert "Сдать и посмотреть результат" in page.text
    assert "Подсказка" not in page.text
    r = client.post("/u2/weekly-check/mock", data=form)
    assert r.status_code == 200
    assert "Результат" in r.text
    page2 = client.get("/u2/weekly-check/mock", follow_redirects=False)
    assert page2.status_code in (302, 303)
    r2 = client.post("/u2/weekly-check/mock", data=form)
    assert r2.status_code == 200
    sid = sid_of()
    rows = _rows("SELECT * FROM school_weekly_check WHERE student_id = ? AND week = ?", sid, _week())
    assert len(rows) == 1
    _umedu(monkeypatch, today=SATURDAY + timedelta(days=8))
    csrf = _student_in(client)
    page3 = client.get("/u2/weekly-check/mock")
    assert page3.status_code == 200
    assert "Сдать и посмотреть результат" in page3.text


def test_no_hints_and_result_only_after_submit(client, monkeypatch):  # noqa: F811
    _set_junior(client, monkeypatch, 5)
    csrf = _student_in(client)
    page = client.get("/u2/weekly-check/mock")
    assert page.status_code == 200
    text = page.text.lower()
    assert "подсказк" not in text
    assert "Результат:" not in page.text
    assert "Что получилось" not in page.text


def test_answers_checked_and_partial_score(client, monkeypatch):  # noqa: F811
    _set_junior(client, monkeypatch, 7)
    csrf = _student_in(client)
    sid = sid_of()
    from app import weekly_check
    today = config.today()
    st = _student_row(sid)
    items = _read(lambda conn: weekly_check.pick_items(conn, sid, st, today))
    form = {"csrf": csrf, "week": _week(today)}
    from app import primary, junior
    for i, it in enumerate(items):
        task = primary.get_task(it["id"]) or junior.get_task(it["id"])
        if i < 2:
            form["a%s" % i] = str((task["accept"] or [""])[0])
        else:
            form["a%s" % i] = "неверно"
    r = client.post("/u2/weekly-check/mock", data=form)
    assert r.status_code == 200
    assert "2 из %s верно" % len(items) in r.text
    row = _one("SELECT * FROM school_weekly_check WHERE student_id = ? AND week = ?", sid, _week(today))
    assert row["right_count"] == 2
    assert row["total"] == len(items)
    stored = json.loads(row["items"])
    assert sum(1 for it in stored if it["ok"]) == 2
    assert sum(1 for it in stored if not it["ok"]) == len(items) - 2
    assert "верный:" in r.text.lower() or "Верный" in r.text


def test_deterministic_per_student_and_week(client, monkeypatch):  # noqa: F811
    from app import weekly_check
    _set_grade(client, monkeypatch, 4)
    sid = sid_of()
    st = _student_row(sid)
    a = _read(lambda conn: weekly_check.pick_items(conn, sid, st, SATURDAY))
    b = _read(lambda conn: weekly_check.pick_items(conn, sid, st, SATURDAY))
    assert [x["id"] for x in a] == [x["id"] for x in b]
    c = _read(lambda conn: weekly_check.pick_items(conn, sid, st, SATURDAY + timedelta(days=7)))
    assert [x["id"] for x in c] == [x["id"] for x in _read(lambda conn: weekly_check.pick_items(conn, sid, st, SATURDAY + timedelta(days=7)))]


def test_priority_solved_topics(client, monkeypatch):  # noqa: F811
    from app import primary, weekly_check
    _set_grade(client, monkeypatch, 3)
    sid = sid_of()
    st = _student_row(sid)
    math_tasks = [t for t in primary.tasks_for(3, "math") if t["topic"] == "Таблица умножения"]
    assert math_tasks
    from app.db import connect
    conn = connect()
    try:
        with conn:
            for t in math_tasks[:3]:
                conn.execute(
                    "INSERT INTO primary_attempt (student_id, task_id, ok, given, created_at) VALUES (?, ?, 1, 'x', ?)",
                    (sid, t["id"], config.now().isoformat(timespec="seconds")),
                )
    finally:
        conn.close()
    items = _read(lambda conn: weekly_check.pick_items(conn, sid, st, SATURDAY))
    math_items = [it for it in items if it["subject"] == "math"]
    assert math_items
    assert any(it["topic"] == "Таблица умножения" for it in math_items)


def test_parent_card_for_grade4_and_no_rating(client, monkeypatch):  # noqa: F811
    from app import family
    from app.db import connect

    _set_grade(client, monkeypatch, 4)
    csrf = _student_in(client)
    form, items, page = _mock_form(client, csrf, right=2)
    r = client.post("/u2/weekly-check/mock", data=form)
    assert r.status_code == 200

    sid = sid_of()
    with connect() as c:
        pid, err = family.signup(c, "Анна Сергеевна", "mama4", "dlinnyi-parol", True)
        assert pid and not err, err
        assert family.link(c, pid, sid) is None
    _parent_in(client, "mama4")
    page = client.get("/family/child/%s" % sid)
    assert page.status_code == 200
    text = page.text
    assert "Проверка в формате ВПР" in text
    assert "Последний результат" in text
    assert "Что получилось" in text
    assert "Что стоит подтянуть" in text
    assert "рейтин" not in text.lower()

    client.cookies.clear()
    with connect() as c:
        from app import students
        token = students.new_parent_token(c, sid)
    sec = client.get("/parent/%s" % token)
    assert sec.status_code == 200
    assert "Проверка в формате ВПР" in sec.text
    assert "Что получилось" in sec.text


def test_parent_no_result_line(client, monkeypatch):  # noqa: F811
    from app import family
    from app.db import connect

    _set_junior(client, monkeypatch, 5)
    sid = sid_of()
    with connect() as c:
        pid, err = family.signup(c, "Мария Ивановна", "mama5", "dlinnyi-parol", True)
        assert pid and not err, err
        assert family.link(c, pid, sid) is None
    _parent_in(client, "mama5")
    page = client.get("/family/child/%s" % sid)
    assert page.status_code == 200
    assert "Пока итогов нет" in page.text
    assert "рейтин" not in page.text.lower()


def test_parent_no_card_for_grade8(client, monkeypatch):  # noqa: F811
    from app import family
    from app.db import connect

    _set_junior(client, monkeypatch, 8)
    sid = sid_of()
    with connect() as c:
        pid, err = family.signup(c, "Ольга Петровна", "mama8b", "dlinnyi-parol", True)
        assert pid and not err, err
        assert family.link(c, pid, sid) is None
    _parent_in(client, "mama8b")
    page = client.get("/family/child/%s" % sid)
    assert page.status_code == 200
    assert "weekly-check" not in page.text
