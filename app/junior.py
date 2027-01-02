"""Младший путь umedu: 5–8 класс без ОГЭ/ЕГЭ.

Математика, русский и английский во всех классах, физика — в 7–8 классах, биология — в 5–7, география — в 5–7,
информатика — в 5–8, история, литература и обществознание — в 5–7, геометрия и химия — в 8 классе (предмет появляется
в плане дня, «Уроках» и «Я» только тогда, когда у класса есть его задания: subjects_for). Ответы в тех же таблицах,
что у 3–4 класса (primary_attempt / primary_review / primary_day), id заданий не пересекаются.
Теория «Разобраться» и правило двух ошибок — через app.theory.
Лимит 15 минут на предмет — рекомендация: план дня этой длины, кнопка «Ещё» даёт практику сверх плана.
В 5–7 классах новые предметы чередуются по дням.
"""
import ast
import re
from collections import Counter

from . import school_formats
from . import config, figure_safe, learn_aid, theory
from .content.junior_gen import count_solved as _gen_count
from .content.junior_gen import has_kinds as _gen_has
from .content.junior_gen import make_random as _gen_random
from .content.junior_gen import task_by_id as _gen_task
from .content.junior_tasks import TASKS

SUBJECT_DAY_MINUTES = 15
TASK_MINUTES = 3
DAY_SUBJECTS_MAX = 5
_ROTATING = {5: ("geo", "inf", "hist", "lit", "soc"), 6: ("inf", "bio", "hist", "lit", "soc", "geo"),
             7: ("inf", "bio", "hist", "lit", "soc", "geo")}


def ru_minutes(n):
    n = int(n)
    if 11 <= n % 100 <= 14:
        word = "минут"
    else:
        r = n % 10
        word = "минуту" if r == 1 else ("минуты" if r in (2, 3, 4) else "минут")
    return "%d\u00a0%s" % (n, word)


SUBJECTS = (
    {"id": "math", "title": "Математика", "emoji": "🔢"},
    {"id": "geom", "title": "Геометрия", "emoji": "📐"},
    {"id": "phys", "title": "Физика", "emoji": "⚡"},
    {"id": "chem", "title": "Химия", "emoji": "🧪"},
    {"id": "russian", "title": "Русский язык", "emoji": "📖"},
    {"id": "inf", "title": "Информатика", "emoji": "💻"},
    {"id": "eng", "title": "Английский язык", "emoji": "🔤"},
    {"id": "bio", "title": "Биология", "emoji": "🌿"},
    {"id": "geo", "title": "География", "emoji": "🌍"},
    {"id": "hist", "title": "История", "emoji": "🏛️"},
    {"id": "lit", "title": "Литература", "emoji": "📚"},
    {"id": "soc", "title": "Обществознание", "emoji": "⚖️"},
)
SUBJECT_BY_ID = {s["id"]: s for s in SUBJECTS}
BY_ID = {t["id"]: t for t in TASKS}
# id предмета → слово в id теории и в ссылке (jr-math-8, jr-geom-8, jr-phys-8, jr-chem-8, jr-rus-8);
# _SUBJECT_BY_SLUG — обратный
_EXAM_SLUG = {"math": "math", "russian": "rus", "geom": "geom", "phys": "phys", "chem": "chem", "inf": "inf",
              "eng": "eng", "bio": "bio", "geo": "geo", "hist": "hist", "lit": "lit", "soc": "soc"}
_SUBJECT_BY_SLUG = {v: k for k, v in _EXAM_SLUG.items()}

# Как у начальной школы: ОГЭ, Python, игры и модели скрыты.
from .primary import REVIEW_INTERVALS, hidden_path, record, trailing_misses  # noqa: F401  — общие повторы 3–8 классов


def norm(text, keep_punct=False):
    """Сравнение ответов. Для заданий на запятые keep_punct=True: иначе варианты,
    которые отличаются только знаками, схлопываются в один."""
    s = str(text or "").strip().lower().replace("ё", "е")
    s = s.replace(" ", " ").replace("−", "-").replace("–", "-").replace("—", "-")
    for ch in "«»()°" + chr(34) + chr(39):
        s = s.replace(ch, " ")
    if not keep_punct:
        for ch in ",.;:!?":
            s = s.replace(ch, " ")
    return re.sub(r"\s+", " ", s).strip()


