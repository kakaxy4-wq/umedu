"""Младший путь umedu: 5–8 класс без ОГЭ/ЕГЭ.

Математика и русский во всех классах, геометрия — в 8 классе (предмет появляется в плане дня, «Уроках»
и «Я» только тогда, когда у класса есть его задания: subjects_for). Ответы в тех же таблицах, что у 3–4 класса
(primary_attempt / primary_review / primary_day), id заданий не пересекаются.
Теория «Разобраться» и правило двух ошибок — через app.theory.
Лимит 15 минут на предмет — рекомендация: план дня этой длины, кнопка «Ещё» даёт практику сверх плана.
"""
import ast
import math
import re
import xml.etree.ElementTree as ET
from datetime import timedelta

from . import config, game, theory
from .content.junior_gen import count_solved as _gen_count
from .content.junior_gen import has_kinds as _gen_has
from .content.junior_gen import make_random as _gen_random
from .content.junior_gen import task_by_id as _gen_task
from .content.junior_tasks import TASKS

REVIEW_INTERVALS = [1, 3, 7, 14]
SUBJECT_DAY_MINUTES = 15
TASK_MINUTES = 3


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
)
SUBJECT_BY_ID = {s["id"]: s for s in SUBJECTS}
BY_ID = {t["id"]: t for t in TASKS}
# id предмета → слово в id теории и в ссылке (jr-math-8, jr-geom-8, jr-phys-8, jr-chem-8, jr-rus-8);
# _SUBJECT_BY_SLUG — обратный
_EXAM_SLUG = {"math": "math", "russian": "rus", "geom": "geom", "phys": "phys", "chem": "chem"}
_SUBJECT_BY_SLUG = {v: k for k, v in _EXAM_SLUG.items()}

# Как у начальной школы: ОГЭ, Python, игры и модели скрыты.
from .primary import hidden_path  # noqa: F401  — тот же список путей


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


def subjects_for(grade):
    """Предметы, у которых есть задания этого класса, в порядке плана дня. Геометрия — только там, где
    есть её задания (8 класс); в 5–7 её нет ни в плане, ни в «Уроках», ни в «Я»."""
    return tuple(s for s in SUBJECTS if tasks_for(grade, s["id"]))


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
    if task.get("figure") and figure_ok(task["figure"]):
        out["figure"] = task["figure"]   # в шаблон идёт через |safe — поэтому только после figure_ok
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


# Рисунок к заданию — статический SVG из нашего банка (stroke="currentColor", масштаб через CSS).
# Ученик это поле не вводит, но в шаблон оно попадает как готовая разметка, поэтому белый список строгий:
# только теги ниже, без script / foreignObject / use / image / style-элемента, обработчиков on*, href
# и javascript:. Корень — <svg xmlns viewBox>; без width/height (они не запрещены, но и не нужны).
_FIGURE_NS = "http://www.w3.org/2000/svg"
_FIGURE_TAGS = frozenset(("svg", "g", "line", "polyline", "polygon", "circle", "ellipse", "rect", "path",
                          "text", "title", "desc"))
_FIGURE_URL_ATTRS = frozenset(("href", "src"))


def _js_free(value):
    """«javascript:» ищем без пробелов и управляющих символов: браузеры их в схеме ссылки игнорируют."""
    return "javascript:" not in re.sub(r"[\s\x00-\x1f\x7f]+", "", str(value or "")).lower()


def _viewbox_ok(vb):
    parts = re.split(r"[\s,]+", str(vb or "").strip())
    if len(parts) != 4:
        return False
    try:
        x, y, w, h = (float(p) for p in parts)
    except ValueError:
        return False
    return all(math.isfinite(v) for v in (x, y, w, h)) and w != 0 and h != 0


def _qname(name):
    """'{пространство}локальное-имя' → (пространство, локальное-имя); без пространства → ('', name)."""
    if name.startswith("{"):
        ns, _, local = name[1:].partition("}")
        return ns, local
    return "", name


def figure_ok(svg):
    """True, только если это безопасный статический SVG с корнем <svg xmlns viewBox>. Никогда не бросает.
    Строка попадает в HTML как есть (|safe), поэтому проверяем и то, как её разберёт HTML-парсер:
    корень без префикса (<svg:svg> он не узнает), только теги из белого списка — «выбивающие» из SVG
    HTML-теги (p, div, br…) в него не входят."""
    s = str(svg or "").strip()
    # DOCTYPE/сущности/CDATA и инструкции обработки банку не нужны — не разбираем их вовсе
    if not s or "<!" in s or "<?" in s or not _js_free(s) or not re.match(r"<svg[\s>]", s):
        return False
    try:
        root = ET.fromstring(s)
    except (ET.ParseError, ValueError):
        return False
    if root.tag != "{%s}svg" % _FIGURE_NS or not _viewbox_ok(root.get("viewBox")):
        return False
    for el in root.iter():
        ns, name = _qname(el.tag if isinstance(el.tag, str) else "")
        if ns != _FIGURE_NS or name.lower() not in _FIGURE_TAGS:
            return False
        for k, v in el.attrib.items():
            attr = _qname(k)[1].lower()
            if attr.startswith("on") or attr in _FIGURE_URL_ATTRS or not _js_free(v):
                return False
    return True


