"""Вызов недели 3–8 классов (umedu 1.6.45).

Короткий тематический набор раз в неделю для учеников на школьном пути:
3–4 класс и 5–8 класс младшего пути. Один набор на класс на неделю —
одинаковый для всех учеников класса, без рейтинга и сравнения с другими.

Тема недели выбирается детерминированно по (класс, понедельник недели) из
списка тем банка. Задания берутся из существующего банка этого класса
(primary.tasks_for для 3–4, junior.tasks_for для 5–8). Если в теме меньше
нужного числа заданий, набор добирается из того же предмета. Порядок и выбор
детерминированы (random.Random от "challenge|<grade>|<monday>"), поэтому
набор не зависит от ученика и не меняется при обновлении страницы.

Ответы проверяются через primary.check / junior.check. Без подсказок и без
таймера. Одна попытка в неделю: после сдачи повторно пройти нельзя, результат
сохраняется. Ответы не пишутся в primary_attempt/primary_day, чтобы не менять
план дня, звёзды и прогресс предметов.
Сданный вызов хранится в school_challenge (см. db.py, откат — DROP TABLE).
"""

import json
import math
import random
from datetime import date, timedelta

from . import config, primary, students, u2_side

TASK_COUNT = 6
PASS_MIN = 4
HISTORY_LIMIT = 8

# Кандидаты тем: (subject, [темы в банке], название для интерфейса).
# Темы из одного предмета; у каждого кандидата в банке >= TASK_COUNT заданий,
# чтобы набор можно было собрать только из заявленных тем (без добора из чужих).
CANDIDATES = {
    3: [
        ("math", ["Таблица умножения", "Деление"], "Умножение и деление"),
        ("math", ["Единицы измерения", "Периметр и площадь"], "Единицы измерения и площадь"),
        ("russian", ["Безударные гласные", "Парные согласные"], "Орфограммы в корне слова"),
        ("world", ["Земля и страна", "Человек"], "Земля, страна и человек"),
        ("math", ["Задачи", "Многозначные числа"], "Числа и задачи"),
        ("russian", ["Состав слова", "Разделительные ъ и ь"], "Состав слова и разделительные знаки"),
        ("world", ["Животные и растения", "Живая и неживая природа"], "Живая природа"),
        ("russian", ["Части речи", "Жи-ши"], "Части речи и правописание жи-ши"),
    ],
    4: [
        ("math", ["Умножение и деление", "Многозначные числа"], "Умножение, деление и большие числа"),
        ("russian", ["Падежи"], "Падежи"),
        ("world", ["Солнечная система"], "Солнечная система"),
        ("math", ["Единицы измерения", "Периметр и площадь"], "Единицы измерения и площадь"),
        ("russian", ["Безударные гласные", "Парные согласные"], "Орфограммы в корне слова"),
        ("world", ["Природные зоны", "Россия"], "Природные зоны России"),
        ("math", ["Доли", "Задачи"], "Доли и задачи"),
        ("russian", ["Состав слова", "Разделительные ъ и ь"], "Состав слова и разделительные знаки"),
    ],
    5: [
        ("math", ["Обыкновенные дроби"], "Обыкновенные дроби"),
        ("russian", ["Части речи"], "Части речи"),
        ("math", ["Десятичные дроби"], "Десятичные дроби"),
        ("russian", ["Безударные гласные и парные согласные в корне"], "Безударные гласные и парные согласные"),
        ("math", ["Делимость натуральных чисел"], "Делимость чисел"),
        ("russian", ["Глагол: -тся и -ться, Ь в глаголах, время"], "Глагол: -тся и -ться"),
        ("math", ["Текстовые задачи 5 класса"], "Текстовые задачи"),
        ("russian", ["Склонение существительных и падежные окончания"], "Падежные окончания"),
    ],
    6: [
        ("math", ["Проценты"], "Проценты"),
        ("russian", ["Приставки пре- и при-"], "Приставки пре- и при-"),
        ("math", ["Целые числа"], "Целые числа"),
        ("russian", ["Чередующиеся гласные в корне"], "Чередующиеся гласные в корне"),
        ("math", ["Пропорции, проценты и масштаб"], "Пропорции и проценты"),
        ("russian", ["Н и НН в прилагательных"], "Н и НН в прилагательных"),
        ("math", ["Уравнения и координатная плоскость"], "Уравнения и координаты"),
        ("russian", ["Числительные и местоимения"], "Числительные и местоимения"),
    ],
    7: [
        ("math", ["Линейные уравнения"], "Линейные уравнения"),
        ("russian", ["Причастные и деепричастные обороты"], "Причастные и деепричастные обороты"),
        ("phys", ["Плотность вещества"], "Плотность вещества"),
        ("math", ["Формулы сокращённого умножения"], "Формулы сокращённого умножения"),
        ("russian", ["НЕ и НИ в разных частях речи"], "НЕ и НИ в разных частях речи"),
        ("phys", ["Сила упругости. Закон Гука"], "Сила упругости"),
        ("math", ["Степень и одночлены"], "Степень и одночлены"),
        ("russian", ["Причастие: суффиксы и Н/НН"], "Причастие: Н и НН"),
    ],
    8: [
        ("math", ["Квадратные уравнения"], "Квадратные уравнения"),
        ("phys", ["Закон Ома и соединение проводников"], "Закон Ома"),
        ("russian", ["Однородные члены"], "Однородные члены"),
        ("math", ["Теорема Пифагора"], "Теорема Пифагора"),
        ("chem", ["Строение атома и периодическая система"], "Строение атома"),
        ("inf", ["Таблицы истинности"], "Таблицы истинности"),
        ("math", ["Неравенства"], "Неравенства"),
        ("phys", ["Световые явления"], "Световые явления"),
    ],
}