def needs_punct(task):
    variants = list(task.get("accept") or []) + list(task.get("choices") or [])
    if len(variants) < 2:
        return bool(task.get("punct"))
    loose = [norm(v, False) for v in variants]
    return bool(task.get("punct")) or len(set(loose)) < len(loose)


def check(task, given):
    keep = needs_punct(task)
    g = norm(given, keep_punct=keep)
    return bool(g) and any(g == norm(a, keep_punct=keep) for a in task["accept"])

def tasks_for(grade, subject=None):
    return [t for t in TASKS if t["grade"] == grade and (subject is None or t["subject"] == subject)]


def _course_tasks(grade, subject=None):
    """Базовые задания курса без дополнительных форматов (пары/лишнее/картинка)."""
    return [t for t in tasks_for(grade, subject) if not t.get("format")]


def course_counts(grade, subject, solved):
    """Тема → (решено, всего) по обычным заданиям темы, без новых форматов: так тема считалась отработанной
    до 1.6.48, и по этому счёту слабая тема родителя закрыта (app/weak_topics.py) — ученик, отработавший тему
    до появления пар, «лишнего» и картинки, не получает её в слабые снова. У темы только из заданий новых
    форматов — все её задания."""
    by_topic = {}
    for t in tasks_for(grade, subject):
        by_topic.setdefault(t["topic"], []).append(t)
    out = {}
    for topic, tasks in by_topic.items():
        base = [t for t in tasks if not t.get("format")] or tasks
        out[topic] = (sum(t["id"] in solved for t in base), len(base))
    return out


def subjects_for(grade):
    """Предметы, у которых есть задания этого класса, в порядке плана дня. Предмет появляется только там,
    где есть его задания (например, биология, география, история, литература и обществознание — в 5–7 классах,
    физика — в 7–8 классах, геометрия и химия — в 8 классе)."""
    return tuple(s for s in SUBJECTS if tasks_for(grade, s["id"]))


def day_split(grade):
    """Предметы класса двумя списками: основные — в порядке плана дня, чередующиеся (_ROTATING) — в порядке очереди
    по дням."""
    subjects = subjects_for(grade)
    have = {s["id"] for s in subjects}
    rotating = _ROTATING.get(grade, ())
    return ([s for s in subjects if s["id"] not in rotating],
            [SUBJECT_BY_ID[i] for i in rotating if i in have])


def day_subjects(grade, today, kept=(), due=()):
    """Сохранённые слоты остаются на месте. Свободные занимают повторения и предметы по очереди."""
    core, extra = day_split(grade)
    if not extra:
        return core
    room = DAY_SUBJECTS_MAX - len(core)
    start = today.toordinal() % len(extra)
    queue = extra[start:] + extra[:start]
    chosen = {s["id"] for s in extra if s["id"] in kept}
    candidates = [s["id"] for s in queue if s["id"] not in chosen]
    candidates.sort(key=lambda subject: subject not in due)
    chosen.update(candidates[:max(0, room - len(chosen))])
    return [s for s in SUBJECTS if s in core or s["id"] in chosen]


def plan_subjects_line(grade):
    """Предметы плана дня одной фразой для страницы ученика: «математика, русский язык и английский язык,
    а информатика и география чередуются по дням»; без чередующихся — просто список."""
    core, extra = day_split(grade)
    if not core:
        return ""
    names = [s["title"].lower() for s in core]
    line = names[0] if len(names) < 2 else ", ".join(names[:-1]) + " и " + names[-1]
    if not extra:
        return line
    others = [s["title"].lower() for s in subjects_for(grade) if s["id"] in {x["id"] for x in extra}]
    other = others[0] if len(others) < 2 else ", ".join(others[:-1]) + " и " + others[-1]
    return "%s, а %s чередуются по дням" % (line, other)


_BARE_SPELL = (
    "Выбери верное написание.",
    "Выбери верное написание наречия со суффиксом.",
)
_BARE_VARIANT = (
    "Выбери верный вариант.",
    "Выбери верный вариант с обращением.",
)


def card_prompt(task):
    """Превью на карточке: у «голых» формулировок показываем слово, варианты или предложение без знаков."""
    prompt = task.get("prompt") or ""
    choices = list(task.get("choices") or [])
    if prompt in _BARE_SPELL and choices:
        return prompt.rstrip(".") + ": " + " / ".join(choices) + "."
    if prompt in _BARE_VARIANT and (choices or task.get("accept")):
        base = str((task.get("accept") or [choices[0]])[0])
        raw = re.sub(r"\s*[,;—]+\s*", " ", base)
        raw = re.sub(r"\s+", " ", raw).strip().rstrip(".")
        return "Выбери верный вариант: «%s»." % raw
    return prompt


