from datetime import date, timedelta

from . import config, junior, knowledge as kn, primary

MASTERED_STAR_XP = 50
ATTEMPT_XP = 10
STREAK_DAY_XP = 15
DAILY_SKILL_XP_CAP = 3


def _today(today=None):
    return today or config.today()


def _iso_day(today=None):
    if isinstance(today, date):
        return today.isoformat()
    return _today(today).isoformat()


def _exam_source(exam_id, key):
    return "exam_skill", "%s:%s" % (exam_id, key)


def _school_source(task):
    return "school_topic", "%s:%s:%s" % (task["grade"], task["subject"], task["topic"])


def _award_star(conn, sid, source_kind, source_key, reason, created_at):
    cur = conn.execute(
        "INSERT OR IGNORE INTO u2_star_award (student_id, source_kind, source_key, stars, reason, created_at) "
        "VALUES (?, ?, ?, 1, ?, ?)",
        (sid, source_kind, source_key, reason, created_at))
    if cur.rowcount != 1:
        return False
    _grant_xp(conn, sid, "star:%s:%s" % (source_kind, source_key), "skill_mastered", MASTERED_STAR_XP, created_at)
    return True


def _grant_xp(conn, sid, dedupe_key, kind, xp, created_at):
    conn.execute(
        "INSERT OR IGNORE INTO u2_xp_event (student_id, dedupe_key, kind, xp, created_at) VALUES (?, ?, ?, ?, ?)",
        (sid, dedupe_key, kind, xp, created_at))


def _grant_streak_bonus(conn, sid, today=None):
    day = _iso_day(today)
    _grant_xp(conn, sid, "streak_day:%s" % day, "streak_day", STREAK_DAY_XP, "%sT00:00:00" % day)


def sync_stars(conn, sid, today=None):
    today = _today(today)
    created_at = "%sT00:00:00" % today.isoformat()
    new_keys = []
    for exam_id, key in _mastered_exam_keys(conn, sid, today):
        source_kind, source_key = _exam_source(exam_id, key)
        if _award_star(conn, sid, source_kind, source_key, "Освоенный навык экзамена", created_at):
            new_keys.append(source_key)
    for source_key in _mastered_school_keys(conn, sid):
        if _award_star(conn, sid, "school_topic", source_key, "Освоенная тема", created_at):
            new_keys.append(source_key)
    return new_keys


def _mastered_exam_keys(conn, sid, today=None):
    today = _today(today)
    pairs = conn.execute(
        "SELECT DISTINCT exam_id, task_key FROM skill_attempt WHERE student_id = ? "
        "UNION SELECT exam_id, task_key FROM skill_state WHERE student_id = ? AND n > 0",
        (sid, sid)).fetchall()
    exams = {}
    out = []
    for exam_id, _task_key in pairs:
        streak_map = exams.get(exam_id)
        if streak_map is None:
            streak_map = kn.streaks(conn, sid, exam_id)
            exams[exam_id] = streak_map
        key = int(_task_key) if str(_task_key).isdigit() else _task_key
        if streak_map.get(key, {}).get("streak", 0) >= kn.MASTERED_STREAK:
            out.append((exam_id, key))
    return out


def _mastered_school_keys(conn, sid):
    rows = conn.execute(
        "SELECT DISTINCT task_id FROM primary_attempt WHERE student_id = ? AND ok = 1", (sid,)).fetchall()
    by_topic = {}
    for (task_id,) in rows:
        task = primary.get_task(task_id) or junior.get_task(task_id)
        if not task:
            continue
        source = _school_source(task)
        bucket = by_topic.setdefault(source[1], {"grade": task["grade"], "subject": task["subject"], "topic": task["topic"], "solved": set()})
        bucket["solved"].add(task_id)
    out = []
    for source_key, info in by_topic.items():
        total = _school_topic_total(info["grade"], info["subject"], info["topic"])
        needed = min(3, total)
        if needed >= 1 and len(info["solved"]) >= needed:
            out.append(source_key)
    return out


def _school_topic_total(grade, subject, topic):
    if grade == 3:
        return max(1, primary.base_task_count(grade, subject, topic))
    mod = primary if primary.tasks_for(grade, subject) else junior
    total = len([t for t in mod.tasks_for(grade, subject) if t["topic"] == topic])
    return max(total, 1)


def migrate_retroactive_stars(conn):
    before = conn.execute("SELECT COUNT(*) FROM u2_star_award").fetchone()[0]
    sids = [r[0] for r in conn.execute(
        "SELECT id FROM users WHERE role = 'student' "
        "UNION SELECT DISTINCT student_id FROM skill_attempt "
        "UNION SELECT DISTINCT student_id FROM primary_attempt").fetchall()]
    for sid in sids:
        sync_stars(conn, sid, config.today())
    after = conn.execute("SELECT COUNT(*) FROM u2_star_award").fetchone()[0]
    return after - before


def _exam_skill_dedupe(exam_id, key, seed, today=None):
    if seed is not None:
        return "exam_ok:%s:%s:%s" % (exam_id, key, seed)
    return "exam_ok:%s:%s:%s" % (exam_id, key, _iso_day(today))


