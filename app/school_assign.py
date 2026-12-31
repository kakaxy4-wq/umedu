"""Задания по темам от учителя и родителя: школьный путь 3–8 классов (1.6.36).

Учитель выдаёт тему всему классу или одному ученику из своей группы, родитель — своему ребёнку. Задание —
строка в school_assignment: предмет и тема из программы класса, срок и короткий комментарий. Отдельного
журнала попыток нет: выполнение считается по существующим ответам primary_attempt после выдачи — сколько
разных заданий темы решено верно. Цель — три задания темы (в короткой теме меньше); тема может быть чисто
генераторной, как литературное чтение 4 класса, — тогда задания берёт генератор.

Оценок и процентов нет: «Ещё не начато», «Решено 1 из 3», «Выполнено». После срока невыполненное задание
остаётся на месте с пометкой «срок прошёл». Экзаменационный путь (9–11 классы и 8 класс на экзаменах) и
«задать номер домой» (app/teacher_lesson.py) здесь не участвуют — у них свои таблицы и маршруты.
"""
import re
import secrets
from datetime import date, timedelta

from . import config, game, junior, learn_aid, primary, students

TEACHER = "teacher"
PARENT = "parent"
TARGET = 3                     # сколько разных заданий темы нужно решить верно
NOTE_MAX = 140                 # комментарий учителя или родителя, символов
DUE_MAX_DAYS = 30              # срок — не дальше чем через месяц
DEFAULT_DUE_DAYS = 3           # срок в форме по умолчанию: через три дня
ISSUER_TITLE = {TEACHER: "учитель", PARENT: "родитель"}
ISSUER_GENITIVE = {TEACHER: "учителя", PARENT: "родителя"}  # «от учителя/родителя» в карточке ученика
ISSUER_FROM = {TEACHER: "От учителя", PARENT: "От родителя"}
MONTHS = ("", "января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
          "ноября", "декабря")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


class AssignError(ValueError):
    """Задание не выдаётся; текст ошибки показываем тому, кто выдавал."""


def _mod(st):
    """Модуль школьного пути ученика: primary для 3–4 классов, junior для младшего пути 5–8; иначе None —
    экзаменационный путь, ему задания по темам не выдаются."""
    st = st or {}
    if students.is_primary_grade(st.get("grade")):
        return primary
    if students.is_junior_path(st):
        return junior
    return None


def _mod_for_grade(grade):
    if students.is_primary_grade(grade):
        return primary
    if config.UMEDU2 and not config.CHEM_SITE and grade in students.JUNIOR_GRADE_NUMS:
        return junior
    return None


def _topics(mod, grade, subject):
    """Темы предмета класса: темы банка в его порядке, у начальной школы дальше — темы видов генератора,
    которых в статике нет (например, литературное чтение 4 класса)."""
    topics = learn_aid.topics_of(mod, grade, subject)
    if mod is primary:
        topics += [primary._GEN_TOPICS[k] for k in primary._GEN_KINDS.get((grade, subject), ())
                   if k in primary._GEN_TOPICS]
    return list(dict.fromkeys(topics))


def catalog(grade):
    """Предметы и темы программы класса 3–8 в порядке плана дня: [{"id", "title", "emoji", "topics"}].
    Вне школьного пути — пустой список."""
    mod = _mod_for_grade(grade)
    if mod is None:
        return []
    return [{**s, "topics": _topics(mod, grade, s["id"])} for s in mod.subjects_for(grade)]