def public(task):
    numeric = not task["choices"] and all(re.fullmatch(r"-?\d+", a) for a in task["accept"])
    out = {"id": task["id"], "grade": task["grade"], "subject": task["subject"], "topic": task["topic"],
           "prompt": card_prompt(task), "choices": task["choices"], "numeric": numeric,
           "hint": task.get("hint", ""),
           "letter": not task["choices"] and not numeric and all(len(a) == 1 for a in task["accept"])}
    if task.get("truth_rows"):
        out["truth_rows"] = task["truth_rows"]
    out.update(school_formats.public(task))
    return out


def get_task(task_id):
    return BY_ID.get(task_id) or _gen_task(task_id)


def exam_id_of(grade, subject):
    return "jr-%s-%s" % (_EXAM_SLUG[subject], grade)


def topic_keys(grade, subject):
    """Тема → номер теории (1, 2, …) в порядке появления в банке."""
    out, n = {}, 0
    for t in tasks_for(grade, subject):
        if t["topic"] not in out:
            n += 1
            out[t["topic"]] = n
    return out


def theory_key_of(task):
    return topic_keys(task["grade"], task["subject"]).get(task["topic"])


def theory_key_exists(exam_id, key):
    parts = str(exam_id).split("-")  # jr, math|rus|geom, grade
    if len(parts) != 3 or parts[0] != "jr" or parts[1] not in _SUBJECT_BY_SLUG:
        return False
    subject = _SUBJECT_BY_SLUG[parts[1]]
    try:
        grade = int(parts[2])
    except ValueError:
        return False
    return int(key) in topic_keys(grade, subject).values()


def figure_ok(svg):
    return figure_safe.figure_ok(svg)


def _solved(conn, sid):
    return {r[0] for r in conn.execute(
        "SELECT DISTINCT task_id FROM primary_attempt WHERE student_id = ? AND ok = 1", (sid,))}


def _due_review(conn, sid, grade, today):
    today = today.isoformat()
    due = []
    for r in conn.execute(
            "SELECT task_id, due FROM primary_review WHERE student_id = ? AND due <= ? ORDER BY due",
            (sid, today)):
        t = get_task(r[0])
        if t and t["grade"] == grade:
            due.append(t)
    return due


def has_focus(grade, subject):
    return grade in (5, 6, 7) and subject in ("bio", "geo", "inf", "hist", "lit", "soc")


def focus_topic(conn, sid, grade, subject):
    if not has_focus(grade, subject):
        return None
    row = conn.execute("SELECT value FROM primary_pref WHERE student_id = ? AND key = ?",
                       (sid, exam_id_of(grade, subject))).fetchone()
    if row:
        return next((name for name, key in topic_keys(grade, subject).items() if str(key) == row[0]), None)
    return None


def set_focus(conn, sid, grade, subject, topic):
    key = topic_keys(grade, subject).get(topic)
    if not has_focus(grade, subject) or key is None:
        return False
    conn.execute("INSERT INTO primary_pref (student_id, key, value) VALUES (?, ?, ?) "
                 "ON CONFLICT(student_id, key) DO UPDATE SET value = excluded.value",
                 (sid, exam_id_of(grade, subject), str(key)))
    update_day_after_gap(conn, sid, grade, subject, topic)
    return True


def school_view(conn, sid, grade):
    if grade not in (5, 6, 7):
        return None
    subjects = []
    for subj in subjects_for(grade):
        subject = subj["id"]
        if has_focus(grade, subject):
            topics = [{"id": name, "title": name} for name in topic_keys(grade, subject)]
            chosen = focus_topic(conn, sid, grade, subject)
            subjects.append({**subj, "now": topics, "focus": next((t for t in topics if t["id"] == chosen), None)})
    return {"subjects": subjects, "program": {"title": f"{grade} класс"}}


def practice_task(conn, sid, grade, subject):
    chosen = focus_topic(conn, sid, grade, subject)
    key = topic_keys(grade, subject).get(chosen)
    return first_open_for_theory(conn, sid, grade, subject, key) if key else None