def _solved(conn, sid):
    return {r[0] for r in conn.execute(
        "SELECT DISTINCT task_id FROM primary_attempt WHERE student_id = ? AND ok = 1", (sid,))}


def _due_review(conn, sid, grade):
    today = config.today().isoformat()
    due = []
    for r in conn.execute(
            "SELECT task_id, due FROM primary_review WHERE student_id = ? AND due <= ? ORDER BY due",
            (sid, today)):
        t = get_task(r[0])
        if t and t["grade"] == grade:
            due.append(t)
    return due


def _pick_subject(conn, sid, grade, subj, done, due):
    pool = tasks_for(grade, subj["id"])
    if not pool:
        return None, "новое"
    fresh = [t for t in pool if t["id"] not in done]
    rev = next((t for t in due if t["subject"] == subj["id"]), None)
    if rev:
        return rev, "повтори"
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


def _day_rows(conn, sid, grade, today, extra=0):
    """Задания дня фиксируются при первом заходе. extra — дополнительные слоты по кнопке «Ещё»."""
    day = today.isoformat()
    subjects = subjects_for(grade)
    if not subjects:
        return []
    base = len(subjects)
    want = base + max(0, int(extra))
    kept, stale = {}, {}
    for slot, task_id in conn.execute(
            "SELECT slot, task_id FROM primary_day WHERE student_id = ? AND day = ? AND slot < ? ORDER BY slot",
            (sid, day, want)):
        task = get_task(task_id)
        if task and task["grade"] == grade:
            kept[slot] = task
        else:
            stale[slot] = task_id
    if all(slot in kept for slot in range(want)):
        return [kept[slot] for slot in range(want)]

    offset = today.toordinal() % base
    # Продолжаем также план, начатый до появления ротации.
    for slot, task in kept.items():
        if slot < base:
            offset = (subjects.index(SUBJECT_BY_ID[task["subject"]]) - slot) % base
            break
    subjects = subjects[offset:] + subjects[:offset]
    done = _solved(conn, sid)
    due = _due_review(conn, sid, grade)
    planned = {task["id"] for task in kept.values()}
    picks = []
    for slot in range(want):
        task = kept.get(slot)
        if task is None:
            # У «Ещё» пробуем следующий предмет по кругу, если в этом кончились задания.
            available_due = [t for t in due if t["id"] not in planned]
            for k in range(base if slot >= base else 1):
                subj = subjects[(slot + k) % base]
                task, _ = _pick_subject(conn, sid, grade, subj, done | planned, available_due)
                if task and task["id"] not in planned:
                    break
            else:
                break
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
        picks.append(task)
    return picks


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
    due = _due_review(conn, sid, grade)
    subjects = subjects_for(grade)
    seen = {}
    for subj in subjects:
        eid = exam_id_of(grade, subj["id"])
        seen[eid] = theory.seen_keys(conn, sid, eid)
    items = []
    used = {s["id"]: 0 for s in subjects}
    planned_topics = set()
    groups = {}
    extra_groups = {}
    rows = _day_rows(conn, sid, grade, today, extra=extra)
    for slot, task in enumerate(rows):
        subject = task["subject"]
        subj = SUBJECT_BY_ID[subject]
        over = slot >= len(subjects)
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
        why = "готово" if done else next(("повтори" for t in due if t["id"] == task["id"]), "новое")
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
    """Сколько дополнительных слотов уже взято кнопкой «Ещё»: все строки дня сверх базовых
    (по одному на предмет класса — subjects_for). Без класса берём его из карточки ученика."""
    today = today or config.today()
    if grade is None:
        row = conn.execute("SELECT grade FROM users WHERE id = ?", (sid,)).fetchone()
        grade = row[0] if row else None
    n = conn.execute("SELECT COUNT(*) FROM primary_day WHERE student_id = ? AND day = ?",
                     (sid, today.isoformat())).fetchone()[0]
    return max(0, n - len(subjects_for(grade)))


def first_open_for_theory(conn, sid, grade, subject, key):
    """Первое нерешённое задание темы; если все решены — первое задание темы."""
    done = _solved(conn, sid)
    pool = [t for t in tasks_for(grade, subject) if theory_key_of(t) == int(key)]
    return next((t for t in pool if t["id"] not in done), pool[0] if pool else None)


def trailing_misses(conn, sid, task_id):
    n = 0
    for (ok,) in conn.execute(
            "SELECT ok FROM primary_attempt WHERE student_id = ? AND task_id = ? ORDER BY id DESC LIMIT 2",
            (sid, task_id)):
        if ok:
            break
        n += 1
    return n