def eligible(st):
    if not st or not config.UMEDU2 or config.CHEM_SITE:
        return False
    grade = st.get("grade")
    return students.is_school_path(st) and grade in CANDIDATES


def _mod(grade):
    return primary if grade in (3, 4) else _junior()


def _junior():
    from . import junior

    return junior


def monday(today):
    return today - timedelta(days=today.weekday())


def week_of(today):
    return monday(today).isoformat()


def next_when(today):
    d = monday(today) + timedelta(days=7)
    return "с понедельника, %d %s" % (d.day, u2_side.MONTHS[d.month])


def _week_index(today):
    return monday(today).toordinal() // 7


def need_for(total):
    if total <= 0:
        return 0
    return PASS_MIN if total == TASK_COUNT else math.ceil(total * 2 / 3)


def passed(right, total):
    return total > 0 and right >= need_for(total)


def _candidates(grade):
    return list(CANDIDATES.get(grade) or ())


def theme_for(grade, today):
    """Тема недели для класса: детерминированная ротация по номеру недели."""
    cand = _candidates(grade)
    if not cand:
        return None
    return cand[_week_index(today) % len(cand)]


def _pool_for(grade, subject, mod):
    return [t for t in mod.tasks_for(grade, subject) if not t.get("format")]


def _topics_of(candidate):
    # candidate = (subject, topics, title); topics может быть строкой (старый формат)
    topics = candidate[1]
    if isinstance(topics, str):
        return [topics]
    return list(topics)


def pick_items(grade, today):
    """Набор заданий вызова: одинаковый для всех учеников класса на неделю.

    Задания берутся ТОЛЬКО из тем кандидата (один предмет). Если в темах
    кандидата меньше TASK_COUNT заданий, берём сколько есть — лучше меньший
    набор по заявленной теме, чем задания из чужой темы; порог прохождения
    при этом считается как не меньше 2/3 (passed()).
    """
    pick = theme_for(grade, today)
    if not pick:
        return [], ""
    subject, _topics, title = pick
    topics = set(_topics_of(pick))
    mod = _mod(grade)
    rng = random.Random("challenge|%s|%s" % (grade, week_of(today)))
    pool = [t for t in _pool_for(grade, subject, mod) if t.get("topic") in topics]
    rng.shuffle(pool)
    chosen = pool[:TASK_COUNT]
    subj_title = _subject_title(grade, subject, mod)
    items = [_item_for_task(t, subject, subj_title) for t in chosen]
    return items, title


def _subject_title(grade, subject, mod):
    for s in mod.subjects_for(grade):
        if s["id"] == subject:
            return s["title"]
    if grade in (3, 4):
        return primary.SUBJECT_BY_ID.get(subject, {}).get("title", subject)
    return subject


