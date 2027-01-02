"""Недельная проверка 3–7 классов (umedu 1.6.39).

Короткий пробник раз в неделю для учеников на школьном/младшем пути: 3–4 класс
(начальная школа) и 5–7 класс (младший путь). 8 класс младшего пути уже сдаёт
переводной мини-пробник (app/perevod.py) — его здесь не трогаем. 9–10 классы и
8 класс экзаменационного пути сюда не попадают.

Задания берутся из существующего банка класса. На предмет 1–2 задания, всего
примерно 4–6. Приоритет — темы, которые ученик уже решал, и выбранная тема
(primary_pref); если попыток ещё мало, берём начальные темы предмета.
Набор детерминирован по (ученик, понедельник недели), поэтому обновление
страницы его не меняет. После сдачи на этой неделе повторно пройти нельзя.

Ответы проверяются через primary.check / junior.check. Во время пробника
подсказок нет, результат показывается после отправки всех заданий.
Сданный пробник хранится в school_weekly_check (см. db.py, откат — DROP TABLE).
"""

import json
import random
from datetime import date, timedelta

from . import config, primary, students, u2_side
from .content.primary_gen import TOPICS as GEN_TOPICS
from .content.primary_gen import make_random as gen_make_random

HISTORY_LIMIT = 8


def eligible(st):
    if not st or not config.UMEDU2 or config.CHEM_SITE:
        return False
    grade = st.get("grade")
    if grade in (3, 4):
        return students.is_primary_grade(grade)
    if grade in (5, 6, 7):
        return students.is_junior_path(st)
    return False


def _mod(grade):
    return primary if grade in (3, 4) else _junior()


def _junior():
    from . import junior

    return junior


def _subjects(grade):
    if grade in (3, 4):
        return primary.subjects_for(grade)
    # Состав уже начатого пробника должен оставаться прежним: предметы, добавленные после 1.6.39, в него не входят.
    legacy = ("math", "geom", "phys", "chem", "russian", "inf") if grade == 8 else ("math", "phys", "russian")
    return [s for s in _junior().subjects_for(grade) if s["id"] in legacy]


def title_for(grade):
    if grade == 4:
        return "Проверка в формате ВПР"
    target = {3: 4, 5: 6, 6: 7, 7: 8}[grade]
    return "Переводная проверка в %s класс" % target


def short_title(grade):
    if grade == 4:
        return "Проверка в формате ВПР"
    return "Переводная проверка"


def lead_for(grade):
    if grade == 4:
        return ("Короткая проверка по предметам 4 класса. Задания из нашего банка, "
                "без подсказок. Результат покажем после ответа на все вопросы.")
    names = subjects_line(grade)
    return ("Короткая проверка: %s. Без подсказок, результат покажем после ответа "
            "на все вопросы." % names)


def subjects_line(grade):
    names = [s["title"].lower() for s in _subjects(grade)]
    if not names:
        return "предметы класса"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " и " + names[-1]


def monday(today):
    return today - timedelta(days=today.weekday())


def next_when(today):
    d = monday(today) + timedelta(days=7)
    return "с понедельника, %d %s" % (d.day, u2_side.MONTHS[d.month])


def _week(today):
    return monday(today).isoformat()


def _attempted_topics(conn, sid, grade, mod):
    rows = conn.execute("SELECT task_id FROM primary_attempt WHERE student_id = ?", (sid,)).fetchall()
    out = {}
    for r in rows:
        task = mod.get_task(r["task_id"])
        if not task or task.get("grade") != grade:
            continue
        out.setdefault(task["subject"], set()).add(task["topic"])
    return out


def _preferred_topics(conn, sid, grade, subject, mod, today):
    preferred = set(_attempted_topics(conn, sid, grade, mod).get(subject, ()))
    if mod is primary:
        focus = primary.get_focus_topic(conn, sid, grade, subject, today)
        if focus:
            preferred.add(focus["title"])
            for kind in focus.get("kinds") or ():
                name = GEN_TOPICS.get(kind)
                if name:
                    preferred.add(name)
    return preferred


