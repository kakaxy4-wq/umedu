"""GET /u2/today: переход с чужого сайта не должен фиксировать план дня."""
from datetime import date

import pytest

from app import config
from test_app import client  # noqa: F401
from test_primary import _child

DAY = date(2026, 11, 30)


def _setup(client, monkeypatch, grade, login_name):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    monkeypatch.setattr(config, "today", lambda: DAY)
    _child(client, grade, login_name, "Петя")
    from app.db import connect
    with connect() as conn:
        sid = conn.execute("SELECT id FROM users WHERE username = ?", (login_name,)).fetchone()[0]
    client.cookies.clear()
    r = client.post("/login", data={"username": login_name, "password": "kot-luna-27"}, follow_redirects=False)
    assert r.status_code == 303
    return sid


def _day_rows(sid):
    from app.db import connect
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM primary_day WHERE student_id = ?", (sid,)).fetchone()[0]


@pytest.mark.parametrize("grade", [3, 4])
def test_cross_site_today_bounces_without_writing_plan(client, monkeypatch, grade):  # noqa: F811
    sid = _setup(client, monkeypatch, grade, "xsite%d" % grade)
    assert _day_rows(sid) == 0

    r = client.get("/u2/today", headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 200
    assert r.headers["Cache-Control"] == "no-store"
    assert 'http-equiv="refresh"' in r.text
    assert 'content="0;url=/u2/today"' in r.text
    assert '<a href="/u2/today">Открыть план на сегодня</a>' in r.text
    assert "Сегодня, %d класс" % grade not in r.text
    assert _day_rows(sid) == 0


@pytest.mark.parametrize("headers", [{}, {"Sec-Fetch-Site": "same-origin"}], ids=["no-header", "same-origin"])
def test_today_without_or_same_site_header_writes_plan(client, monkeypatch, headers):  # noqa: F811
    sid = _setup(client, monkeypatch, 4, "xsite_ok")
    assert _day_rows(sid) == 0

    r = client.get("/u2/today", headers=headers)
    assert r.status_code == 200
    assert 'http-equiv="refresh"' not in r.text
    assert "Четыре задания на сегодня" in r.text
    assert _day_rows(sid) == 4