def _pick_subject(conn, sid, grade, subj, done, due):
    pool = tasks_for(grade, subj["id"])
    if not pool:
        return None, "новое"
    status = learn_aid.status_map(conn, sid, learn_aid.school_scope(grade, subj["id"], False))   # входная проверка: пробелы вперёд, «знаю» назад
    fresh = learn_aid.order_by_status([t for t in pool if t["id"] not in done], status)
    rev = next((t for t in due if t["subject"] == subj["id"]), None)
    if rev:
        return rev, "повтори"
    chosen = focus_topic(conn, sid, grade, subj["id"])
    focused = next((t for t in fresh if t["topic"] == chosen), None)
    if focused:
        return focused, "новое"
    gap = learn_aid.gap_first(fresh, status)
    if gap:
        return gap, "новое"
    gen_task = None
    if _gen_has(grade, subj["id"]):
        pool_ids = {t["id"] for t in pool}
        gen_done = _gen_count(done, grade, subj["id"])
        static_done = len([d for d in done if d in pool_ids])
        if gen_done < static_done or not fresh:
            gen_task = _gen_random(grade, subj["id"], done)
    if gen_task:
        return gen_task, "новое"
    if fresh:
        return fresh[0], "новое"
    return pool[0], "повтори"


def update_day_after_gap(conn, sid, grade, subject, topic):
    """В уже открытом плане меняем только не начатое базовое задание предмета."""
    day = config.today().isoformat()
    rows = conn.execute("SELECT slot, task_id FROM primary_day WHERE student_id = ? AND day = ? ORDER BY slot",
                        (sid, day)).fetchall()
    taken = {r["task_id"] for r in rows}
    pool = tasks_for(grade, subject)
    for slot, task_id in rows:
        task = get_task(task_id)
        if not task or task["grade"] != grade or task["subject"] != subject:
            continue
        if task["topic"] == topic or conn.execute(
                "SELECT 1 FROM primary_attempt WHERE student_id = ? AND task_id = ? AND created_at >= ? "
                "UNION ALL SELECT 1 FROM primary_review WHERE student_id = ? AND task_id = ? AND due <= ?",
                (sid, task_id, day, sid, task_id, day)).fetchone():
            return
        excluded = taken | _solved(conn, sid)
        replacement = next((t for t in pool if t["topic"] == topic and t["id"] not in excluded), None)
        if replacement:
            conn.execute("UPDATE primary_day SET task_id = ? WHERE student_id = ? AND day = ? AND slot = ?",
                         (replacement["id"], sid, day, slot))
        return


