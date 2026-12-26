"""QA-фиксы недельной проверки 3–7 классов (1.6.40).

Таймер вынесен из inline-скрипта (CSP), кнопка сдачи на mock не прилипает,
на «Сегодня» после сдачи скрыта подсказка про «после ответа на все вопросы»,
а заголовок карточки показывает целевой класс (как на экране проверки).
"""

import re
from datetime import date

from app import config
from test_app import client, login, sid_of  # noqa: F401

SATURDAY = date(2026, 12, 5)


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


def _student_row(sid):
    return dict(_read(lambda conn: conn.execute("SELECT * FROM users WHERE id = ?", (sid,)).fetchone()))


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
        st = _student_row(sid_of())
        assert st["grade"] == grade
        return csrf
    assert r.status_code == 303, r.text[:200]
    return csrf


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
    return form


def test_mock_uses_external_timer_script_and_no_inline_timer(client, monkeypatch):
    _set_junior(client, monkeypatch, 5)
    _student_in(client)
    page = client.get("/u2/weekly-check/mock")
    assert page.status_code == 200
    assert '/static/js/weekly-check-timer.js?v=' in page.text
    # inline timer script is gone (CSP blocks it); external script tag is used instead
    assert 'id="u2-timer"' in page.text
    assert "function tick()" not in page.text
    assert "setTimeout(tick, 1000)" not in page.text


def test_weekly_timer_js_served(client):
    r = client.get("/static/js/weekly-check-timer.js")
    assert r.status_code == 200
    assert "u2-timer" in r.text
    assert "Время вышло. Можно сдавать." in r.text
    assert "setTimeout(tick, 1000)" in r.text


def test_mock_submit_button_not_docked(client, monkeypatch):
    _set_junior(client, monkeypatch, 5)
    _student_in(client)
    page = client.get("/u2/weekly-check/mock")
    assert page.status_code == 200
    assert 'class="u2-actions jr-mock-dock"' in page.text
    assert 'class="u2-actions jr-dock jr-mock-dock"' not in page.text


def test_today_shows_target_grade_title_for_grade3(client, monkeypatch):
    _set_grade(client, monkeypatch, 3)
    page = client.get("/u2/today")
    assert page.status_code == 200
    assert "Переводная проверка в 4 класс" in page.text
    # short title without target class must not be used on the Today card
    assert re.search(r"<span>Переводная проверка</span>", page.text) is None


def test_today_shows_vpr_title_for_grade4(client, monkeypatch):
    _set_grade(client, monkeypatch, 4)
    page = client.get("/u2/today")
    assert page.status_code == 200
    assert "Проверка в формате ВПР" in page.text


def test_today_hides_lead_after_weekly_submitted(client, monkeypatch):
    _set_junior(client, monkeypatch, 5)
    csrf = _student_in(client)

    before = client.get("/u2/today")
    assert before.status_code == 200
    assert "результат покажем после ответа на все вопросы" in before.text
    assert "Переводная проверка в 6 класс" in before.text

    form = _mock_form(client, csrf, right=1)
    r = client.post("/u2/weekly-check/mock", data=form, follow_redirects=False)
    assert r.status_code == 200

    after = client.get("/u2/today")
    assert after.status_code == 200
    assert "сдана" in after.text
    assert "результат покажем после ответа на все вопросы" not in after.text
    # result line still visible
    assert "На этой неделе:" in after.text