def hint_for(task):
    if task.get("subject") in ("chem", "phys"):
        return "Перечитай «Разобраться»: проверь формулу, единицы и коэффициенты."
    answer = str(task["accept"][0])
    explain = task["explain"]
    if answer and answer in explain:
        if task.get("subject") == "russian":
            return "Перечитай правило в «Разобраться» и проверь, где нужен знак или буква."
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
        out.append({
            "topic": topic, "tasks": tasks, "exam_id": eid, "theory_key": key, "has_theory": bool(lesson),
            "theory": {"href": f"/u2/learn/{eid}/{key}", "seen": str(key) in seen,
                       "minutes": lesson["minutes"]} if lesson else None,
            "done": done, "total": total, "pct": round(100 * done / total),
            "state": "done" if done == total else "progress" if done else "new",
            "next_id": next((t["id"] for t in tasks if not t["done"]), tasks[0]["id"]),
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
    resume = None
    for state, action in (("progress", "Продолжить"), ("new", "Начать")):
        group = next((g for g in topics if g["state"] == state), None)
        if group:
            topic = group["topic"]
            resume = {"href": f"/u2/p/{subject_id}/{group['next_id']}", "topic": topic,
                      "label": f"{action}: {topic}"}
            break
    return {"subject": subj, "groups": topics, "done": done, "total": total,
            "pct": round(100 * done / total) if total else 0, "resume": resume}


def answer(conn, sid, task, given):
    ok = check(task, given)
    note = record(conn, sid, task, ok, given)
    offer = False
    tkey = theory_key_of(task)
    if tkey:
        offer = theory.note_answer(conn, sid, exam_id_of(task["grade"], task["subject"]), tkey, ok)
    nxt = next_open(task["grade"], task["subject"], task["id"], _solved(conn, sid))
    return ok, nxt, note, offer


def record(conn, sid, task, ok, given):
    conn.execute(
        "INSERT INTO primary_attempt (student_id, task_id, ok, given, created_at) VALUES (?, ?, ?, ?, ?)",
        (sid, task["id"], 1 if ok else 0, str(given or "")[:200], game.now_iso()))
    row = conn.execute("SELECT box, due FROM primary_review WHERE student_id = ? AND task_id = ?",
                       (sid, task["id"])).fetchone()
    if not ok:
        due = (config.today() + timedelta(days=1)).isoformat()
        conn.execute("INSERT INTO primary_review (student_id, task_id, box, due) VALUES (?, ?, 0, ?) "
                     "ON CONFLICT(student_id, task_id) DO UPDATE SET box = 0, due = excluded.due",
                     (sid, task["id"], due))
        return "Повторим завтра."
    if row and row["due"] <= config.today().isoformat():
        box = row["box"] + 1
        if box >= len(REVIEW_INTERVALS):
            conn.execute("DELETE FROM primary_review WHERE student_id = ? AND task_id = ?", (sid, task["id"]))
            return "Выучено — больше не повторяем."
        due = (config.today() + timedelta(days=REVIEW_INTERVALS[box])).isoformat()
        conn.execute("UPDATE primary_review SET box = ?, due = ? WHERE student_id = ? AND task_id = ?",
                     (box, due, sid, task["id"]))
        return "Повторим через %d дн." % REVIEW_INTERVALS[box]
    return None


def next_open(grade, subject, current_id, solved):
    if current_id.startswith("gen-"):
        nxt = _gen_random(grade, subject, set(solved) | {current_id}, tries=6)
        if nxt:
            return nxt
        for t in tasks_for(grade, subject):
            if t["id"] not in solved:
                return t
        return None
    pool = tasks_for(grade, subject)
    ids = [t["id"] for t in pool]
    if current_id not in ids:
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
    cnt = counts()
    # Новые предметы младшего пути: целые темы по N заданий. Пока заданий нет — пусто это норма.
    per_topic = {"geom": 24, "chem": 20, "phys": 20}
    for grade in (5, 6, 7, 8):
        for subj in SUBJECT_BY_ID:
            n = cnt.get((grade, subj), 0)
            topics = {x["topic"] for x in tasks_for(grade, subj)}
            if subj in per_topic:
                if subj in ("chem", "phys") and grade != 8:
                    if n:
                        raise RuntimeError("%s есть только в 8 классе: %s заданий в %s классе" % (subj, n, grade))
                    continue
                if n == 0:
                    continue
                if len(topics) < 1 or n != per_topic[subj] * len(topics):
                    raise RuntimeError("мало контента %s %s: %s заданий, %s тем (нужно по %s на тему)"
                                       % (grade, subj, n, len(topics), per_topic[subj]))
                continue
            if n < 24 or len(topics) < 4:
                raise RuntimeError("мало контента %s %s: %s заданий, %s тем" % (grade, subj, n, len(topics)))


_validate()