def _day_rows(conn, sid, grade, today, extra=0):
    """Задания дня фиксируются при первом заходе. extra — дополнительные слоты по кнопке «Ещё».

    Если после сохранения плана у класса появился новый предмет (например, физика у 7 класса),
    недостающий предмет добавляется новым слотом и не заменяет уже сохранённые задания.
    Предметы дня — day_subjects: чередующиеся остаются в плане с первого захода до конца дня.
    """
    day = today.isoformat()
    rows = conn.execute(
        "SELECT slot, task_id FROM primary_day WHERE student_id = ? AND day = ? ORDER BY slot",
        (sid, day)).fetchall()
    kept = {}
    for slot, task_id in rows:
        task = get_task(task_id)
        if task and task["grade"] == grade:
            kept[slot] = task
    due = _due_review(conn, sid, grade, today)
    subjects = day_subjects(grade, today, {t["subject"] for t in kept.values()}, {t["subject"] for t in due})
    if not subjects:
        return []
    base = len(subjects)
    extra = max(0, int(extra))
    want = base + extra
    stale = {slot: task_id for slot, task_id in rows if slot not in kept and slot < want}

    main_ids = [s["id"] for s in subjects]
    present_main = {t["subject"] for t in kept.values() if t["subject"] in main_ids}
    # Добираем только уже начатый план: пустой план собираем обычной ротацией.
    missing_main = [s for s in subjects if s["id"] not in present_main] if kept else []

    # Недостающие основные предметы ставим в свободные слоты основной части, а если их нет — в новые слоты после уже сохранённых.
    missing_slots = []
    free_main = [s for s in range(base) if s not in kept]
    next_slot = max(list(kept.keys()) + [want - 1], default=-1) + 1
    for subj in missing_main:
        if free_main:
            slot = free_main.pop(0)
        else:
            while next_slot in kept or any(ms == next_slot for ms, _ in missing_slots):
                next_slot += 1
            slot = next_slot
            next_slot += 1
        missing_slots.append((slot, subj))

    fill_slots = [s for s in range(want) if s not in kept and s not in {ms for ms, _ in missing_slots}]
    if not fill_slots and not missing_slots:
        return [kept[slot] for slot in sorted(kept)]

    offset = today.toordinal() % base
    for slot, task in sorted(kept.items()):
        if slot < base and task["subject"] in main_ids:
            offset = (main_ids.index(task["subject"]) - slot) % base
            break
    rot = subjects[offset:] + subjects[:offset]
    done = _solved(conn, sid)
    planned = {task["id"] for task in kept.values()}
    picks = dict(kept)

    def _store(slot, task):
        if slot in stale:
            conn.execute("DELETE FROM primary_day WHERE student_id = ? AND day = ? AND slot = ? AND task_id = ?",
                         (sid, day, slot, stale[slot]))
        cur = conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, ?, ?) "
                           "ON CONFLICT(student_id, day, slot) DO NOTHING", (sid, day, slot, task["id"]))
        if cur.rowcount == 0:
            row = conn.execute("SELECT task_id FROM primary_day WHERE student_id = ? AND day = ? AND slot = ?",
                               (sid, day, slot)).fetchone()
            task = get_task(row[0])
        planned.add(task["id"])
        picks[slot] = task

    # Сначала добираем предметы класса, которых в старом плане не было.
    for slot, subj in missing_slots:
        if slot in picks:
            continue
        available_due = [t for t in due if t["id"] not in planned]
        task, _ = _pick_subject(conn, sid, grade, subj, done | planned, available_due)
        if task and task["id"] not in planned:
            _store(slot, task)

    # Дозаполняем обычные дыры окна плана (в том числе если недостающий основной предмет подобрать не удалось).
    fill_slots = [s for s in range(want) if s not in picks]
    for slot in fill_slots:
        if slot in picks:
            continue
        available_due = [t for t in due if t["id"] not in planned]
        task = None
        for k in range(base if slot >= base else 1):
            subj = rot[(slot + k) % base]
            # Не даём обычной дозаполненной дыре занять предмет, который ещё добираем как основной.
            if any(s["id"] == subj["id"] and ms not in picks for ms, s in missing_slots):
                continue
            task, _ = _pick_subject(conn, sid, grade, subj, done | planned, available_due)
            if task and task["id"] not in planned:
                break
            task = None
        else:
            if slot >= base:
                continue
            # Для основной дыры лучше взять любой свободный предмет, чем оставить пустоту.
            for subj in rot:
                if any(s["id"] == subj["id"] and ms not in picks for ms, s in missing_slots):
                    continue
                task, _ = _pick_subject(conn, sid, grade, subj, done | planned, available_due)
                if task and task["id"] not in planned:
                    break
                task = None
            else:
                continue
        if task is None:
            continue
        _store(slot, task)

    return [picks[slot] for slot in sorted(picks)]


def _solved_on(conn, sid, today):
    prefix = today.isoformat()
    return {r[0] for r in conn.execute(
        "SELECT DISTINCT task_id FROM primary_attempt WHERE student_id = ? AND ok = 1 AND created_at LIKE ?",
        (sid, prefix + "%"))}