def _exam_attempt_cap_reached(conn, sid, exam_id, key, today=None):
    day = _iso_day(today)
    prefix = "exam_ok:%s:%s:%%" % (exam_id, key)
    row = conn.execute(
        "SELECT COUNT(*) FROM u2_xp_event WHERE student_id = ? AND kind = 'attempt' AND created_at LIKE ? AND dedupe_key LIKE ?",
        (sid, day + "%", prefix)).fetchone()
    return (row[0] if row else 0) >= DAILY_SKILL_XP_CAP


def record_exam_attempt(conn, sid, exam_id, key, ok, today=None, seed=None):
    today = _today(today)
    created_at = "%sT00:00:00" % today.isoformat()
    xp_awarded = 0
    if ok:
        dedupe_key = _exam_skill_dedupe(exam_id, key, seed, today)
        if not _exam_attempt_cap_reached(conn, sid, exam_id, key, today):
            cur = conn.execute(
                "INSERT OR IGNORE INTO u2_xp_event (student_id, dedupe_key, kind, xp, created_at) VALUES (?, ?, 'attempt', ?, ?)",
                (sid, dedupe_key, ATTEMPT_XP, created_at))
            if cur.rowcount == 1:
                xp_awarded = ATTEMPT_XP
        _grant_streak_bonus(conn, sid, today)
    sync_stars(conn, sid, today)
    return xp_awarded


def record_school_attempt(conn, sid, task, ok, today=None):
    today = _today(today)
    created_at = "%sT00:00:00" % today.isoformat()
    xp_awarded = 0
    if ok:
        cur = conn.execute(
            "INSERT OR IGNORE INTO u2_xp_event (student_id, dedupe_key, kind, xp, created_at) VALUES (?, ?, 'attempt', ?, ?)",
            (sid, "school_ok:%s" % task["id"], ATTEMPT_XP, created_at))
        if cur.rowcount == 1:
            xp_awarded = ATTEMPT_XP
        _grant_streak_bonus(conn, sid, today)
    sync_stars(conn, sid, today)
    return xp_awarded


def level_info(total_xp):
    xp = max(0, int(total_xp or 0))
    level = 1
    while xp >= 50 * level * (level + 1):
        level += 1
    floor = 50 * (level - 1) * level
    xp_for_next = 100 * level
    xp_in_level = xp - floor
    pct = int(round((xp_in_level / xp_for_next) * 100)) if xp_for_next else 100
    return {
        "level": level,
        "xp": xp,
        "xp_in_level": xp_in_level,
        "xp_for_next": xp_for_next,
        "pct": max(0, min(100, pct)),
    }


def _active_days(conn, sid):
    rows = conn.execute(
        "SELECT day FROM skill_attempt WHERE student_id = ? "
        "UNION SELECT substr(created_at, 1, 10) FROM primary_attempt WHERE student_id = ? "
        "UNION SELECT substr(created_at, 1, 10) FROM u2_xp_event WHERE student_id = ? AND kind IN ('attempt', 'streak_day')",
        (sid, sid, sid)).fetchall()
    days = set()
    for (value,) in rows:
        if not value:
            continue
        try:
            days.add(date.fromisoformat(str(value)[:10]))
        except ValueError:
            continue
    return days


def streak_stats(conn, sid, today=None):
    today = _today(today)
    days = _active_days(conn, sid)
    active_today = today in days
    anchor = today if active_today else (today - timedelta(days=1))
    current = 0
    d = anchor
    while d in days:
        current += 1
        d -= timedelta(days=1)
    if not current and not active_today:
        current = 0
    best = 0
    run = 0
    prev = None
    for day in sorted(days):
        if prev is not None and (day - prev).days == 1:
            run += 1
        else:
            run = 1
        best = max(best, run)
        prev = day
    return {"current": current, "best": best, "active_today": active_today}


def total_stars(conn, sid):
    return conn.execute("SELECT COALESCE(SUM(stars), 0) FROM u2_star_award WHERE student_id = ?", (sid,)).fetchone()[0]


def summary(conn, sid, today=None):
    today = _today(today)
    try:
        in_tx = conn.in_transaction
        sync_stars(conn, sid, today)
        if not in_tx and conn.in_transaction:
            conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    stars = total_stars(conn, sid)
    xp = conn.execute("SELECT COALESCE(SUM(xp), 0) FROM u2_xp_event WHERE student_id = ?", (sid,)).fetchone()[0]
    info = level_info(xp)
    streak = streak_stats(conn, sid, today)
    mastered_count = conn.execute("SELECT COUNT(*) FROM u2_star_award WHERE student_id = ?", (sid,)).fetchone()[0]
    return {
        "stars": int(stars or 0),
        "xp": info["xp"],
        "level": info["level"],
        "xp_in_level": info["xp_in_level"],
        "xp_for_next": info["xp_for_next"],
        "pct": info["pct"],
        "streak": streak["current"],
        "best_streak": streak["best"],
        "active_today": streak["active_today"],
        "mastered_count": int(mastered_count or 0),
    }