def _subject_pool(grade, subject, mod, rng):
    static = [t for t in mod.tasks_for(grade, subject) if not t.get("format")]
    if static or mod is not primary:
        return static
    out, seen = [], set()
    for _ in range(60):
        task = gen_make_random(grade, subject, exclude=seen, rng=rng)
        if not task:
            break
        seen.add(task["id"])
        if not task.get("format"):
            out.append(task)
    return out


def _topic_order(tasks):
    order = []
    for task in tasks:
        topic = task["topic"]
        if topic not in order:
            order.append(topic)
    return order


def _pick_for_subject(pool, count, preferred, rng):
    if not pool or count <= 0:
        return []
    order = _topic_order(pool)
    preferred_topics = [t for t in order if t in preferred]
    other_topics = [t for t in order if t not in preferred]
    ordered_topics = preferred_topics + other_topics
    by_topic = {}
    for task in pool:
        by_topic.setdefault(task["topic"], []).append(task)
    for topic in by_topic:
        rng.shuffle(by_topic[topic])
    picked = []
    used_ids = set()
    for topic in ordered_topics:
        if len(picked) >= count:
            break
        for task in by_topic.get(topic, ()):
            if task["id"] in used_ids:
                continue
            picked.append(task)
            used_ids.add(task["id"])
            break
    if len(picked) < count:
        for topic in ordered_topics:
            for task in by_topic.get(topic, ()):
                if len(picked) >= count:
                    break
                if task["id"] in used_ids:
                    continue
                picked.append(task)
                used_ids.add(task["id"])
            if len(picked) >= count:
                break
    return picked[:count]


def pick_items(conn, sid, st, today):
    grade = st["grade"]
    mod = _mod(grade)
    subjects = _subjects(grade)
    rng = random.Random("weekly-check|%s|%s|%s" % (grade, sid, _week(today)))
    per = 1 if len(subjects) >= 4 else 2
    items = []
    for subj in subjects:
        pool = _subject_pool(grade, subj["id"], mod, rng)
        preferred = _preferred_topics(conn, sid, grade, subj["id"], mod, today)
        picked = _pick_for_subject(pool, per, preferred, rng)
        for task in picked:
            items.append(_item_for_task(task, subj))
    return items


def _item_for_task(task, subj):
    mod = primary if task.get("grade") in (3, 4) else _junior()
    pub = mod.public(task)
    item = {
        "id": task["id"],
        "subject": subj["id"],
        "subject_title": subj["title"],
        "topic": task.get("topic", ""),
        "prompt": primary.shown_prompt(task),     # без маркера звёздочки: значок рисует шаблон по star
        "choices": pub.get("choices") or [],
        "numeric": bool(pub.get("numeric")),
        "letter": bool(pub.get("letter")),
        "truth_rows": pub.get("truth_rows"),
        "figure": pub.get("figure"),
        "answer": str((task.get("accept") or [""])[0]),
        "explain": task.get("explain") or "",
    }
    if primary.is_star(task):
        item["star"] = True
    return item


def _row_to_result(row):
    if not row:
        return None
    items = json.loads(row["items"])
    d = date.fromisoformat(row["created_at"][:10])
    return {
        "week": row["week"],
        "day": row["created_at"][:10],
        "when": "%d %s" % (d.day, u2_side.MONTHS[d.month]),
        "grade": row["grade"],
        "right": row["right_count"],
        "total": row["total"],
        # для показа: итоги до 1.6.47 хранят маркер «★ » в условии (primary.shown_item убирает его)
        "items": [primary.shown_item(it) for it in items],
    }


def week_result(conn, sid, today):
    row = conn.execute(
        "SELECT * FROM school_weekly_check WHERE student_id = ? AND week = ?",
        (sid, _week(today)),
    ).fetchone()
    return _row_to_result(row)


def last_result(conn, sid):
    row = conn.execute(
        "SELECT * FROM school_weekly_check WHERE student_id = ? ORDER BY week DESC LIMIT 1",
        (sid,),
    ).fetchone()
    return _row_to_result(row)