def today_plan(conn, sid, grade, today=None, extra=0):
    """План дня: теория (если не прочитана) и задания, до 15 минут на предмет.

    extra — сколько дополнительных заданий сверх базовых (по одному на предмет класса; кнопка «Ещё»).
    """
    today = today or config.today()
    solved_today = _solved_on(conn, sid, today)
    due = _due_review(conn, sid, grade, today)
    subjects = subjects_for(grade)
    seen = {}
    gap_status = {}
    for subj in subjects:
        eid = exam_id_of(grade, subj["id"])
        seen[eid] = theory.seen_keys(conn, sid, eid)
        gap_status[eid] = learn_aid.status_map(conn, sid, learn_aid.school_scope(grade, subj["id"], False))
    items = []
    used = {s["id"]: 0 for s in subjects}
    planned_topics = set()
    groups = {}
    extra_groups = {}
    rows = _day_rows(conn, sid, grade, today, extra=extra)
    main_seen = set()
    main_ids = {s["id"] for s in subjects}
    for slot, task in enumerate(rows):
        subject = task["subject"]
        subj = SUBJECT_BY_ID[subject]
        is_main = subject in main_ids and subject not in main_seen
        if is_main:
            main_seen.add(subject)
        over = not is_main
        section = extra_groups if over else groups
        if subject not in section:
            section[subject] = {"subject": subject, "subject_title": subj["title"], "emoji": subj["emoji"],
                                "theory": None, "tasks": [], "done": True, "over": over, "minutes": 0}
        group = section[subject]
        eid = exam_id_of(grade, subject)
        tkey = theory_key_of(task)
        th = theory.get(eid, tkey) if tkey else None
        topic_mark = (eid, tkey)
        if (th and not group["theory"] and str(tkey) not in seen[eid] and topic_mark not in planned_topics
                and used[subject] + th["minutes"] <= SUBJECT_DAY_MINUTES):
            planned_topics.add(topic_mark)
            lesson = {
                "kind": "theory", "id": "th-%s-%s" % (subject, tkey),
                "exam_id": eid, "key": tkey, "topic": th["topic"], "minutes": th["minutes"],
                "done": False, "why": "разобраться", "subject": subject,
                "subject_title": subj["title"], "emoji": subj["emoji"],
                "prompt": "Разобраться: %s" % th["topic"], "over": over,
                "href": "/u2/learn/%s/%s" % (eid, tkey),
            }
            items.append(lesson)
            group["theory"] = lesson
            group["minutes"] += lesson["minutes"]
            used[subject] += lesson["minutes"]
        done = task["id"] in solved_today
        why = "готово" if done else next(("повтори" for t in due if t["id"] == task["id"]), None)
        if why is None:
            why = "пробел" if gap_status[eid].get(task["topic"]) == "gap" else "новое"
        item = {
            **public(task), "kind": "task", "why": why, "done": done,
            "subject_title": subj["title"], "emoji": subj["emoji"], "minutes": TASK_MINUTES,
            "over": over, "href": "/u2/p/%s/%s" % (subject, task["id"]),
        }
        items.append(item)
        group["tasks"].append(item)
        group["done"] = group["done"] and done
        group["minutes"] += TASK_MINUTES
        used[subject] += TASK_MINUTES
    recommended = [it for it in items if not it["over"]]
    extra_items = [it for it in items if it["over"]]
    tasks = [it for it in recommended if it["kind"] == "task"]
    goal = len(tasks)
    done_n = sum(it["done"] for it in tasks)
    minutes_total = sum(it["minutes"] for it in recommended)
    return {"items": items, "recommended": recommended, "extra_items": extra_items,
            "groups": list(groups.values()), "extra_groups": list(extra_groups.values()),
            "done": done_n, "goal": goal, "finished": done_n >= goal and goal > 0,
            "used": used, "extra": extra, "minutes_total": minutes_total}


def day_extra(conn, sid, today=None, grade=None):
    """Сколько дополнительных слотов уже взято кнопкой «Ещё»: все строки дня сверх базовых — по одному
    на предмет дня (day_subjects). Без класса берём его из карточки ученика."""
    today = today or config.today()
    if grade is None:
        row = conn.execute("SELECT grade FROM users WHERE id = ?", (sid,)).fetchone()
        grade = row[0] if row else None
    rows = conn.execute("SELECT task_id FROM primary_day WHERE student_id = ? AND day = ?",
                        (sid, today.isoformat())).fetchall()
    kept = {t["subject"] for t in (get_task(r[0]) for r in rows) if t and t["grade"] == grade}
    return max(0, len(rows) - len(day_subjects(grade, today, kept)))


def first_open_for_theory(conn, sid, grade, subject, key):
    """Первое нерешённое задание темы; если все решены — первое задание темы."""
    done = _solved(conn, sid)
    pool = [t for t in tasks_for(grade, subject) if theory_key_of(t) == int(key)]
    return next((t for t in pool if t["id"] not in done), pool[0] if pool else None)


def hint_for(task):
    # конкретная подсказка задания (если она не выдаёт ответ) важнее общей фразы
    own = str(task.get("hint") or "").strip()
    if task.get("subject") in ("russian", "inf"):
        answers = (str(a).strip().casefold() for a in task["accept"])
        if own and not any(a and a in own.casefold() for a in answers):
            return own
        return "Найди правило по этой теме в «Разобраться» и сравни свой случай с примером."
    if own and own.lower() not in {str(a).strip().lower() for a in task.get("accept", [])}:
        return own
    if task.get("subject") in ("chem", "phys"):
        return "Перечитай «Разобраться»: проверь формулу, единицы и коэффициенты."
    answer = str(task["accept"][0])
    explain = task["explain"]
    if answer and answer in explain:
        return "Посмотри на числа в условии и проверь действие."
    return explain


