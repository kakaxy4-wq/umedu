import re
from datetime import date
from pathlib import Path

import pytest


@pytest.fixture()
def app_ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("CQ_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CQ_UMEDU2", "1")
    monkeypatch.setenv("CQ_COOKIE_SECURE", "0")
    from app import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "up")
    monkeypatch.setattr(config, "COOKIE_SECURE", False)
    monkeypatch.setattr(config, "UMEDU2", True)
    # Сброс кэша модулей, чтобы config подтянулся чисто в контексте теста.
    from app.db import init_db
    init_db()
    yield


@pytest.fixture()
def client(app_ctx, monkeypatch):
    from fastapi.testclient import TestClient
    from app import auth
    import manage
    from app.db import connect
    from app.main import app
    auth._failed.clear()
    conn = connect()
    manage.create_user(conn, "teacher", "teacher", "Папа", "secret123")
    manage.create_user(conn, "student", "student", "Миша", "secret123")
    conn.close()
    with TestClient(app) as c:
        yield c


def login(client, who):
    client.cookies.clear()
    r = client.post("/login", data={"username": who, "password": "secret123"}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/u2/today" if who == "student" else "/teacher").text
    m = re.search(r'name="csrf" content="([^"]+)"', page)
    assert m, "csrf not found"
    return m.group(1)


def user_id(login):
    from app.db import connect
    row = connect().execute("SELECT id FROM users WHERE username = ?", (login,)).fetchone()
    return row[0]


def connect_db():
    from app.db import connect
    return connect()


def test_u2_prefs_migration_idempotent_new_and_old_db(tmp_path, monkeypatch):
    monkeypatch.setenv("CQ_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("CQ_UMEDU2", "1")
    from app import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "up")
    from app.db import init_db, connect

    # Новая база: схема создаётся сразу с колонками.
    init_db()
    conn = connect()
    cols = [r[1] for r in conn.execute("PRAGMA table_info(u2_prefs)")]
    assert "bg_theme" in cols
    assert "reduce_motion" in cols
    conn.close()

    # Старая v2-база: все таблицы на месте, но в u2_prefs ещё нет bg_theme и reduce_motion.
    old = tmp_path / "old.db"
    monkeypatch.setattr(config, "DB_PATH", old)
    init_db()
    conn = connect()
    conn.execute("DROP TABLE u2_prefs")
    conn.execute("CREATE TABLE u2_prefs (student_id INTEGER PRIMARY KEY, daily_minutes INTEGER NOT NULL DEFAULT 30)")
    conn.execute("INSERT INTO u2_prefs (student_id, daily_minutes) VALUES (1, 45)")
    conn.commit()
    conn.close()

    init_db()
    init_db()
    conn = connect()
    cols = [r[1] for r in conn.execute("PRAGMA table_info(u2_prefs)")]
    assert "bg_theme" in cols
    assert "reduce_motion" in cols
    conn.commit()
    row = conn.execute("SELECT student_id, daily_minutes, bg_theme, reduce_motion FROM u2_prefs WHERE student_id = 1").fetchone()
    assert row["daily_minutes"] == 45
    assert row["bg_theme"] == ""
    assert row["reduce_motion"] == 0
    conn.close()


def test_seasonal_default_and_explicit_choice(app_ctx):
    from app import u2_theme

    for d, expected in [
        (date(2026, 12, 15), "ny"),
        (date(2026, 12, 22), "ny"),
        (date(2027, 1, 14), "ny"),
        (date(2027, 1, 15), "system"),
        (date(2026, 7, 10), "system"),
    ]:
        assert u2_theme.seasonal_default(d) == expected
        assert u2_theme.effective("", d) == expected

    # Явный выбор перекрывает сезон.
    assert u2_theme.effective("dark", date(2026, 12, 22)) == "dark"
    assert u2_theme.effective("calm", date(2026, 12, 22)) == "calm"
    assert u2_theme.effective("system", date(2026, 12, 22)) == "system"


def test_theme_post_saves_renders_and_validates(client):
    csrf = login(client, "student")

    r = client.post("/u2/me/theme", data={"csrf": csrf, "theme": "ny", "next": "/u2/me"}, follow_redirects=False)
    assert r.status_code == 303
    conn = connect_db()
    row = conn.execute("SELECT bg_theme FROM u2_prefs WHERE student_id = ?", (user_id("student"),)).fetchone()
    conn.close()
    assert row["bg_theme"] == "ny"

    page = client.get("/u2/me")
    assert page.status_code == 200
    assert 'data-bg="ny"' in page.text
    assert 'data-bg-choice="ny"' in page.text

    bad = client.post("/u2/me/theme", data={"csrf": csrf, "theme": "neon", "next": "/u2/me"}, follow_redirects=False)
    assert bad.status_code == 400

    no_csrf = client.post("/u2/me/theme", data={"csrf": "wrong", "theme": "dark", "next": "/u2/me"}, follow_redirects=False)
    assert no_csrf.status_code in (400, 403)


def test_theme_post_json_response(client):
    csrf = login(client, "student")
    r = client.post(
        "/u2/me/theme",
        json={"theme": "dark"},
        headers={"accept": "application/json", "x-requested-with": "fetch", "x-csrf": csrf},
    )
    # Если защита CSRF берёт токен из формы/заголовка по-другому, пробуем форму с json-accept.
    if r.status_code in (400, 403):
        r = client.post(
            "/u2/me/theme",
            data={"csrf": csrf, "theme": "dark"},
            headers={"accept": "application/json", "x-requested-with": "fetch"},
        )
    assert r.status_code == 200
    body = r.json()
    assert body.get("ok") is True
    assert body.get("theme") == "dark"

    conn = connect_db()
    row = conn.execute("SELECT bg_theme FROM u2_prefs WHERE student_id = ?", (user_id("student"),)).fetchone()
    conn.close()
    assert row["bg_theme"] == "dark"


def test_me_renders_four_theme_tiles_for_junior_and_senior(client, monkeypatch):
    from app.db import connect

    # Старший (по умолчанию у тестового ученика обычный путь).
    login(client, "student")
    page = client.get("/u2/me")
    assert page.status_code == 200
    for theme in ("ny", "calm", "dark", "system"):
        assert f'data-bg-set="{theme}"' in page.text
    assert page.text.count('class="u2-theme-tile"') >= 4
    assert 'class="u2-theme-btn"' in page.text
    assert 'id="u2-theme-menu"' in page.text

    # Младший путь: переключаем ученика на junior-класс.
    conn = connect()
    sid = user_id("student")
    conn.execute("UPDATE users SET grade = 6, subjects = 'junior' WHERE id = ?", (sid,))
    conn.commit()
    conn.close()

    page_jr = client.get("/u2/me")
    assert page_jr.status_code == 200
    for theme in ("ny", "calm", "dark", "system"):
        assert f'data-bg-set="{theme}"' in page_jr.text
    assert page_jr.text.count('class="u2-theme-tile"') >= 4
    assert 'class="u2-theme-btn"' in page_jr.text


def test_family_motion_toggle(client):
    from app.db import connect
    from app import auth, family

    conn = connect()
    sid = user_id("student")
    conn.execute("INSERT INTO parents (username, password_hash, display_name, consent_at, consent_version, created_at, active) VALUES (?, ?, ?, ?, ?, ?, 1)",
                 ("parent1", auth.hash_password("secret123"), "Родитель", "2026-01-01T00:00:00", "v1", "2026-01-01T00:00:00"))
    pid = conn.execute("SELECT id FROM parents WHERE username = 'parent1'").fetchone()[0]
    conn.execute("INSERT INTO parent_children (parent_id, student_id, created_at) VALUES (?, ?, ?)", (pid, sid, "2026-01-01T00:00:00"))
    conn.commit()

    token = family.create_session(conn, pid)
    conn.close()

    client.cookies.clear()
    client.cookies.set(family.COOKIE, token)
    page = client.get(f"/family/child/{sid}")
    assert page.status_code == 200
    m = re.search(r'name="csrf" value="([^"]+)"', page.text)
    if not m:
        m = re.search(r'name="csrf" content="([^"]+)"', page.text)
    assert m, "csrf not found on family child page"
    csrf = m.group(1)

    r = client.post(f"/family/child/{sid}/motion", data={"csrf": csrf, "reduce_motion": "1"}, follow_redirects=False)
    assert r.status_code == 303

    conn = connect()
    row = conn.execute("SELECT reduce_motion FROM u2_prefs WHERE student_id = ?", (sid,)).fetchone()
    conn.close()
    assert row is not None and row["reduce_motion"] == 1

    login(client, "student")
    page = client.get("/u2/me")
    assert 'data-reduce-motion="1"' in page.text

    client.cookies.clear()
    client.cookies.set(family.COOKIE, token)
    bad = client.post(f"/family/child/{sid}/motion", data={"csrf": "bad", "reduce_motion": "0"}, follow_redirects=False)
    assert bad.status_code in (400, 403)

    conn = connect()
    conn.execute("INSERT INTO parents (username, password_hash, display_name, consent_at, consent_version, created_at, active) VALUES (?, ?, ?, ?, ?, ?, 1)",
                 ("parent2", auth.hash_password("secret123"), "Другой", "2026-01-01T00:00:00", "v1", "2026-01-01T00:00:00"))
    pid2 = conn.execute("SELECT id FROM parents WHERE username = 'parent2'").fetchone()[0]
    token2 = family.create_session(conn, pid2)
    conn.close()

    client.cookies.clear()
    client.cookies.set(family.COOKIE, token2)
    # У чужого родителя нет доступа к этому ребёнку — 404 (как делает family.child)
    r2 = client.post(f"/family/child/{sid}/motion", data={"csrf": csrf, "reduce_motion": "0"}, follow_redirects=False)
    assert r2.status_code in (403, 404)


def test_theme_assets_weight_budget():
    root = Path(__file__).resolve().parent.parent
    css = root / "app/static/css/u2-themes.css"
    svg_dir = root / "app/static/img/themes"
    assert css.exists()
    assert svg_dir.exists()
    total = css.stat().st_size
    svgs = list(svg_dir.glob("*.svg"))
    assert svgs, "no theme svgs found"
    for p in svgs:
        total += p.stat().st_size
    assert total <= 30 * 1024, f"theme assets too large: {total} bytes"