def _item_for_task(task, subject, subject_title):
    mod = primary if task.get("grade") in (3, 4) else _junior()
    pub = mod.public(task)
    item = {
        "id": task["id"],
        "subject": subject,
        "subject_title": subject_title,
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
    total = row["total"]
    right = row["right_count"]
    return {
        "week": row["week"],
        "day": row["created_at"][:10],
        "when": "%d %s" % (d.day, u2_side.MONTHS[d.month]),
        "grade": row["grade"],
        "theme": row["theme"] or "",
        "right": right,
        "total": total,
        "need": need_for(total),
        "passed": bool(row["passed"]) if "passed" in row.keys() else passed(right, total),
        # для показа: итоги до 1.6.47 хранят маркер «★ » в условии (primary.shown_item убирает его)
        "items": [primary.shown_item(it) for it in items],
    }


def week_result(conn, sid, today):
    row = conn.execute(
        "SELECT * FROM school_challenge WHERE student_id = ? AND week = ?",
        (sid, week_of(today)),
    ).fetchone()
    return _row_to_result(row)


def last_result(conn, sid):
    row = conn.execute(
        "SELECT * FROM school_challenge WHERE student_id = ? ORDER BY week DESC LIMIT 1",
        (sid,),
    ).fetchone()
    return _row_to_result(row)


def history(conn, sid, limit=HISTORY_LIMIT):
    rows = conn.execute(
        "SELECT * FROM school_challenge WHERE student_id = ? ORDER BY week DESC LIMIT ?",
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
    """Сохраняет сданный вызов. answers: dict index(str/int) -> answer string."""
    existing = week_result(conn, sid, today)
    if existing:
        return existing
    items, theme = pick_items(st["grade"], today)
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
    is_passed = 1 if passed(right, len(stored)) else 0
    conn.execute(
        "INSERT OR IGNORE INTO school_challenge "
        "(student_id, week, grade, theme, created_at, items, right_count, total, passed) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (sid, week_of(today), st["grade"], theme, now, json.dumps(stored, ensure_ascii=False),
         right, len(stored), is_passed),
    )
    row = conn.execute(
        "SELECT * FROM school_challenge WHERE student_id = ? AND week = ?",
        (sid, week_of(today)),
    ).fetchone()
    return _row_to_result(row)


def overview(conn, sid, st, today):
    res = week_result(conn, sid, today)
    items, theme = pick_items(st["grade"], today)
    hist = history(conn, sid)
    return {
        "grade": st["grade"],
        "title": "Вызов недели",
        "theme": (res["theme"] if res else theme),
        "lead": "%s заданий по одной теме. Без подсказок. Результат покажем после ответа на все вопросы." % len(items),
        "open": res is None,
        "count": len(items),
        "need": need_for(len(items)),
        "next": next_when(today),
        "week": week_of(today),
        "last": res,
        "history": hist,
        "past": [h for h in hist if h["week"] != week_of(today)],
        "pass_min": PASS_MIN,
    }


def parent_line(conn, sid, st, today):
    if not eligible(st):
        return None
    cur = week_result(conn, sid, today)
    if not cur:
        return "На этой неделе вызов ещё не сдан."
    if cur["passed"]:
        return "Вызов недели «%s»: пройден, %s из %s." % (cur["theme"], cur["right"], cur["total"])
    return "Вызов недели «%s»: %s из %s. Грамота даётся за %s верных из %s." % (
        cur["theme"], cur["right"], cur["total"], cur["need"], cur["total"])


def parent_view(conn, sid, st, today):
    if not eligible(st):
        return None
    ov = overview(conn, sid, st, today)
    cur = week_result(conn, sid, today)
    prev = last_result(conn, sid)
    if prev and cur and prev["week"] == cur["week"]:
        # предыдущий — тот, что был до текущей недели
        hist = history(conn, sid, limit=5)
        prev = next((h for h in hist if h["week"] != cur["week"]), None)
    elif prev and not cur:
        # prev это последний вообще (может быть прошлой недели) — показываем как прошлый
        pass
    return {
        "grade": st["grade"],
        "last": cur,
        "prev": prev if (not cur or (prev and prev.get("week") != cur.get("week"))) else None,
        "history": history(conn, sid, limit=5),
        "next": ov["next"],
        "line": parent_line(conn, sid, st, today),
    }
