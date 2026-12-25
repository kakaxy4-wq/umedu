import re
from contextlib import closing

import pytest

from app import account, config, family, parent_bot, u2_prizes
from app.db import connect
from test_app import client, login, sid_of


@pytest.fixture
def household(client, monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    sid = sid_of()
    with closing(connect()) as conn, conn:
        pid, error = family.signup(conn, "Мама", "mama", "dlinnyi-parol", True)
        assert not error
        assert family.link(conn, pid, sid) is None
        conn.execute("UPDATE parents SET tg_chat_id = 123 WHERE id = ?", (pid,))
    return pid, sid


def parent_login(client, username="mama"):
    client.cookies.clear()
    response = client.post("/family/login", data={"username": username, "password": "dlinnyi-parol"})
    return re.search(r'name="csrf" value="([^"]+)"', response.text).group(1)


def award(conn, sid, stars):
    conn.execute("INSERT INTO u2_star_award (student_id, source_kind, source_key, stars, reason, created_at) "
                 "VALUES (?, 'school_topic', 'test', ?, 'Освоена тема', '2026-12-01')", (sid, stars))


def test_create_and_validate(client, household):
    pid, sid = household
    csrf = parent_login(client)
    url = f"/family/child/{sid}/prizes"

    def create(title, stars, token=csrf):
        return client.post(url, data={"title": title, "target_stars": stars, "csrf": token}, follow_redirects=False)

    assert create("Прогулка", 1, "").status_code == 403
    for title, stars, code in [(" ", 2, "title"), ("я" * 121, 2, "title"), ("Кино", 501, "stars"),
                               ("Кино", 0, "stars"), ("Кино", "1.5", "stars"), ("Кино", "", "stars")]:
        response = create(title, stars)
        assert response.status_code == 303
        assert response.headers["location"] == f"/family/child/{sid}?prize_err={code}#prizes"
        assert u2_prizes.ERRORS[code] in client.get(response.headers["location"]).text
    for title, stars in [("  Кино  ", 1), ("я" * 120, 500)]:
        assert create(title, stars).headers["location"] == f"/family/child/{sid}#prizes"
    with closing(connect()) as conn:
        rows = u2_prizes.list_for_student(conn, sid, pid)
        assert [(p["title"], p["target_stars"]) for p in rows] == [("я" * 120, 500), ("Кино", 1)]
        assert all(p["status"] == "active" and p["created_at"] for p in rows)
    page = client.get(f"/family/child/{sid}").text
    assert all(f'data-prize-preset="{preset}"' in page for preset in u2_prizes.PRESETS)


@pytest.mark.parametrize("grade", [11, 4])
def test_student_progress(client, household, grade):
    pid, sid = household
    with closing(connect()) as conn, conn:
        conn.execute("UPDATE users SET grade = ? WHERE id = ?", (grade, sid))
        award(conn, sid, 2)
        u2_prizes.create_prize(conn, pid, sid, "Домашняя пицца", 4)
    login(client, "student")
    response = client.get("/u2/me")
    assert response.status_code == 200
    block = re.search(r'<section id="prizes".*?</section>', response.text, re.S).group()
    assert "Домашняя пицца" in block and "Звёзды: 2 / 4" in block and "50%" in block
    assert '<progress max="100" value="50"' in block and "<svg" in block
    assert "/claim" not in block
    assert not re.search(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", block)


@pytest.mark.parametrize("offline", [False, True])
def test_claim_and_notify_once(client, household, monkeypatch, offline):
    pid, sid = household
    with closing(connect()) as conn, conn:
        prize_id, _ = u2_prizes.create_prize(conn, pid, sid, "Каток & <какао>", 3)
        conn.execute("UPDATE users SET display_name = 'Миша & Коля' WHERE id = ?", (sid,))
    calls = []

    def send(chat_id, text, reply_markup):
        with closing(connect()) as conn:
            status, stamp = conn.execute("SELECT status, claimed_at FROM u2_parent_prize WHERE id = ?", (prize_id,)).fetchone()
            calls.append((chat_id, text, reply_markup, status, stamp))
        if offline:
            raise OSError("offline")

    monkeypatch.setattr(parent_bot, "enabled", lambda: True)
    monkeypatch.setattr(parent_bot, "send", send)
    csrf = login(client, "student")
    url = f"/u2/me/prizes/{prize_id}/claim"
    assert client.post(url, data={"csrf": csrf}, follow_redirects=False).headers["location"] == "/u2/me#prizes"
    with closing(connect()) as conn, conn:
        prize, = u2_prizes.list_for_student(conn, sid)
        assert prize["status"] == "active" and not prize["claimed_at"] and not calls
        award(conn, sid, 4)
        assert u2_prizes.claim_prize(conn, sid + 1, prize_id)[1]
    assert client.post(url, data={"csrf": ""}).status_code == 403
    assert 'value="100"' in client.get("/u2/me").text
    for _ in range(2):
        response = client.post(url, data={"csrf": csrf}, follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/u2/me#prizes"
    (chat_id, text, markup, status, stamp), = calls
    assert str(chat_id) == "123" and status == "claimed" and stamp
    assert "Миша &amp; Коля" in text and "Каток &amp; &lt;какао&gt;" in text and "3" in text
    assert markup["inline_keyboard"][0][0]["url"].endswith(f"/family/child/{sid}")
    assert "Цель достигнута — родитель получил уведомление" in client.get("/u2/me").text
    parent_login(client)
    assert "К вручению: 1" in client.get("/family").text


def test_parent_actions_and_ownership(client, household):
    pid, sid = household
    base = f"/family/child/{sid}/prizes"
    with closing(connect()) as conn, conn:
        other, _ = family.signup(conn, "Папа", "papa", "dlinnyi-parol", True)
        assert u2_prizes.create_prize(conn, other, sid, "Кино", 1)[1]
        ids = [u2_prizes.create_prize(conn, pid, sid, title, 2)[0] for title in ("Какао", "Каток", "Кино", "Пицца")]
        award(conn, sid, 2)
        for prize_id in ids[2:]:
            assert u2_prizes.claim_prize(conn, sid, prize_id)[0]
    csrf = parent_login(client, "papa")
    assert client.post(base, data={"csrf": csrf, "title": "Кино", "target_stars": 2}).status_code == 404
    with closing(connect()) as conn, conn:
        assert family.link(conn, other, sid) is None
    assert "<h3>Каток</h3>" not in client.get(f"/family/child/{sid}").text
    for action in ("fulfill", "cancel"):
        assert client.post(f"{base}/{ids[0]}/{action}", data={"csrf": csrf}).status_code == 404
    csrf = parent_login(client)
    for prize_id, action in zip(ids, ("fulfill", "cancel", "fulfill", "cancel")):
        url = f"{base}/{prize_id}/{action}"
        assert client.post(url, data={"csrf": csrf}, follow_redirects=False).headers["location"] == f"/family/child/{sid}#prizes"
        assert client.post(url, data={"csrf": csrf}).status_code == 404
    with closing(connect()) as conn:
        rows = conn.execute("SELECT status, fulfilled_at FROM u2_parent_prize ORDER BY id").fetchall()
        assert [(r[0], bool(r[1])) for r in rows] == [("fulfilled", True), ("canceled", False)] * 2
        assert not u2_prizes.list_for_student(conn, sid)
        assert {p["id"] for p in u2_prizes.list_for_student(conn, sid, pid, True)} == set(ids[::2])
    assert "К вручению:" not in client.get("/family").text


def test_presets_and_versions():
    assert len(u2_prizes.PRESETS) == 6
    for preset in u2_prizes.PRESETS:
        assert not re.search(r"рубл|деньг|карманн|перевод|наличн|р\.|₽", preset, re.I)
    assert config.VERSION == "1.6.32"
    assert account.GALLERY_CONSENT_VERSION == "2026-10-30"