def groups(grade, subject, solved, seen=()):
    keys = topic_keys(grade, subject)
    tasks_by_topic = {}
    for t in tasks_for(grade, subject):
        topic = t["topic"]
        tasks_by_topic.setdefault(topic, []).append({
            **public(t), "done": t["id"] in solved, "theory_key": keys[topic],
        })

    out = []
    eid = exam_id_of(grade, subject)
    for topic, tasks in tasks_by_topic.items():
        key = keys[topic]
        lesson = theory.get(eid, key)
        done = sum(t["done"] for t in tasks)
        total = len(tasks)
        next_task = next((t for t in tasks if not t["done"]), tasks[0])
        out.append({
            "topic": topic, "tasks": tasks, "exam_id": eid, "theory_key": key, "has_theory": bool(lesson),
            "theory": {"href": f"/u2/learn/{eid}/{key}", "seen": str(key) in seen,
                       "minutes": lesson["minutes"]} if lesson else None,
            "done": done, "total": total, "pct": round(100 * done / total) if total else 0,
            "state": "done" if done == total else "progress" if done else "new",
            "next_id": next_task["id"],
        })
    return out


def summary(conn, sid, grade):
    solved = _solved(conn, sid)
    subjects = []
    for subj in subjects_for(grade):
        pool = tasks_for(grade, subj["id"])
        subjects.append({**subj, "done": sum(1 for t in pool if t["id"] in solved), "total": len(pool)})
    recent = []
    for r in conn.execute(
            "SELECT task_id, ok FROM primary_attempt WHERE student_id = ? ORDER BY id DESC LIMIT 5", (sid,)):
        t = get_task(r["task_id"])
        if not t or t["grade"] != grade:
            continue
        recent.append({"prompt": t["prompt"], "ok": bool(r["ok"]), "topic": t["topic"],
                       "title": SUBJECT_BY_ID[t["subject"]]["title"]})
    return {"subjects": subjects, "recent": recent}


def subject_view(conn, sid, grade, subject_id):
    subj = SUBJECT_BY_ID.get(subject_id)
    if not subj:
        return None
    solved = _solved(conn, sid)
    seen = theory.seen_keys(conn, sid, exam_id_of(grade, subject_id))
    topics = groups(grade, subject_id, solved, seen)
    done = sum(g["done"] for g in topics)
    total = sum(g["total"] for g in topics)
    chosen = focus_topic(conn, sid, grade, subject_id)
    resume_order = sorted(topics, key=lambda group: group["topic"] != chosen)
    resume = None
    for state, action in (("progress", "Продолжить"), ("new", "Начать")):
        group = next((g for g in resume_order if g["state"] == state), None)
        if group:
            topic = group["topic"]
            resume = {"href": f"/u2/p/{subject_id}/{group['next_id']}", "topic": topic,
                      "label": f"{action}: {topic}"}
            break
    return {"subject": subj, "groups": topics, "done": done, "total": total,
            "pct": round(100 * done / total) if total else 0, "resume": resume}


def answer(conn, sid, task, given, why=""):
    ok = check(task, given)
    scope = learn_aid.school_scope(task["grade"], task["subject"], False)
    note = record(conn, sid, task, ok, given, scope=scope, why=why)
    offer = False
    tkey = theory_key_of(task)
    if tkey:
        offer = theory.note_answer(conn, sid, exam_id_of(task["grade"], task["subject"]), tkey, ok)
    nxt = next_open(task["grade"], task["subject"], task["id"], _solved(conn, sid))
    return ok, nxt, note, offer


