import re
from datetime import date

from app import config, primary
from app.content.primary_tasks import TASKS
from app.db import connect, init_db
from test_app import login, sid_of

pytest_plugins = ["test_app"]


def _first_task(subject="math"):
    return next(t for t in TASKS if t["grade"] == 4 and t["subject"] == subject)


def _tasks_by_topic(subject, topic):
    return [t for t in TASKS if t["grade"] == 4 and t["subject"] == subject and t["topic"] == topic]


def test_exam_mastery_awards_star_and_xp_once(tmp_path, monkeypatch):
    monkeypatch.setenv("CQ_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "up")
    init_db()
    conn = connect()
    from app import auth, knowledge as kn, u2_gamification
    sid = 1
    conn.execute("INSERT INTO users (id, username, password_hash, role, display_name) VALUES (1, 's', 'x', 'student', 'S')")
    today = date(2026, 5, 10)
    with conn:
        kn.record(conn, sid, "oge-math-2026", 6, 1.0, today=today, seed=1)
        kn.record(conn, sid, "oge-math-2026", 6, 1.0, today=today, seed=2)
        kn.record(conn, sid, "oge-math-2026", 6, 1.0, today=today, seed=3)
        u2_gamification.record_exam_attempt(conn, sid, "oge-math-2026", 6, True, today=today, seed=3)
        u2_gamification.record_exam_attempt(conn, sid, "oge-math-2026", 6, True, today=today, seed=3)
    row = conn.execute("SELECT stars, source_kind, source_key FROM u2_star_award WHERE student_id = ?", (sid,)).fetchone()
    assert row["stars"] == 1
    assert row["source_kind"] == "exam_skill"
    assert row["source_key"] == "oge-math-2026:6"
    xp = conn.execute("SELECT SUM(xp) FROM u2_xp_event WHERE student_id = ?", (sid,)).fetchone()[0]
    # 3 correct attempts can give attempt XP (subject to cap) + 1 streak bonus + 1 mastery XP
    assert xp >= 50
    stars = conn.execute("SELECT COUNT(*) FROM u2_star_award WHERE student_id = ?", (sid,)).fetchone()[0]
    assert stars == 1
    conn.close()


def test_school_topic_mastery_awards_star(tmp_path, monkeypatch):
    monkeypatch.setenv("CQ_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "up")
    init_db()
    conn = connect()
    from app import u2_gamification
    sid = 2
    conn.execute("INSERT INTO users (id, username, password_hash, role, display_name) VALUES (2, 's2', 'x', 'student', 'S2')")
    topic = "Многозначные числа"
    tasks = _tasks_by_topic("math", topic)[:3]
    assert len(tasks) == 3
    with conn:
        for i, task in enumerate(tasks):
            conn.execute("INSERT INTO primary_attempt (student_id, task_id, ok, given, created_at) VALUES (?, ?, 1, 'x', ?)",
                         (sid, task["id"], f"2026-05-1{i}T10:00:00"))
        u2_gamification.sync_stars(conn, sid, date(2026, 5, 20))
    row = conn.execute("SELECT source_key FROM u2_star_award WHERE student_id = ?", (sid,)).fetchone()
    assert row["source_key"] == f"4:math:{topic}"
    conn.close()


def test_retroactive_migration_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv("CQ_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "up")
    init_db()
    conn = connect()
    from app import knowledge as kn, u2_gamification
    sid = 3
    conn.execute("INSERT INTO users (id, username, password_hash, role, display_name) VALUES (3, 's3', 'x', 'student', 'S3')")
    today = date(2026, 5, 10)
    for seed in (1, 2, 3):
        conn.execute("INSERT INTO skill_attempt (student_id, exam_id, task_key, score, seed, given, day) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (sid, "oge-math-2026", "6", 1.0, seed, "1", today.isoformat()))
    tasks = _tasks_by_topic("math", "Многозначные числа")[:3]
    for i, task in enumerate(tasks):
        conn.execute("INSERT INTO primary_attempt (student_id, task_id, ok, given, created_at) VALUES (?, ?, 1, 'x', ?)",
                     (sid, task["id"], f"2026-05-1{i}T10:00:00"))
    with conn:
        added = u2_gamification.migrate_retroactive_stars(conn)
        assert added >= 2
        stars_before = conn.execute("SELECT COUNT(*) FROM u2_star_award WHERE student_id = ?", (sid,)).fetchone()[0]
        xp_before = conn.execute("SELECT COALESCE(SUM(xp), 0) FROM u2_xp_event WHERE student_id = ?", (sid,)).fetchone()[0]
        added2 = u2_gamification.migrate_retroactive_stars(conn)
    stars_after = conn.execute("SELECT COUNT(*) FROM u2_star_award WHERE student_id = ?", (sid,)).fetchone()[0]
    xp_after = conn.execute("SELECT COALESCE(SUM(xp), 0) FROM u2_xp_event WHERE student_id = ?", (sid,)).fetchone()[0]
    assert added2 == 0
    assert stars_after == stars_before
    assert xp_after == xp_before
    conn.close()


def test_levels_and_streaks(tmp_path, monkeypatch):
    monkeypatch.setenv("CQ_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "up")
    init_db()
    from app import u2_gamification
    assert u2_gamification.level_info(0)["level"] == 1
    assert u2_gamification.level_info(0)["xp_for_next"] == 100
    assert u2_gamification.level_info(99)["level"] == 1
    assert u2_gamification.level_info(100)["level"] == 2
    assert u2_gamification.level_info(299)["level"] == 2
    assert u2_gamification.level_info(300)["level"] == 3
    assert u2_gamification.level_info(600)["level"] == 4
    assert u2_gamification.level_info(1000)["level"] == 5

    conn = connect()
    sid = 99
    conn.execute("INSERT OR IGNORE INTO users (id, username, password_hash, role, display_name) VALUES (99, 's99', 'x', 'student', 'S99')")
    with conn:
        for d in (date(2026, 5, 1), date(2026, 5, 2), date(2026, 5, 3), date(2026, 5, 5)):
            conn.execute("INSERT INTO skill_attempt (student_id, exam_id, task_key, score, seed, given, day) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (sid, "oge-math-2026", "1", 1.0, None, "", d.isoformat()))
    stats = u2_gamification.streak_stats(conn, sid, date(2026, 5, 5))
    assert stats["current"] == 1
    assert stats["best"] == 3
    conn.close()


def test_antifraud_attempt_xp(tmp_path, monkeypatch):
    monkeypatch.setenv("CQ_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(config, "UPLOAD_DIR", tmp_path / "up")
    init_db()
    conn = connect()
    from app import u2_gamification
    sid = 4
    conn.execute("INSERT INTO users (id, username, password_hash, role, display_name) VALUES (4, 's4', 'x', 'student', 'S4')")
    today = date(2026, 5, 10)
    with conn:
        xp1 = u2_gamification.record_exam_attempt(conn, sid, "oge-math-2026", 6, True, today=today, seed=777)
        xp2 = u2_gamification.record_exam_attempt(conn, sid, "oge-math-2026", 6, True, today=today, seed=777)
        assert xp1 == 10
        assert xp2 == 0
        # different seeds but same skill/day cap
        u2_gamification.record_exam_attempt(conn, sid, "oge-math-2026", 6, True, today=today, seed=778)
        u2_gamification.record_exam_attempt(conn, sid, "oge-math-2026", 6, True, today=today, seed=779)
        xp_over = u2_gamification.record_exam_attempt(conn, sid, "oge-math-2026", 6, True, today=today, seed=780)
        assert xp_over == 0
    total_attempt_xp = conn.execute(
        "SELECT COALESCE(SUM(xp), 0) FROM u2_xp_event WHERE student_id = ? AND kind = 'attempt' AND dedupe_key LIKE 'exam_ok:oge-math-2026:6:%'",
        (sid,)).fetchone()[0]
    assert total_attempt_xp == 30

    task = _first_task("math")
    with conn:
        s1 = u2_gamification.record_school_attempt(conn, sid, task, True, today=today)
        s2 = u2_gamification.record_school_attempt(conn, sid, task, True, today=today)
    assert s1 == 10
    assert s2 == 0
    conn.close()


def test_today_and_me_show_gamification(client, monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    csrf = login(client, "student")
    r = client.post("/u2/start", data={"csrf": csrf, "exam_id": "oge-math-2026", "goal": 4, "exam_date": "2027-05-20"}, follow_redirects=False)
    assert r.status_code == 303
    today = client.get("/u2/today")
    assert today.status_code == 200
    assert "Уровень" in today.text
    assert "звёзд" in today.text or "звезда" in today.text or "звезды" in today.text
    block = today.text[today.text.find('u2-gamif-strip'):today.text.find('u2-gamif-strip') + 1200]
    assert not re.search(r"[\U0001F300-\U0001FAFF]", block)

    me = client.get("/u2/me")
    assert me.status_code == 200
    assert "Мой прогресс" in me.text
    assert "XP" in me.text
    assert "серия" in me.text.lower()
    block = me.text[me.text.find('u2-gamif-card'):me.text.find('u2-gamif-card') + 1800]
    assert not re.search(r"[\U0001F300-\U0001FAFF]", block)


def test_junior_today_and_me_show_gamification(client, monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    csrf = login(client, "student")
    sid = sid_of("student")
    conn = connect()
    with conn:
        conn.execute("UPDATE users SET grade = 5, subjects = 'junior' WHERE id = ?", (sid,))
    conn.close()
    today = client.get("/u2/today")
    assert today.status_code == 200
    assert "Уровень" in today.text
    me = client.get("/u2/me")
    assert me.status_code == 200
    assert "Мой прогресс" in me.text


def test_version_and_gallery_consent_invariant():
    from app import account, config
    assert config.VERSION == "1.6.44"
    assert account.GALLERY_CONSENT_VERSION == "2026-10-30"