def history(conn, sid, limit=HISTORY_LIMIT):
    rows = conn.execute(
        "SELECT * FROM school_weekly_check WHERE student_id = ? ORDER BY week DESC LIMIT ?",
        (sid, limit),
    ).fetchall()
    return [_row_to_result(r) for r in rows]


def check_item(item, given):
    tid = item.get("id")
    real = None
    if tid:
        real = primary.get_task(tid)
        if not real:
            real = _junior().get_task(tid)
    if real:
        mod = primary if real.get("grade") in (3, 4) else _junior()
        return mod.check(real, given)
    from .primary import norm
    return bool(norm(given)) and norm(given) == norm(item.get("answer"))


def submit(conn, sid, st, today, answers):
    """Сохраняет сданный пробник. answers: dict index(str/int) -> answer string."""
    existing = week_result(conn, sid, today)
    if existing:
        return existing
    items = pick_items(conn, sid, st, today)
    if not items:
        return None
    stored = []
    right = 0
    for i, item in enumerate(items):
        given = str(answers.get(str(i), answers.get(i, "")) or "").strip()[:100]
        ok = check_item(item, given)
        if ok:
            right += 1
        stored.append({
            "id": item["id"],
            "subject": item["subject"],
            "subject_title": item["subject_title"],
            "topic": item["topic"],
            "prompt": item["prompt"],
            "choices": item.get("choices") or [],
            "numeric": bool(item.get("numeric")),
            "letter": bool(item.get("letter")),
            "truth_rows": item.get("truth_rows"),
            "figure": item.get("figure"),
            "given": given,
            "ok": ok,
            "answer": item["answer"],
            "explain": item.get("explain") or "",
            **({"star": True} if item.get("star") else {}),
        })
    now = config.now().isoformat(timespec="seconds")
    conn.execute(
        "INSERT OR IGNORE INTO school_weekly_check (student_id, week, grade, created_at, items, right_count, total) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sid, _week(today), st["grade"], now, json.dumps(stored, ensure_ascii=False), right, len(stored)),
    )
    row = conn.execute(
        "SELECT * FROM school_weekly_check WHERE student_id = ? AND week = ?",
        (sid, _week(today)),
    ).fetchone()
    return _row_to_result(row)


def _breakdown(items):
    good, bad = [], []
    for it in items:
        entry = {"subject": it["subject"], "subject_title": it["subject_title"], "topic": it["topic"]}
        (good if it["ok"] else bad).append(entry)

    def uniq(entries):
        seen, out = set(), []
        for e in entries:
            k = (e["subject"], e["topic"])
            if k in seen:
                continue
            seen.add(k)
            out.append(e)
        return out

    return uniq(good), uniq(bad)


def overview(conn, sid, st, today):
    res = week_result(conn, sid, today)
    items = pick_items(conn, sid, st, today)
    hist = history(conn, sid)
    good, bad = _breakdown(res["items"]) if res else ([], [])
    return {
        "grade": st["grade"],
        "title": title_for(st["grade"]),
        "short_title": short_title(st["grade"]),
        "lead": lead_for(st["grade"]),
        "open": res is None,
        "count": len(items),
        "minutes": 15 if len(items) >= 5 else 10,
        "next": next_when(today),
        "week": _week(today),
        "last": res,
        "history": hist,
        "past": [h for h in hist if h["week"] != _week(today)],
        "good": good,
        "bad": bad,
    }


def parent_view(conn, sid, st, today):
    if not eligible(st):
        return None
    ov = overview(conn, sid, st, today)
    last = last_result(conn, sid)
    good, bad = _breakdown(last["items"]) if last else ([], [])
    return {
        "grade": st["grade"],
        "title": title_for(st["grade"]),
        "short_title": short_title(st["grade"]),
        "last": last,
        "good": good,
        "bad": bad,
        "history": history(conn, sid, limit=5),
        "next": ov["next"],
    }


def parent_line(conn, sid, st, today):
    if not eligible(st):
        return None
    last = last_result(conn, sid)
    if not last:
        return None
    return "%s: %s из %s · %s" % (short_title(st["grade"]).lower(), last["right"], last["total"], last["when"])