def clean_note(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()[:NOTE_MAX].rstrip()


def _valid_due(due_day, today):
    due_day = str(due_day or "").strip()
    if not _DAY.fullmatch(due_day):
        return False
    try:
        due = date.fromisoformat(due_day)
    except ValueError:
        return False
    return today <= due <= today + timedelta(days=DUE_MAX_DAYS)


def _check_topic(grade, subject, topic):
    """Предмет и тема — только из программы класса (allowlist catalog), сырой ввод в базу не попадает."""
    entry = next((s for s in catalog(grade) if s["id"] == subject), None)
    if entry is None:
        raise AssignError("В программе %d класса нет такого предмета." % grade)
    if topic not in entry["topics"]:
        raise AssignError("Такой темы нет в программе %d класса." % grade)


def create_for_student(conn, issuer_role, issuer_id, st, subject, topic, due_day, note="", batch_id=""):
    """Выдать задание ученику. Проверяет ученика, тему и срок; неверное — AssignError, в базу ничего не пишет.
    Возвращает id задания. Вызывать внутри `with conn`."""
    st = st or {}
    if not st or not st.get("active") or st.get("guest"):
        raise AssignError("Ученик в архиве — задание ему не выдать.")
    if issuer_role not in ISSUER_TITLE:
        raise AssignError("Неизвестно, кто задаёт: учитель или родитель.")
    if _mod(st) is None:
        raise AssignError("Задания по темам выдаются ученикам 3–8 классов на школьном пути.")
    grade = st["grade"]
    _check_topic(grade, subject, topic)
    today = config.today()
    if not _valid_due(due_day, today):
        raise AssignError("Срок — дата от сегодняшней и не дальше чем на месяц.")
    cur = conn.execute(
        "INSERT INTO school_assignment (batch_id, issuer_role, issuer_id, student_id, grade, subject, topic, "
        "due_day, note, created_day, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (str(batch_id or ""), issuer_role, issuer_id, st["id"], grade, subject, topic, str(due_day).strip(),
         clean_note(note), today.isoformat(), game.now_iso()))
    return cur.lastrowid


def create_for_teacher_class(conn, teacher_id, students_list, grade, subject, topic, due_day, note=""):
    """Задание всем ученикам класса из списка — активным и на школьном пути 3–8 — с общим batch_id: у учителя
    они лягут в одну карточку. Возвращает список id; если подходящих учеников нет — AssignError."""
    roster = [st for st in students_list
              if st.get("grade") == grade and st.get("active") and not st.get("guest") and _mod(st)]
    if not roster:
        raise AssignError("В группе нет учеников %d класса, которым можно выдать задание." % grade)
    _check_topic(grade, subject, topic)
    if not _valid_due(due_day, config.today()):
        raise AssignError("Срок — дата от сегодняшней и не дальше чем на месяц.")
    batch_id = secrets.token_hex(8)
    return [create_for_student(conn, TEACHER, teacher_id, st, subject, topic, due_day, note, batch_id)
            for st in roster]


def archive_assignment(conn, issuer_role, issuer_id, assignment_id=None, batch_id=None, student_id=None):
    """Снять задание: archived = 1 только у строк этого учителя или родителя — по batch_id (вся выдача)
    или по id. student_id сужает до одного ребёнка. Возвращает число снятых строк: 0 — таких заданий
    у него нет."""
    sql = ("UPDATE school_assignment SET archived = 1 WHERE archived = 0 AND issuer_role = ? AND issuer_id = ?"
           " AND %s = ?" % ("batch_id" if batch_id else "id"))
    args = [issuer_role, issuer_id, batch_id if batch_id else assignment_id]
    if student_id is not None:
        sql += " AND student_id = ?"
        args.append(student_id)
    return conn.execute(sql, args).rowcount


def get_for_student(conn, sid, assignment_id):
    """Задание ученика по id — не снятое; чужое, снятое или которого нет — None."""
    row = conn.execute("SELECT * FROM school_assignment WHERE id = ? AND student_id = ? AND archived = 0",
                       (assignment_id, sid)).fetchone()
    return dict(row) if row else None


def target_for(mod, grade, subject, topic):
    """Сколько разных заданий темы нужно решить: три; в короткой теме — сколько в ней статических заданий;
    теме только из генератора хватает трёх."""
    if grade == 3:
        n = primary.base_task_count(grade, subject, topic)
    else:
        n = sum(1 for t in mod.tasks_for(grade, subject) if t["topic"] == topic)
    return min(TARGET, n) if n else TARGET


def _in_topic(task, a):
    return bool(task) and task["grade"] == a["grade"] and task["subject"] == a["subject"] and task["topic"] == a["topic"]


def solved_ids(conn, a, mod):
    """Разные задания темы, решённые верно с момента выдачи (created_at обеих таблиц — game.now_iso(),
    поэтому ответ той же секунды тоже считается)."""
    return {tid for (tid,) in conn.execute(
        "SELECT DISTINCT task_id FROM primary_attempt WHERE student_id = ? AND ok = 1 AND created_at >= ?",
        (a["student_id"], a["created_at"])) if _in_topic(mod.get_task(tid), a)}