def next_open(grade, subject, current_id, solved):
    if current_id.startswith("gen-"):
        nxt = _gen_random(grade, subject, set(solved) | {current_id}, tries=6)
        if nxt:
            return nxt
        for t in _course_tasks(grade, subject):
            if t["id"] not in solved:
                return t
        return None
    pool = _course_tasks(grade, subject)
    ids = [t["id"] for t in pool]
    if current_id not in ids:
        task = get_task(current_id)
        if task and task.get("format") and task["grade"] == grade and task["subject"] == subject:
            topic_pool = [t for t in pool if t["topic"] == task["topic"]]
            nxt = next((t for t in topic_pool if t["id"] not in solved and t["id"] != current_id), None)
            if nxt:
                return nxt
            nxt = next((t for t in pool if t["id"] not in solved and t["id"] != current_id), None)
            if nxt:
                return nxt
        return None
    rest = pool[ids.index(current_id) + 1:]
    for t in rest:
        if t["id"] not in solved:
            return t
    return rest[0] if rest else None


def counts():
    out = {}
    for t in TASKS:
        key = (t["grade"], t["subject"])
        out[key] = out.get(key, 0) + 1
    return out


def _arith(expr):
    tree = ast.parse(expr, mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.USub, ast.UAdd,
                                 ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)):
            raise ValueError(expr)
    return eval(compile(tree, "<expr>", "eval"), {"__builtins__": {}})


def _validate():
    seen = set()
    for t in TASKS:
        if t["id"] in seen:
            raise RuntimeError("дубль id: " + t["id"])
        seen.add(t["id"])
        if t["grade"] not in (5, 6, 7, 8) or t["subject"] not in SUBJECT_BY_ID:
            raise RuntimeError(t["id"])
        school_formats.validate(t, norm)
        if not t["prompt"] or not t["explain"] or not t["accept"]:
            raise RuntimeError(t["id"])
        if t["choices"] and t["accept"][0] not in t["choices"]:
            raise RuntimeError("ответ не среди кнопок: " + t["id"])
        if t["choices"] and len({norm(c, keep_punct=needs_punct(t)) for c in t["choices"]}) != len(t["choices"]):
            raise RuntimeError("кнопки совпадают: " + t["id"])
        if not check(t, t["accept"][0]) or check(t, "___нет___"):
            raise RuntimeError("проверка ответа сломана: " + t["id"])
        if t.get("figure") and not figure_ok(t["figure"]):
            raise RuntimeError("рисунок не прошёл проверку: " + t["id"])
        if "expr" in t:
            got = _arith(t["expr"])
            ok_expr = False
            for a in t["accept"]:
                s = str(a).replace(",", ".").replace("−", "-").replace("–", "-")
                try:
                    if abs(float(got) - float(s)) < 1e-9:
                        ok_expr = True
                        break
                except ValueError:
                    if str(got) == str(a):
                        ok_expr = True
                        break
            if not ok_expr:
                raise RuntimeError("пример не сходится: %s (%s → %s, ждут %s)" % (t["id"], t["expr"], got, t["accept"]))
    short = {"geom": {8: 24}, "chem": {8: 20}, "phys": {7: 20, 8: 20}, "eng": {5: 6, 6: 6, 7: 6, 8: 6},
             "bio": {5: 6, 6: 6, 7: 6}, "geo": {5: 6, 6: 6, 7: 6}, "inf": {5: 6, 6: 6, 7: 6, 8: 20},
             "hist": {5: 6, 6: 6, 7: 6}, "lit": {5: 6, 6: 6, 7: 6}, "soc": {5: 6, 6: 6, 7: 6}}
    for grade in (5, 6, 7, 8):
        for subj in SUBJECT_BY_ID:
            tasks = tasks_for(grade, subj)
            n = len(tasks)
            topics = Counter(t["topic"] for t in tasks)
            if subj in short:
                per = short[subj].get(grade)
                if per is None:
                    if n:
                        raise RuntimeError("%s есть только в %s: %s заданий в %s классе"
                                           % (subj, _grades_line(short[subj]), n, grade))
                    continue
                if any(size != per for size in topics.values()):
                    raise RuntimeError("мало контента %s %s: %s заданий, %s тем (нужно по %s на тему)"
                                       % (grade, subj, n, len(topics), per))
                continue
            if n < 24 or len(topics) < 4:
                raise RuntimeError("мало контента %s %s: %s заданий, %s тем" % (grade, subj, n, len(topics)))


def _grades_line(grades):
    """«8 классе», «7–8 классах» — для сообщения о предмете, который есть не во всех классах."""
    grades = sorted(grades)
    if len(grades) == 1:
        return "%d классе" % grades[0]
    if grades == list(range(grades[0], grades[-1] + 1)):
        return "%d–%d классах" % (grades[0], grades[-1])
    return "%s классах" % ", ".join(map(str, grades))


_validate()