def status_title(status, solved, target):
    if status == "done":
        return "Выполнено"
    return "Решено %d из %d" % (solved, target) if status == "in_progress" else "Ещё не начато"


def due_label(due_day, today, short=False):
    """«срок прошёл», «на сегодня», «до 29.12» (short — ученику) или «до 29 декабря» (родителю и учителю)."""
    day = today.isoformat()
    if due_day < day:
        return "срок прошёл"
    if due_day == day:
        return "на сегодня"
    due = date.fromisoformat(due_day)
    return "до %d.%02d" % (due.day, due.month) if short else "до %d %s" % (due.day, MONTHS[due.month])


def _view(conn, a, mod, today, issuer_title):
    solved = len(solved_ids(conn, a, mod))
    target = target_for(mod, a["grade"], a["subject"], a["topic"])
    status = "done" if solved >= target else ("in_progress" if solved else "pending")
    subj = mod.SUBJECT_BY_ID.get(a["subject"]) or {}
    return {**a, "subject_title": subj.get("title", a["subject"]), "emoji": subj.get("emoji", ""),
            "issuer_title": issuer_title, "solved": solved, "target": target, "status": status,
            "status_title": status_title(status, solved, target),
            "overdue": status != "done" and a["due_day"] < today.isoformat(),
            "due_label": due_label(a["due_day"], today, short=True), "due_text": due_label(a["due_day"], today)}


def _open(conn, sid, mod, today):
    """Неснятые задания ученика: у кого срок ближе — раньше, при одном сроке — выданные позже."""
    out = []
    for r in conn.execute("SELECT * FROM school_assignment WHERE student_id = ? AND archived = 0 "
                          "ORDER BY due_day, id DESC", (sid,)):
        out.append(_view(conn, dict(r), mod, today, ISSUER_GENITIVE.get(r["issuer_role"], "")))
    return out


def _plural(n, one, few, many):
    n10, n100 = n % 10, n % 100
    return one if n10 == 1 and n100 != 11 else (few if 2 <= n10 <= 4 and not 12 <= n100 <= 14 else many)


def student_open(conn, st, today=None):
    """Невыполненные задания ученика для «Сегодня»: {"title", "rows", "count_word"} или None — не школьный
    путь либо заданий нет. title — «Задания от учителя», «от родителя» или «от учителя и родителя» по составу."""
    mod = _mod(st)
    if mod is None:
        return None
    today = today or config.today()
    rows = [it for it in _open(conn, st["id"], mod, today) if it["status"] != "done"]
    if not rows:
        return None
    roles = {it["issuer_role"] for it in rows}
    title = ("Задания от учителя и родителя" if len(roles) == 2
             else "Задания от учителя" if roles == {TEACHER} else "Задания от родителя")
    return {"title": title, "rows": rows,
            "count_word": _plural(len(rows), "задание", "задания", "заданий")}


def teacher_view(conn, teacher_id, students_list=None, today=None):
    """Выданные учителем задания карточками: одна выдача (общий batch_id) — одна карточка класса.

        [{"batch_id", "ids", "subject", "subject_title", "emoji", "topic", "grade", "due_day", "due_text",
          "overdue", "note", "total", "done", "open", "summary",
          "students": [{"id", "name", "status", "status_title", "overdue"}]}]

    done — сколько учеников выполнили, summary — «Выполнили 2 из 3» (одному ученику — его статус).
    Открытые карточки раньше выполненных, внутри — по сроку. students_list — имена учеников группы;
    кого в нём нет (архив), ищем в users."""
    today = today or config.today()
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM school_assignment WHERE issuer_role = ? AND issuer_id = ? AND archived = 0 ORDER BY id",
        (TEACHER, teacher_id))]
    if not rows:
        return []
    names = {st["id"]: st["display_name"] for st in (students_list or [])}
    missing = {r["student_id"] for r in rows} - set(names)
    if missing:
        for r in conn.execute("SELECT id, display_name FROM users WHERE id IN (%s)" % ",".join("?" * len(missing)),
                              tuple(missing)):
            names[r["id"]] = r["display_name"]
    groups, mods, out = {}, {}, []
    for a in rows:
        groups.setdefault(a["batch_id"] or "a%d" % a["id"], []).append(a)
    for group in groups.values():
        first = group[0]
        if first["grade"] not in mods:
            mods[first["grade"]] = _mod_for_grade(first["grade"])
        mod = mods[first["grade"]]
        if mod is None:
            continue
        subj = mod.SUBJECT_BY_ID.get(first["subject"]) or {}
        items = [_view(conn, a, mod, today, ISSUER_TITLE[TEACHER]) for a in group]
        items.sort(key=lambda it: names.get(it["student_id"], "").lower())
        done, total = sum(1 for it in items if it["status"] == "done"), len(items)
        out.append({"batch_id": first["batch_id"], "id": first["id"], "ids": [it["id"] for it in items],
                    "subject": first["subject"], "subject_title": subj.get("title", first["subject"]),
                    "emoji": subj.get("emoji", ""), "topic": first["topic"], "grade": first["grade"],
                    "due_day": first["due_day"], "due_text": due_label(first["due_day"], today),
                    "overdue": any(it["overdue"] for it in items), "note": first["note"],
                    "total": total, "done": done, "open": done < total,
                    "summary": items[0]["status_title"] if total == 1 else "Выполнили %d из %d" % (done, total),
                    "students": [{"id": it["student_id"], "name": names.get(it["student_id"], "Ученик"),
                                  "status": it["status"], "status_title": it["status_title"],
                                  "overdue": it["overdue"]} for it in items]})
    out.sort(key=lambda g: (not g["open"], g["due_day"], -max(g["ids"])))
    return out


def parent_view(conn, st, parent_id=None, today=None):
    """Задания ребёнка для кабинета родителя или None — не школьный путь 3–8.

        {"rows": [...], "catalog": [...], "due_day": "YYYY-MM-DD", "min_day", "max_day", "form": bool}

    rows — все неснятые задания (от учителя и от родителя), открытые раньше выполненных; у заданий этого
    родителя issuer_title «От вас» и can_cancel. catalog — предметы и темы класса для формы, due_day — срок
    по умолчанию (через три дня). form — показывать ли форму выдачи: в кабинете родителя да, на странице
    по секретной ссылке (parent_id None) — нет."""
    mod = _mod(st)
    if mod is None:
        return None
    today = today or config.today()
    rows = []
    for r in conn.execute("SELECT * FROM school_assignment WHERE student_id = ? AND archived = 0 "
                          "ORDER BY due_day, id DESC", (st["id"],)):
        a = dict(r)
        mine = a["issuer_role"] == PARENT and a["issuer_id"] == parent_id
        item = _view(conn, a, mod, today, "От вас" if mine else ISSUER_FROM.get(a["issuer_role"], ""))
        item["can_cancel"] = mine
        rows.append(item)
    rows.sort(key=lambda it: (it["status"] == "done", it["due_day"], -it["id"]))
    return {"rows": rows, "catalog": catalog(st["grade"]),
            "due_day": (today + timedelta(days=DEFAULT_DUE_DAYS)).isoformat(),
            "min_day": today.isoformat(), "max_day": (today + timedelta(days=DUE_MAX_DAYS)).isoformat(),
            "form": parent_id is not None}


def next_task_for_assignment(conn, st, a):
    """Задание темы для кнопки «Решать»: статическое, которое ученик ещё не решал верно (первое по банку);
    когда вся статика решена или её нет (литературное чтение) — задание генератора этой темы, не из решённых;
    совсем ничего — повтор: первое статическое задание темы или любая карточка генератора. None — темы
    в банке больше нет."""
    mod = _mod(st)
    if mod is None:
        return None
    grade, subject, topic = a["grade"], a["subject"], a["topic"]
    solved = {r[0] for r in conn.execute(
        "SELECT DISTINCT task_id FROM primary_attempt WHERE student_id = ? AND ok = 1", (st["id"],))}
    pool = [t for t in mod.tasks_for(grade, subject) if t["topic"] == topic]
    fresh = next((t for t in pool if t["id"] not in solved), None)
    if fresh:
        return fresh
    if mod is primary:
        kinds = tuple(k for k in primary._GEN_KINDS.get((grade, subject), ()) if primary._GEN_TOPICS.get(k) == topic)
        if kinds:
            task = primary._gen_random(grade, subject, solved, kinds=kinds) \
                or primary._gen_random(grade, subject, (), kinds=kinds)
            if task:
                return task
    return pool[0] if pool else None
