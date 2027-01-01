"""Начальная школа в umedu: 3 и 4 класс.

Работает только при CQ_UMEDU2 и не на сайте химии. ОГЭ, Python, игры и модели
этому ученику не показываем. Ответы лежат в primary_attempt и не входят в прогноз экзамена.

Оба класса идут по программе (curriculum: «Школа России»). Ученик и родитель выбирают,
что сейчас проходят в школе (primary_pref); план дня, «Ещё», «Тренировать эту тему»
и «Дальше» после ответа берут задания этой темы — у генератора её видов, а у темы
только из статики (окружающий мир 3 класса) — у её статических заданий. Пока тему
не выбрали, идёт тема по умолчанию: у 4 класса — первой темы текущей четверти,
у 3 класса — первой темы с новыми заданиями на уровне ученика.

Литературное чтение есть только у 4 класса, статических заданий у него нет — только карточки
генератора-банка (primary_lit_banks): поэтому цель дня 4 класса — 4 задания, а пустой статический
пул предмета не считается ошибкой (задания берёт генератор, когда всё решено — повтор).
"""
import ast
import re
from datetime import timedelta

from . import school_formats
from . import config, game, learn_aid, primary_difficulty, theory
from .content import curriculum
from .content.primary_gen import KINDS_BY_SUBJECT as _GEN_KINDS
from .content.primary_gen import TOPICS as _GEN_TOPICS
from .content.primary_gen import count_solved as _gen_count
from .content.primary_gen import has_kinds as _gen_has
from .content.primary_gen import make_random as _gen_random
from .content.primary_gen import task_by_id as _gen_task
from .content.primary_lit_banks import BANKS as _LIT_BANKS
from .content.primary_tasks import TASKS

# Ошибка — повтор завтра; верный ответ по расписанию — через 1, 3, 7, 14 дней, потом «выучено».
# Как в «Русском» у старших (russian.INTERVALS).
REVIEW_INTERVALS = [1, 3, 7, 14]

SUBJECTS = (
    {"id": "math", "title": "Математика", "emoji": "🔢"},
    {"id": "russian", "title": "Русский язык", "emoji": "📖"},
    {"id": "reading", "title": "Литературное чтение", "emoji": "📚"},
    {"id": "world", "title": "Окружающий мир", "emoji": "🌍"},
)
SUBJECT_BY_ID = {s["id"]: s for s in SUBJECTS}
BY_ID = {t["id"]: t for t in TASKS}
# предмет только этих классов; остальные — у всех классов начальной школы. Порядок SUBJECTS — порядок
# базовых слотов плана дня: у 4 класса литературное чтение идёт после русского, у 3 класса его нет.
GRADE_ONLY = {"reading": (4,)}


def subjects_for(grade):
    """Предметы класса в порядке плана дня: 3 класс — математика, русский, окружающий мир; 4 класс —
    плюс литературное чтение (тема — только у 4 класса, поэтому и план дня у него длиннее)."""
    return tuple(s for s in SUBJECTS if not GRADE_ONLY.get(s["id"]) or grade in GRADE_ONLY[s["id"]])


def has_subject(grade, subject_id):
    """Есть ли предмет в этом классе (литературного чтения в 3 классе нет — страница предмета даёт 404)."""
    return any(s["id"] == subject_id for s in subjects_for(grade))


def subjects_line(grade):
    """Предметы класса одной строкой для текстов интерфейса: «Математика, русский язык, литературное
    чтение и окружающий мир»."""
    titles = [s["title"] for s in subjects_for(grade)]
    return titles[0] if len(titles) < 2 else ", ".join(titles[:-1]) + " и " + titles[-1]

# Страницы средних классов и игр. /u2/subjects не прячем: это не /u2/subject/.
_HIDE = re.compile(
    r"^/(?:oge|bots|season|shop|playground|trainer|lesson|task|homework|today|checks|map|"
    r"achievements|ru|certificate|certificates|portfolio|gallery|cheatsheet|robot|daily|"
    r"snippets)(?:/|$)"
    r"|^/api/(?:robot|bots|ru|trainer|task|run|daily)(?:/|$)"
    r"|^/u2/(?:models|lab|mock|start|train|diag|how|mistakes)(?:/|$)"
    r"|^/u2/subject/"
)


def hidden_path(path):
    return bool(_HIDE.match(path or ""))


def norm(text):
    s = str(text or "").strip().lower().replace("ё", "е")
    s = s.replace("\u00a0", " ").replace("−", "-").replace("–", "-").replace("—", "-")
    for ch in ",.;:!?«»\"'()°":
        s = s.replace(ch, " ")
    return re.sub(r"\s+", " ", s).strip()


def check(task, given):
    g = norm(given)
    if not g:
        return False
    if any(g == norm(a) for a in task["accept"]):
        return True
    # число с пробелами между классами («68 683», как в условии) — то же число, что 68683
    digits = re.sub(r"[\s\u202f\u2009]", "", g)
    return digits.isdigit() and any(digits == str(a) for a in task["accept"] if str(a).isdigit())


def tasks_for(grade, subject=None):
    return [t for t in TASKS if t["grade"] == grade and (subject is None or t["subject"] == subject)]


def base_task_count(grade, subject, topic):
    """Размер базового банка для прежних целей назначений и наград за тему."""
    return sum(1 for t in tasks_for(grade, subject) if t["topic"] == topic and t.get("level", 1) == 1
               and not t.get("format"))


def public(task):
    numeric = not task["choices"] and all(re.fullmatch(r"\d+", a) for a in task["accept"])
    out = {"id": task["id"], "grade": task["grade"], "subject": task["subject"], "topic": task["topic"],
           "prompt": shown_prompt(task), "choices": task["choices"], "numeric": numeric,
           "hint": task.get("hint", ""),
           "letter": not task["choices"] and not numeric and all(len(a) == 1 for a in task["accept"])}
    if is_star(task):
        out["star"] = True      # шаблон рисует значок с подписью (u2/_icons.html, star_badge)
    out.update(school_formats.public(task))
    return out


# ------------------------------------------------------------------ звёздочка задания (3 класс, уровень 3)
# Банк хранит маркер в условии: "prompt": ("★ " if star else "") + prompt (app/content/primary_grade3._card).
# Хранимые данные не меняем (банк, выданные слоты, итоги проверок, заметки): для показа маркер убирается,
# а его место занимает SVG-значок с подписью «Задание со звёздочкой».
STAR_MARK = "★ "
STAR_LABEL = "Задание со звёздочкой"


def is_star(task):
    """Задание со звёздочкой — только задание 3 класса уровня 3, чьё условие начинается с маркера «★ ».
    Звезда в середине текста, «☆» или другой символ в начале, маркер у задания другого класса или уровня —
    не звёздочка задания: условие показываем как есть."""
    return (task.get("grade") == 3 and task.get("level") == 3
            and str(task.get("prompt") or "").startswith(STAR_MARK))


def shown_prompt(task):
    """Условие для показа — без маркера звёздочки (значок шаблон рисует по public(task)["star"])."""
    prompt = str(task.get("prompt") or "")
    return prompt[len(STAR_MARK):] if is_star(task) else prompt


def shown_item(item, id_key="id"):
    """Сохранённая запись с условием в item["prompt"] (итог недельной проверки или вызова недели, заметка
    «как думал») — копия для показа: условие без маркера «★ » и с признаком star. У записей до 1.6.47 признака
    нет, и маркер лежит в тексте: он считается звёздочкой задания, только если id ведёт к заданию 3 класса
    уровня 3. Запись без star возвращается с прежним текстом."""
    out = dict(item)
    task_id = out.get(id_key)
    task = get_task(task_id) if isinstance(task_id, str) and task_id else None
    if not out.get("star") and task and is_star(task) and str(out.get("prompt") or "").startswith(STAR_MARK):
        out["star"] = True
    if out.get("star"):
        out["star"] = True
        out["prompt"] = str(out.get("prompt") or "").removeprefix(STAR_MARK)
    return out


def get_task(task_id):
    """Статичное задание или сгенерированное (id вида gen-...). Неизвестный id — None."""
    return BY_ID.get(task_id) or _gen_task(task_id)


# ------------------------------------------------------------------ условие с цитатой из строк стихотворения
_QUOTED = re.compile(r"«([^»]+)»")
_VERSE_SLASH = re.compile(r"(?<=\s)/\s*|\s*/(?=\s)")     # « / » между строками стихов (не «и/или» внутри строки)
_PUNCT_ONLY = re.compile(r"[\s.,;:!?…—-]*")
_TAIL_PUNCT = " .,;:!?…—-"


def split_quote(prompt):
    """Условие с цитатой из строк стихотворения — тремя частями для экрана задания (литературное
    чтение: «Прочитай строки: «строка / строка». О ком они?» одним h1 на телефоне — стена текста):
    {"lead": вводная часть до цитаты, "lines": строки стихов, "question": вопрос после цитаты,
    с заглавной буквы — он заголовок задания}. Если после цитаты только знак («…»?), вопрос стоит
    перед ней: заголовком идёт он, lead пустой. Цитаты со « / » в тексте нет (математика, русский,
    вопросы без стихов) или текст пустой — None: задание показываем как раньше."""
    text = str(prompt or "").strip()
    found = next((m for m in _QUOTED.finditer(text) if _VERSE_SLASH.search(m.group(1))), None)
    if not found:
        return None
    lines = [s.strip() for s in _VERSE_SLASH.split(found.group(1))]
    lines = [s for s in lines if s]
    lead, tail = text[:found.start()].strip(), text[found.end():].strip()
    if _PUNCT_ONLY.fullmatch(tail):
        if not lead:
            return None
        lead, tail = "", lead + tail
    else:
        tail = tail.lstrip(_TAIL_PUNCT)
    if not tail or len(lines) < 2:
        return None
    return {"lead": lead, "lines": lines, "question": tail[:1].upper() + tail[1:]}


# ------------------------------------------------------------------ предпочтения ученика: что проходят в школе
# Предметы, по которым бывают темы программы: им соответствует ключ topic_<предмет> (окружающий мир —
# только в 3 классе, литературное чтение — только в 4 классе). В блоке «Что сейчас проходим» остаются
# предметы, у которых в этом классе есть темы (school_view).
TOPIC_SUBJECTS = ("math", "russian", "reading", "world")
_TOPIC_KEYS = tuple("topic_" + s for s in TOPIC_SUBJECTS)
PREF_KEYS = ("program",) + _TOPIC_KEYS
RECENT_LIMIT = 6                                  # столько последних попыток не повторяем, если есть другое


def get_pref(conn, sid, key, default=None):
    if key not in PREF_KEYS:
        raise ValueError(key)
    row = conn.execute("SELECT value FROM primary_pref WHERE student_id = ? AND key = ?", (sid, key)).fetchone()
    return row[0] if row else default


def set_pref(conn, sid, key, value, grade=None, program=None):
    """Пишет предпочтение, только если значение — id из реестра (allowlist). Чужое — False, в базу не попадает.
    Для темы передавайте grade и program — иначе тема другого класса/программы может попасть в базу.
    Вызывать внутри `with conn`."""
    if key not in PREF_KEYS:
        return False
    value = str(value or "")
    if key == "program":
        prog = curriculum.PROGRAMS.get(value)
        ok = bool(prog) and (grade is None or grade in prog["grades"])
    elif key.startswith("topic_"):
        topic = curriculum.topic_by_id(value)
        ok = bool(topic) and topic["subject"] == key[len("topic_"):]
        if ok and grade is not None:
            ok = topic["grade"] == grade
        if ok and program is not None:
            ok = topic["program"] == program
    else:
        ok = False
    if not ok:
        return False
    conn.execute("INSERT INTO primary_pref (student_id, key, value) VALUES (?, ?, ?) "
                 "ON CONFLICT(student_id, key) DO UPDATE SET value = excluded.value", (sid, key, value))
    return True


def get_program(conn, sid, grade):
    """Программа ученика: выбранная (если есть для его класса) или программа по умолчанию."""
    pid = get_pref(conn, sid, "program")
    return pid if pid in curriculum.PROGRAMS and grade in curriculum.PROGRAMS[pid]["grades"] else curriculum.DEFAULT_PROGRAM


def get_focus_topic(conn, sid, grade, subject, today=None):
    """Тема, которую сейчас проходим: выбранная учеником/родителем или тема по умолчанию
    (curriculum.default_topic). Для предмета без тем в этом классе (окружающий мир у 4 класса,
    литературное чтение у 3 класса) — None."""
    if subject not in TOPIC_SUBJECTS:
        return None
    program = get_program(conn, sid, grade)
    topic = curriculum.topic_by_id(get_pref(conn, sid, "topic_" + subject))
    if topic and topic["program"] == program and topic["grade"] == grade and topic["subject"] == subject:
        return topic
    if grade == 3 and has_subject(grade, subject):
        task, _ = _pick_grade3(conn, sid, subject)
        return next(t for t in curriculum.topics_for(program, grade, subject) if t["title"] == task["topic"])
    return curriculum.default_topic(program, grade, subject, today)


def set_focus(conn, sid, grade, subject, topic_id, today=None):
    """Выбрать тему предмета. False — тема не из программы/класса/предмета (в базу не пишем).
    В 3 классе выбор действует со следующей выдачи. В 4 классе заменяются нерешённые базовые слоты.
    Вызывать внутри `with conn`."""
    if subject not in TOPIC_SUBJECTS:
        return False
    topic = curriculum.topic_by_id(topic_id) if isinstance(topic_id, str) else None
    if not topic or topic["program"] != get_program(conn, sid, grade) or topic["grade"] != grade \
            or topic["subject"] != subject:
        return False
    if get_pref(conn, sid, "topic_" + subject) == topic["id"]:
        return True                                   # тема та же — план дня не трогаем
    set_pref(conn, sid, "topic_" + subject, topic["id"], grade=grade, program=topic["program"])
    if grade == 3:
        return True  # выбранная тема применяется к следующим выдачам, уже выданные слоты закреплены
    today = today or config.today()
    solved = _solved_on(conn, sid, today)
    day = today.isoformat()
    for r in conn.execute("SELECT slot, task_id FROM primary_day WHERE student_id = ? AND day = ?", (sid, day)).fetchall():
        task = get_task(r["task_id"])
        if r["slot"] < day_goal(grade) and task and task["subject"] == subject and r["task_id"] not in solved:
            conn.execute("DELETE FROM primary_day WHERE student_id = ? AND day = ? AND slot = ?", (sid, day, r["slot"]))
    return True


def switch_program(conn, sid, grade, program_id, today=None):
    """Сменить программу класса: только если она есть для этого класса. Темы и нерешённые
    слоты сегодняшнего плана 4 класса сбрасываются. В 3 классе выданный план сохраняется.
    UI переключателя пока нет (одна программа «Школа России») — функция нужна, когда
    появится Петерсон. Вызывать внутри `with conn`."""
    prog = curriculum.PROGRAMS.get(program_id)
    if not prog or grade not in prog["grades"]:
        return False
    if get_program(conn, sid, grade) == program_id and get_pref(conn, sid, "program") == program_id:
        return True
    if not set_pref(conn, sid, "program", program_id, grade=grade):
        return False
    conn.execute("DELETE FROM primary_pref WHERE student_id = ? AND key IN (%s)" % ",".join("?" * len(_TOPIC_KEYS)),
                 (sid, *_TOPIC_KEYS))
    if grade == 3:
        return True  # выбранная тема применяется к следующим выдачам, уже выданные слоты закреплены
    today = today or config.today()
    solved = _solved_on(conn, sid, today)
    day = today.isoformat()
    for r in list(conn.execute("SELECT slot, task_id FROM primary_day WHERE student_id = ? AND day = ?",
                               (sid, day))):
        if r["task_id"] not in solved:
            conn.execute("DELETE FROM primary_day WHERE student_id = ? AND day = ? AND slot = ?",
                         (sid, day, r["slot"]))
    return True


def _chosen_focus(conn, sid, grade, subject, today=None):
    """(тема, выбрана ли явно). Явно выбранная тема — приоритет: генератор её видов вперёд статики."""
    topic = get_focus_topic(conn, sid, grade, subject, today)
    chosen = topic and get_pref(conn, sid, "topic_" + subject) == topic["id"]
    return topic, bool(chosen)


def _recent(conn, sid):
    return [r[0] for r in conn.execute(
        "SELECT task_id FROM primary_attempt WHERE student_id = ? ORDER BY id DESC LIMIT ?", (sid, RECENT_LIMIT))]


def _solved(conn, sid):
    return {r[0] for r in conn.execute(
        "SELECT DISTINCT task_id FROM primary_attempt WHERE student_id = ? AND ok = 1", (sid,))}


def _due_review(conn, sid, grade):
    """Задания, пришедшие по расписанию повторения (due <= сегодня), старшие — первыми."""
    today = config.today().isoformat()
    out = []
    for r in conn.execute("SELECT task_id FROM primary_review WHERE student_id = ? AND due <= ? "
                          "ORDER BY due, task_id", (sid, today)):
        t = get_task(r["task_id"])
        if t and t["grade"] == grade:
            out.append(t)
    return out


DAY_GOAL = 3                                   # цель дня 3 класса; у 4 класса — day_goal(4), по числу его предметов
# Слоты «Ещё» третьеклассника обходят все три предмета.
EXTRA_ORDER = {3: ("math", "russian", "world"), 4: ("math", "russian", "reading")}


def day_goal(grade):
    """Цель дня — число базовых слотов плана: по предметам класса (3 класс — 3, 4 класс — 4)."""
    return len(subjects_for(grade))


def _slot_subject(slot, grade):
    """Предмет слота плана: базовые — предметы класса по порядку (математика, русский, [литературное
    чтение,] окружающий мир), дальше — «Ещё» по очереди."""
    goal = day_goal(grade)
    if slot < goal:
        return subjects_for(grade)[slot]["id"]
    order = EXTRA_ORDER.get(grade, EXTRA_ORDER[3])
    return order[(slot - goal) % len(order)]


def _topic_titles(topic):
    """Названия статических тем под тему программы: её static_topics и темы видов её генератора
    («Задачи на движение» → статические «Задачи», «Падежи существительных» → «Падежи»; у темы только
    из статики видов нет, и её задания — static_topics)."""
    titles = set(topic["static_topics"])
    titles.update(_GEN_TOPICS[k] for k in curriculum.kinds_for(topic) if k in _GEN_TOPICS)
    return titles


def _first_fresh(groups, done):
    """Первое нерешённое задание из групп по порядку (сначала — темы, которую сейчас проходим).
    Свежая статика не зависит от последних попыток: задание, на котором ошиблись, ребёнок
    дорешает в плане сегодня, а завтра оно придёт повторением."""
    for group in groups:
        for t in group:
            if t["id"] not in done:
                return t
    return None


def _next_format(topic_tasks, previous_id, skip):
    """После обычного задания предложить ещё не решённые пары, карточки или рисунок той же темы."""
    previous = get_task(previous_id)
    if previous and not previous.get("format"):
        return next((t for t in topic_tasks if t.get("format") and t["topic"] == previous["topic"]
                     and t["id"] not in skip), None)
    return None


def _topic_repeat(tasks, blocked):
    """Повтор, когда в теме всё решено: задание не из последних попыток, если выбор есть."""
    return next((t for t in tasks if t["id"] not in blocked), tasks[0] if tasks else None)


def _repeat_card(grade, subject, recent):
    """Повтор, когда нового в генераторе нет (всё решено): любая карточка предмета — не из последних
    попыток, если выбор есть. У предмета без видов генератора — None."""
    return _gen_random(grade, subject, recent, tries=30) or _gen_random(grade, subject, ())


def _pick_grade3(conn, sid, subject, *, reserved=(), due=(), topic=None):
    if topic is not None:
        topics = [topic]
    else:
        topics = curriculum.topics_for(get_program(conn, sid, 3), 3, subject)
        pref = get_pref(conn, sid, "topic_" + subject)
        topic = next((t for t in topics if t["id"] == pref), None)
        if topic:
            topics = [topic]
        else:
            status = learn_aid.status_map(conn, sid, learn_aid.school_scope(3, subject, True))
            topics.sort(key=lambda t: status.get(t["title"]) != "gap")
    return primary_difficulty.pick(conn, sid, subject, topics, pinned=bool(topic), reserved=reserved, due=due)


def grade3_topic_task(conn, sid, subject, title):
    """Тренировка конкретной темы после её теории или входной проверки."""
    topics = curriculum.topics_for(get_program(conn, sid, 3), 3, subject)
    focus = next((t for t in topics if t["title"] == title), None)
    if focus:
        task, _ = _pick_grade3(conn, sid, subject, topic=focus)
        return task
    return None


def _pick_subject(conn, sid, grade, subj, done, due, focus=None, strict=False):
    """Одно задание предмета: повторение по расписанию, потом новое (генератор/статика), иначе повтор.

    focus — тема, которую сейчас проходим: генератор берёт её виды, статика — её темы.
    strict — сначала генератор темы, потом её статика (явно выбранная тема, «Ещё», «Тренировать
    эту тему»); теме только из статики, где всё решено, повтор остаётся внутри темы, а не уходит
    в другие. Без strict генератор и статика чередуются как раньше, просто с предпочтением темы.
    Последние RECENT_LIMIT попыток не повторяем, пока есть альтернатива: у генератора вариантов
    много, у статики — когда всё решено и берём повтор.
    Предмет без статики (литературное чтение) — только генератор: сначала виды темы, потом весь
    предмет; когда всё решено или было в последних попытках — повторяем любую карточку предмета
    кроме самых последних попыток. None — только если у предмета нет ни статики, ни генератора."""
    if grade == 3:
        return _pick_grade3(conn, sid, subj["id"], reserved=done, due=due, topic=focus if strict else None)
    pool = _course_tasks(grade, subj["id"])
    rev = next((t for t in due if t["subject"] == subj["id"] and not t.get("format")), None)
    if rev:
        return rev, "повтори"
    recent = _recent(conn, sid)
    blocked = set(recent)
    exclude = set(done) | blocked
    can_gen = _gen_has(grade, subj["id"])
    kinds = curriculum.kinds_for(focus) if focus else ()
    topic_static = [t for t in pool if focus and t["topic"] in _topic_titles(focus)]



    def gen_topic():
        return _gen_random(grade, subj["id"], exclude, kinds=kinds) if (kinds and can_gen) else None

    if not pool:
        task = (gen_topic() or _gen_random(grade, subj["id"], exclude)
                or _repeat_card(grade, subj["id"], blocked))
        return (task, "новое" if task["id"] not in done else "повтори") if task else (None, None)

    if strict and focus:
        gen_task = gen_topic()
        if gen_task:
            return gen_task, "новое"
        fresh = _first_fresh([topic_static], done)
        if fresh:
            return fresh, "новое"
        if topic_static and not kinds:
            return _topic_repeat(topic_static, blocked), "повтори"
    status = learn_aid.status_map(conn, sid, learn_aid.school_scope(grade, subj["id"], True))
    fresh_all = learn_aid.order_by_status([t for t in pool if t["id"] not in done], status)
    if not focus:
        gap = learn_aid.gap_first(fresh_all, status)   # входная проверка: тема с пробелом идёт раньше остальных
        if gap:
            return gap, "новое"
    gen_task = None
    if can_gen:
        pool_ids = {t["id"] for t in pool}
        gen_done = _gen_count(done, grade, subj["id"])
        static_done = len([d for d in done if d in pool_ids])
        if gen_done < static_done or not fresh_all:
            # генератор темы, если она есть; её виды исчерпаны — общий генератор предмета
            gen_task = gen_topic() or _gen_random(grade, subj["id"], exclude)
    if gen_task:
        return gen_task, "новое"
    if fresh_all:
        return _first_fresh([topic_static, pool], done), "новое"
    for t in pool:
        if t["id"] not in blocked:
            return t, "повтори"
    return pool[0], "повтори"


def _day_rows(conn, sid, grade, today, extra=0):
    """Задания дня фиксируются при первом заходе и не подменяются: базовые слоты (предметы класса,
    у 4 класса с литературным чтением) плюс extra слотов «Ещё» (по теме, которую сейчас проходим,
    в порядке EXTRA_ORDER).
    В 4 классе смена темы (set_focus) убирает нерешённые сегодня задания предмета — их место займут новые."""
    day = today.isoformat()
    goal = day_goal(grade)
    want = goal + max(0, int(extra))
    kept, stale = {}, []
    for r in conn.execute("SELECT slot, task_id FROM primary_day WHERE student_id = ? AND day = ?", (sid, day)):
        t = get_task(r["task_id"])
        # Ранее «Ещё» 3 класса чередовало только два предмета. Сохраняем такие слоты.
        if t and t["grade"] == grade and ((grade == 3 and r["slot"] >= goal)
                                          or t["subject"] == _slot_subject(r["slot"], grade)):
            kept[r["slot"]] = t
        elif r["slot"] < want:
            stale.append(r["slot"])
    if all(s in kept for s in range(want)):
        return [kept[s] for s in range(want)]
    done = _solved(conn, sid) if grade != 3 else set()
    due = _due_review(conn, sid, grade)
    picks = []
    reserved = {t["id"] for t in kept.values()}
    solved_today = _solved_on(conn, sid, today) if grade == 3 else set()
    for slot in range(want):
        task = kept.get(slot)
        if task is None:
            subject = _slot_subject(slot, grade)
            if grade == 3:
                rest_due = [d for d in due if d["id"] not in solved_today]
                task, _ = _pick_subject(conn, sid, grade, SUBJECT_BY_ID[subject], reserved, rest_due)
            else:
                focus, chosen = _chosen_focus(conn, sid, grade, subject, today)
                used = done | {p["id"] for p in picks}
                rest_due = [d for d in due if d["id"] not in used]
                task, _why = _pick_subject(conn, sid, grade, SUBJECT_BY_ID[subject], used, rest_due,
                                           focus=focus, strict=chosen or slot >= goal)
            if not task:
                break
            if slot in stale:
                conn.execute("DELETE FROM primary_day WHERE student_id = ? AND day = ? AND slot = ?", (sid, day, slot))
            cur = conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, ?, ?) "
                               "ON CONFLICT(student_id, day, slot) DO NOTHING", (sid, day, slot, task["id"]))
            if cur.rowcount == 0:                         # слот уже занят параллельным запросом
                row = conn.execute("SELECT task_id FROM primary_day WHERE student_id = ? AND day = ? AND slot = ?",
                                   (sid, day, slot)).fetchone()
                if row:
                    existing = get_task(row["task_id"])
                    if existing is not None:
                        task = existing
        reserved.add(task["id"])
        picks.append(task)
    return picks


def _solved_on(conn, sid, today):
    prefix = today.isoformat()
    return {r[0] for r in conn.execute(
        "SELECT DISTINCT task_id FROM primary_attempt WHERE student_id = ? AND ok = 1 AND created_at LIKE ?",
        (sid, prefix + "%"))}


def today_plan(conn, sid, grade, today=None, extra=0):
    """Карточки дня: базовые (цель дня — day_goal(grade): у 3 класса три, у 4 класса четыре, с литературным
    чтением) и дополнительные слоты после кнопки «Ещё».
    Задания фиксируются на день: после верных ответов по цели день закрыт, новые задания не подставляются.
    Повторение по расписанию и генераторы учитываются при подборе, «готово» видно после верного ответа."""
    today = today or config.today()
    goal = day_goal(grade)
    solved_today = _solved_on(conn, sid, today)
    repeat_ids = {t["id"] for t in _due_review(conn, sid, grade)}
    if grade == 3:
        repeat_ids.update(r[0] for r in conn.execute(
            "SELECT DISTINCT task_id FROM primary_attempt WHERE student_id = ?", (sid,)))
    out = []
    gap_status = {}
    for task in _day_rows(conn, sid, grade, today, extra=extra):
        subj = SUBJECT_BY_ID[task["subject"]]
        done = task["id"] in solved_today
        why = "готово" if done else ("повтори" if task["id"] in repeat_ids else None)
        if why is None:
            gaps = gap_status.get(task["subject"])
            if gaps is None:
                gaps = gap_status[task["subject"]] = learn_aid.status_map(
                    conn, sid, learn_aid.school_scope(grade, task["subject"], True))
            why = "пробел" if gaps.get(task["topic"]) == "gap" else "новое"
        out.append({**public(task), "why": why, "done": done, "extra": len(out) >= goal,
                    "subject_title": subj["title"], "emoji": subj["emoji"]})
    done_n = sum(1 for it in out[:goal] if it["done"])
    return {"items": out, "done": done_n, "goal": goal, "finished": done_n >= goal,
            "extra": max(0, len(out) - goal),
            "extra_done": sum(1 for it in out[goal:] if it["done"])}


def day_extra(conn, sid, today=None, grade=None):
    """Сколько дополнительных слотов «Ещё» уже взято за день: все строки дня сверх базовых
    (day_goal(grade)). Без класса базовых считается DAY_GOAL — как раньше, для старых вызовов;
    ученику 4 класса передавайте grade, иначе один «Ещё» посчитается за два."""
    today = today or config.today()
    n = conn.execute("SELECT COUNT(*) FROM primary_day WHERE student_id = ? AND day = ?",
                     (sid, today.isoformat())).fetchone()[0]
    return max(0, n - (day_goal(grade) if grade is not None else DAY_GOAL))


def practice_task(conn, sid, grade, subject_id, today=None):
    """Задание для «Тренировать эту тему»: из темы, которую сейчас проходим (генератор её видов,
    у темы только из статики — её задания), без ожидания повторения — оно приходит планом дня.
    Предмету без тем в этом классе — обычное новое задание."""
    subj = SUBJECT_BY_ID.get(subject_id)
    if not subj or not has_subject(grade, subject_id):
        return None
    if grade == 3:
        task, _ = _pick_grade3(conn, sid, subject_id)
        return task
    focus, _chosen = _chosen_focus(conn, sid, grade, subject_id, today)
    task, _why = _pick_subject(conn, sid, grade, subj, _solved(conn, sid), [], focus=focus, strict=True)
    return task


def trailing_misses(conn, sid, task_id):
    """Ошибки текущего подхода к заданию — от его открытия до верного ответа или второй ошибки.

    Идёт по журналу задания от старых к новым: верный ответ обнуляет счёт, ошибка увеличивает, ошибка после
    подхода, закрытого второй ошибкой, — первая ошибка нового подхода. Ошибки прошлых подходов в новый
    не входят: задание, закрытое двумя ошибками, на повторе (в тот же день или по расписанию) открывается
    как новое, и вторая попытка у ученика снова есть (1.6.34; раньше брались две последние записи, и первая
    ошибка повтора вместе с двумя прошлыми сразу раскрывала ответ и закрывала подсказки).

    0 — ошибок в текущем подходе нет, 1 — первая ошибка («Почти!», вторая попытка на месте), 2 — вторая
    ошибка подхода, в том числе только что записанная: тем же значением ответ на неё раскрывает итог
    и закрывает подсказки (u2_web, record). После второй ошибки значение остаётся 2 до следующей записи,
    а страница при открытии проверяет ровно 1 — поэтому закрытое задание открывается как новое,
    а подход с одной ошибкой, даже брошенный дни назад, — как «Почти!».
    """
    n = 0
    for (ok,) in conn.execute(
            "SELECT ok FROM primary_attempt WHERE student_id = ? AND task_id = ? ORDER BY id", (sid, task_id)):
        n = 0 if ok else (1 if n >= 2 else n + 1)
    return n


_HINT_NUM = "Посмотри на числа в условии и проверь действие."
_HINT_CHOICE = "Посмотри на кнопки ещё раз и вспомни правило."
_HINT_LETTER = "Вспомни правило и проверь букву."
_HINT_TEXT = "Подумай ещё раз и проверь свой ответ."


def _mentions(text, answer):
    """Есть ли ответ в тексте. Число — только как отдельное число, даже с пробелами между разрядами
    («68 683» — то же, что 68683); «15» ответом «5» не считается."""
    answer = str(answer or "")
    if not answer:
        return False
    if answer.isdigit():
        gap = r"[\s\u00a0\u202f\u2009]*"
        return bool(re.search(r"(?<!\d)" + gap.join(re.escape(ch) for ch in answer) + r"(?!\d)", str(text)))
    return answer in str(text)


def hint_leaks(text, task):
    """Выдаёт ли текст ответ: число — с пробелами между разрядами или без, слово и фраза — целиком
    (без учёта регистра и ё), однобуквенный ответ — отдельной буквой («пиши и», «буква «е»»)."""
    low = str(text or "").lower().replace("ё", "е")
    for a in task["accept"]:
        a = str(a).strip()
        if a.isdigit():
            if _mentions(text, a):
                return True
            continue
        a = a.lower().replace("ё", "е")
        if a and re.search(r"(?<![\w-])" + re.escape(a) + r"(?![\w])", low):
            return True
    return False


def hint_for(task):
    """Подсказка после первой ошибки — без правильного ответа (его покажем после второй).

    Сначала готовая подсказка задания: она и до решения написана так, чтобы не раскрывать ответ.
    Иначе — подсказка по типу задания: в разборе ответ есть почти всегда (для чисел — даже
    с пробелами в разрядах), поэтому разбор до второй попытки не показываем."""
    answer = str(task["accept"][0])
    hint = task.get("hint") or ""
    if hint and not hint_leaks(hint, task):
        return hint
    if task["choices"]:
        return _HINT_CHOICE
    if len(answer) == 1 and not answer.isdigit():
        return _HINT_LETTER
    if _mentions(task["explain"], answer):
        return _HINT_NUM if answer.isdigit() else _HINT_TEXT
    return task["explain"]


def groups(grade, subject, solved, seen=()):
    """Темы предмета: задания, счёт «решено из всего» (у 4 класса с заданиями генератора темы) и
    «Разобраться» — если у темы есть теория (3 и 4 классы; seen — номера уже открытой теории).
    Новые форматы (пары/лишнее/картинка) есть в списке темы и считаются в прогрессе."""
    pool = tasks_for(grade, subject)
    for kind in _GEN_KINDS.get((grade, subject), ()):
        if kind in _LIT_BANKS:
            pool.extend(get_task(f"gen-{kind}-{i}") for i in range(len(_LIT_BANKS[kind])))
    by_topic = {}
    for t in pool:
        item = {**public(t), "done": t["id"] in solved, "format": t.get("format")}
        by_topic.setdefault(t["topic"], []).append(item)
    out = [{"topic": title, "tasks": items} for title, items in by_topic.items()]
    counts = _topic_counts(grade, subject, solved, pool)
    eid, keys = exam_id_of(grade, subject), topic_keys(grade, subject)
    for g in out:
        g["done"], g["total"] = counts.get(g["topic"], (0, len(g["tasks"])))
        g["pct"] = round(100 * g["done"] / g["total"]) if g["total"] else 0
        g["next_id"] = next((t["id"] for t in g["tasks"] if not t["done"]), g["tasks"][0]["id"])
        g["state"] = "done" if g["done"] == g["total"] else "progress" if g["done"] else "new"
        key = keys.get(g["topic"])
        lesson = theory.get(eid, key) if eid and key else None
        g["theory"] = ({"href": "/u2/learn/%s/%s" % (eid, key), "seen": str(key) in seen,
                        "minutes": lesson["minutes"]} if lesson else None)
    return out


# ------------------------------------------------------------------ «Разобраться» 3 и 4 классов
# Тот же механизм, что у младшего пути 5–8 (app/theory.py): файлы jr-math3-NN.md, jr-rus3-NN.md,
# jr-world3-NN.md (4 класс — jr-math4-NN.md и т. д.), номер — порядок темы в банке; две ошибки подряд
# по теме — предложить теорию.
THEORY_GRADES = (3, 4)
_THEORY_SLUG = {"math": "math", "russian": "rus", "world": "world"}
THEORY_SUBJECT_BY_SLUG = {v: k for k, v in _THEORY_SLUG.items()}


def exam_id_of(grade, subject):
    """Ключ теории предмета (jr-math-3, jr-rus-4, jr-world-3); у класса или предмета без теории — None."""
    if grade not in THEORY_GRADES or subject not in _THEORY_SLUG:
        return None
    return "jr-%s-%s" % (_THEORY_SLUG[subject], grade)


def topic_keys(grade, subject):
    """Тема → номер теории: темы статики в порядке банка, затем темы генератора, которых в статике нет
    (у русского 4 класса: словарные слова, окончания прилагательных,
    спряжение, местоимения, синтаксис)."""
    if not exam_id_of(grade, subject):
        return {}
    out = {}
    for t in tasks_for(grade, subject):
        out.setdefault(t["topic"], len(out) + 1)
    for kind in _GEN_KINDS.get((grade, subject), ()):
        if kind in _GEN_TOPICS and kind not in _LIT_BANKS:
            out.setdefault(_GEN_TOPICS[kind], len(out) + 1)
    return out


def theory_key_of(task):
    return topic_keys(task["grade"], task["subject"]).get(task["topic"])


def theory_key_exists(exam_id, key):
    parts = str(exam_id).split("-")
    if len(parts) != 3 or parts[0] != "jr" or parts[1] not in THEORY_SUBJECT_BY_SLUG or not parts[2].isdigit():
        return False
    try:
        key = int(key)
    except (TypeError, ValueError):
        return False
    return key in topic_keys(int(parts[2]), THEORY_SUBJECT_BY_SLUG[parts[1]]).values()


def topic_theory_url(grade, subject, topic):
    """Ссылка «Разобраться» темы или пусто, если проверенной теории у темы нет."""
    eid, key = exam_id_of(grade, subject), topic_keys(grade, subject).get(topic)
    return "/u2/learn/%s/%s" % (eid, key) if eid and key and theory.has(eid, key) else ""


def theory_url(task):
    return topic_theory_url(task["grade"], task["subject"], task["topic"])


def theory_offer(conn, sid, task, ok):
    """Учитывает ответ по теме с теорией; True — две ошибки подряд, пора предложить «Разобраться»."""
    eid, key = exam_id_of(task["grade"], task["subject"]), theory_key_of(task)
    return bool(eid and key) and theory.note_answer(conn, sid, eid, key, ok)


def first_open_for_theory(conn, sid, grade, subject, key):
    """После «Разобраться» — нерешённое задание темы: статика, иначе задание генератора видов темы."""
    topic = next((t for t, k in topic_keys(grade, subject).items() if k == int(key)), None)
    if topic is None:
        return None
    if grade == 3:
        return grade3_topic_task(conn, sid, subject, topic)
    done = _solved(conn, sid)
    pool = [t for t in tasks_for(grade, subject) if t["topic"] == topic]
    fresh = next((t for t in pool if t["id"] not in done), None)
    if fresh:
        return fresh
    kinds = tuple(k for k in _GEN_KINDS.get((grade, subject), ()) if _GEN_TOPICS.get(k) == topic)
    if kinds:
        task = _gen_random(grade, subject, exclude=done, kinds=kinds)
        if task:
            return task
    return pool[0] if pool else None


def _bank_cards(grade, subject):
    """Число карточек генератора-банка предмета (у литературного чтения только такие задания, каждая
    карточка — задание gen-<вид>-<I>). У процедурных видов (математика, русский) банка нет — 0."""
    return sum(len(_LIT_BANKS[k]) for k in _GEN_KINDS.get((grade, subject), ()) if k in _LIT_BANKS)


# У 4 класса задания генератора темы засчитываются в «Верно N из M» (не больше числа заданий темы):
# план дня, «Тренировать» и «Дальше» дают в основном их, и без этого счёт стоял на месте.
COUNT_GEN_GRADES = (4,)


def _gen_by_topic(solved, grade, subject):
    """Тема → число решённых заданий генератора (процедурные виды; карточки банков считаются отдельно)."""
    titles = {k: _GEN_TOPICS[k] for k in _GEN_KINDS.get((grade, subject), ())
              if k in _GEN_TOPICS and k not in _LIT_BANKS}
    out = {}
    for tid in solved:
        parts = str(tid).split("-")
        if len(parts) > 2 and parts[0] == "gen" and parts[1] in titles:
            out[titles[parts[1]]] = out.get(titles[parts[1]], 0) + 1
    return out


def _course_tasks(grade, subject=None):
    """Базовые задания курса без дополнительных форматов для плана дня и цепочки 'Дальше'."""
    return [t for t in tasks_for(grade, subject) if not t.get("format")]


def _topic_counts(grade, subject, solved, pool=None):
    """Тема статики → (решено, всего). Всего — все задания темы, новых форматов (пары, лишнее, картинка)
    в том числе: они открываются из списка темы и считаются как обычные задания. У 4 класса решённые
    задания генератора той же темы добавляются к решённым, но не больше, чем «всего». pool — считать эти
    задания вместо всех заданий предмета."""
    gen = _gen_by_topic(solved, grade, subject) if grade in COUNT_GEN_GRADES else {}
    raw = {}
    for t in tasks_for(grade, subject) if pool is None else pool:
        d, n = raw.get(t["topic"], (0, 0))
        raw[t["topic"]] = (d + (t["id"] in solved), n + 1)
    return {topic: (min(n, d + gen.get(topic, 0)), n) for topic, (d, n) in raw.items()}


def course_counts(grade, subject, solved):
    """Тема → (решено, всего) по обычным заданиям темы, без новых форматов: так «Верно N из M» считал тему
    до 1.6.48, и по этому счёту слабая тема родителя закрыта (app/weak_topics.py) — ученик, отработавший тему
    до появления пар, «лишнего» и картинки, не получает её в слабые снова. У 4 класса решённые задания генератора
    темы идут в счёт так же, как в счётчике страницы; у темы только из заданий новых форматов — все её задания."""
    every = _topic_counts(grade, subject, solved)
    base = _topic_counts(grade, subject, solved, _course_tasks(grade, subject))
    return {**every, **base}


def _totals(grade, subject, solved):
    """(решено, всего) предмета — те же задания, что в счёте тем: вся статика, новых форматов в том числе
    (у 4 класса — с заданиями генератора их тем), плюс карточки генератора-банка, если он есть."""
    pool = tasks_for(grade, subject)
    done = sum(d for d, _n in _topic_counts(grade, subject, solved).values())
    cards = _bank_cards(grade, subject)
    if cards:
        done += _gen_count(solved, grade, subject)
    return done, len(pool) + cards


def summary(conn, sid, grade):
    solved = _solved(conn, sid)
    subjects = []
    for subj in subjects_for(grade):
        done, total = _totals(grade, subj["id"], solved)
        subjects.append({**subj, "done": done, "total": total})
    recent = []
    for r in conn.execute(
            "SELECT task_id, ok FROM primary_attempt WHERE student_id = ? ORDER BY id DESC LIMIT 5", (sid,)):
        t = get_task(r["task_id"])
        if not t or t["grade"] != grade:
            continue
        recent.append({"prompt": shown_prompt(t), "ok": bool(r["ok"]), "topic": t["topic"],
                       "title": SUBJECT_BY_ID[t["subject"]]["title"], "star": is_star(t)})
    return {"subjects": subjects, "recent": recent}


# ------------------------------------------------------------------ уровень темы (3 класс)
def topic_level(conn, sid, grade, subject, title):
    """Уровень темы (1–LEVEL_MAX) по журналу ответов; только у 3 класса — другим классам уровней тем нет (None)."""
    if grade != 3:
        return None
    return primary_difficulty.history(conn, sid, subject)[title].level


def level_text(level):
    """Подпись уровня темы на карточках: «Уровень темы: 2 из 3» — не «Уровень 2»: так написан уровень опыта (XP)."""
    return "Уровень темы: %d из %d" % (level, primary_difficulty.LEVEL_MAX)


def level_change(conn, sid, grade, subject, title, before):
    """Строка для экрана результата — только когда этот ответ изменил уровень именно этой темы:
    {"text": …, "up": True} при повышении, {"text": …, "up": False} при понижении; уровень прежний,
    класс не 3 или before неизвестен — None. before — уровень темы до ответа (topic_level до записи попытки)."""
    after = topic_level(conn, sid, grade, subject, title)
    if before is None or after is None or before == after:
        return None
    top = primary_difficulty.LEVEL_MAX
    if after > before:
        return {"text": "Уровень темы повышен: %d из %d" % (after, top), "up": True}
    return {"text": "Уровень темы: %d из %d, потренируемся ещё" % (after, top), "up": False}


def focus_level_text(conn, sid, grade, subject, focus):
    """«Уровень темы: N из 3» темы, которую сейчас проходим (3 класс); другим классам и предмету без темы — None."""
    if grade != 3 or not focus:
        return None
    return level_text(primary_difficulty.history(conn, sid, subject)[focus["title"]].level)


def _quarter_title(quarter):
    """«2-я четверть»; без четверти (3 класс) — пусто."""
    return "%d-я четверть" % quarter if quarter else ""


def _topic_progress(grade, topic, solved):
    """(решено, всего) по теме, у которой виды — банки карточек (литературное чтение: раздел = банк,
    каждую карточку решают отдельно). У процедурных видов и статики — (0, 0): конечного «всего» нет."""
    kinds = [k for k in curriculum.kinds_for(topic) if k in _LIT_BANKS]
    if not kinds:
        return 0, 0
    done = sum(1 for k in kinds for i in range(len(_LIT_BANKS[k])) if "gen-%s-%d" % (k, i) in solved)
    return done, sum(len(_LIT_BANKS[k]) for k in kinds)


def _quarters(program, grade, subject, focus, today, solved=()):
    """Темы предмета по четвертям: current — текущая четверть, focus — тему сейчас проходим.
    solved — решённые id: теме-банку добавляем done/total (для списка тем предмета).
    Без четвертей (3 класс) все темы идут одной группой — без заголовка и текущей четверти."""
    current = curriculum.current_quarter(today)
    out = []
    for t in curriculum.topics_for(program, grade, subject):
        if not out or out[-1]["quarter"] != t["quarter"]:
            out.append({"quarter": t["quarter"], "title": _quarter_title(t["quarter"]),
                        "current": t["quarter"] == current, "topics": []})
        done, total = _topic_progress(grade, t, solved)
        out[-1]["topics"].append({**t, "focus": bool(focus) and t["id"] == focus["id"],
                                  "done": done, "total": total})
    return out


def _chips_quarter(quarters, focus):
    """Четверть, чьи темы показываем чипами сверху: текущая; если в ней тем предмета нет (у литературного
    чтения раздел четверти появляется вместе с банком карточек) — четверть темы по умолчанию, чтобы
    выбранная тема не пряталась в «Других четвертях», а ряд чипов не оставался пустым. Без четвертей
    группа одна — в ней и есть выбранная тема."""
    shown = next((q for q in quarters if q["current"] and q["topics"]), None)
    if shown is None and focus:
        shown = next((q for q in quarters if any(t["id"] == focus["id"] for t in q["topics"])), None)
    return shown


def school_view(conn, sid, grade, today=None):
    """«Что сейчас проходим в школе?»: программа, четверть (у 3 класса её нет — темы одним списком)
    и темы предметов, у которых они есть в этом классе. Классу без программы — None, блок не показываем.
    В шаблон попадают только названия из реестра."""
    program = curriculum.PROGRAMS.get(get_program(conn, sid, grade))
    if not program or grade not in program["grades"]:
        return None
    today = today or config.today()
    quarter = None if grade in curriculum.NO_QUARTER_GRADES else curriculum.current_quarter(today)
    subjects = []
    for subj in subjects_for(grade):
        if not curriculum.topics_for(program["id"], grade, subj["id"]):
            continue
        focus = get_focus_topic(conn, sid, grade, subj["id"], today)
        quarters = _quarters(program["id"], grade, subj["id"], focus, today)
        shown = _chips_quarter(quarters, focus)
        subjects.append({**subj, "focus": focus, "quarters": quarters,
                         "now": shown["topics"] if shown else [],
                         "later": [q for q in quarters if q is not shown],
                         # 3 класс: уровень темы, которую сейчас проходим (другим классам — None, строки нет)
                         "level_text": focus_level_text(conn, sid, grade, subj["id"], focus)})
    return {"program": dict(program), "quarter": quarter, "quarter_title": _quarter_title(quarter), "subjects": subjects}


def subject_view(conn, sid, grade, subject_id, today=None):
    subj = SUBJECT_BY_ID.get(subject_id)
    if not subj or not has_subject(grade, subject_id):
        return None
    today = today or config.today()
    solved = _solved(conn, sid)
    focus = get_focus_topic(conn, sid, grade, subject_id, today)
    program = curriculum.PROGRAMS.get(get_program(conn, sid, grade)) if focus else None
    eid = exam_id_of(grade, subject_id)
    grouped = groups(grade, subject_id, solved, theory.seen_keys(conn, sid, eid) if eid else ())
    titles = _topic_titles(focus) if focus else set()
    for g in grouped:
        g["current"] = g["topic"] in titles
    if grade == 3:
        # уровень каждой темы (1–3) — на карточке темы; у других классов уровней тем нет, ключей нет
        levels = primary_difficulty.history(conn, sid, subject_id)
        for g in grouped:
            g["level"] = levels[g["topic"]].level
            g["level_text"] = level_text(g["level"])
    has_current = any(g["current"] for g in grouped)
    if has_current:
        grouped.sort(key=lambda g: (not g["current"],))
    done, total = _totals(grade, subject_id, solved)
    return {"subject": subj, "groups": grouped, "has_current": has_current,
            "done": done, "total": total,
            "program": dict(program) if program else None, "focus": focus["id"] if focus else None,
            "focus_topic": focus,
            "quarters": _quarters(program["id"], grade, subject_id, focus, today, solved) if program else []}


def answer(conn, sid, task, given, why=""):
    """Пишет попытку и двигает расписание повторения.

    Возвращает (верно, следующее задание или None, пометка ученику или None).
    Вызывать внутри `with conn`.
    """
    ok = check(task, given)
    scope = learn_aid.school_scope(task["grade"], task["subject"], True)
    note = record(conn, sid, task, ok, given, scope=scope, why=why)
    if task["grade"] == 3:
        nxt, _ = _pick_grade3(conn, sid, task["subject"], reserved=(task["id"],))
        return ok, nxt, note
    focus = get_focus_topic(conn, sid, task["grade"], task["subject"])
    nxt = next_open(task["grade"], task["subject"], task["id"], _solved(conn, sid),
                    focus=focus, exclude=_recent(conn, sid))
    return ok, nxt, note


def record(conn, sid, task, ok, given, *, scope=None, why=""):
    """Пишет попытку и ведёт расписание повторения. Возвращает пометку ученику или None."""
    if task["grade"] == 3 and not scope:
        scope = learn_aid.school_scope(3, task["subject"], True)
    created = config.now().isoformat() if task["grade"] == 3 else game.now_iso()
    attempt = conn.execute(
        "INSERT INTO primary_attempt (student_id, task_id, ok, given, created_at) VALUES (?, ?, ?, ?, ?)",
        (sid, task["id"], 1 if ok else 0, str(given or "")[:200], created))
    level = 0
    if scope:
        # Первая ошибка оставляет подсказку открытой для второй попытки.
        if ok or trailing_misses(conn, sid, task["id"]) >= 2:
            level = learn_aid.hint_close(conn, sid, scope, task["id"], ok)
        else:
            level = learn_aid.hint_used(conn, sid, scope, task["id"])
        if why:
            learn_aid.note_save(conn, sid, scope, task["id"], why, ok, level, topic=task["topic"], prompt=task["prompt"])
    if task["grade"] == 3:
        conn.execute("UPDATE primary_attempt SET hint_level = ? WHERE id = ?", (level, attempt.lastrowid))
    row = conn.execute("SELECT box, due FROM primary_review WHERE student_id = ? AND task_id = ?",
                       (sid, task["id"])).fetchone()
    if not ok:
        due = (config.today() + timedelta(days=1)).isoformat()
        conn.execute("INSERT INTO primary_review (student_id, task_id, box, due) VALUES (?, ?, 0, ?) "
                     "ON CONFLICT(student_id, task_id) DO UPDATE SET box = 0, due = excluded.due",
                     (sid, task["id"], due))
        return "Повторим завтра."
    if row and row["due"] <= config.today().isoformat():
        box = learn_aid.review_step(row["box"], level)
        if box >= len(REVIEW_INTERVALS):
            conn.execute("DELETE FROM primary_review WHERE student_id = ? AND task_id = ?", (sid, task["id"]))
            return "Выучено — больше не повторяем."
        due = (config.today() + timedelta(days=REVIEW_INTERVALS[box])).isoformat()
        conn.execute("UPDATE primary_review SET box = ?, due = ? WHERE student_id = ? AND task_id = ?",
                     (box, due, sid, task["id"]))
        return "Повторим через %d дн." % REVIEW_INTERVALS[box]
    return None


def _topic_next(topic_pool, current_id, solved, blocked):
    """Следующее задание темы только из статики: после текущего — первое нерешённое (дойдя до конца
    списка, с начала); всё решено — повтор не из последних попыток, если выбор есть."""
    order = [t["id"] for t in topic_pool]
    start = order.index(current_id) + 1 if current_id in order else 0
    rotated = topic_pool[start:] + topic_pool[:start]
    return next((t for t in rotated if t["id"] not in solved), None) or _topic_repeat(rotated, blocked)


def next_open(grade, subject, current_id, solved, focus=None, exclude=()):
    """Следующее задание после ответа. Есть тема, которую сейчас проходим, — следующее тоже из неё:
    у темы с генератором — задание её видов (исчерпаны — общий генератор предмета), у темы только
    из статики — следующее её задание, а когда всё решено — повтор внутри темы. Темы нет — как раньше:
    после генератора — снова генератор, после статики — следующее нерешённое из статики.
    exclude — последние попытки: их не повторяем, если есть другое.
    У предмета без статики (литературное чтение) нового нет — повторим любую карточку предмета,
    кроме последних попыток."""
    solved = set(solved) | {current_id}
    skip = solved | set(exclude or ())
    kinds = curriculum.kinds_for(focus) if focus else ()
    pool = tasks_for(grade, subject)
    topic_pool = [t for t in pool if t["topic"] in _topic_titles(focus)] if focus else pool
    if grade == 4:
        varied = _next_format(topic_pool, current_id, skip)
        if varied:
            return varied
    if focus and not kinds:
        return _topic_next(topic_pool, current_id, solved, set(exclude or ()))
    if current_id.startswith("gen-") or kinds:
        nxt = _gen_random(grade, subject, skip, tries=6, kinds=kinds or None)
        if not nxt and kinds:
            nxt = _gen_random(grade, subject, skip, tries=6)
        if nxt:
            return nxt
    if current_id.startswith("gen-"):
        fresh = next((t for t in pool if t["id"] not in skip), None) \
            or next((t for t in pool if t["id"] not in solved), None)
        return fresh or (None if pool else _repeat_card(grade, subject, set(exclude or ())))
    ids = [t["id"] for t in pool]
    if current_id not in ids:
        return None
    rest = pool[ids.index(current_id) + 1:]
    for t in rest:
        if t["id"] not in skip:
            return t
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
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Add, ast.Sub, ast.Mult,
               ast.FloorDiv, ast.Div, ast.USub, ast.UAdd)
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            raise ValueError(expr)
    return eval(compile(tree, "<expr>", "eval"), {"__builtins__": {}}, {})


def _validate():
    if len(BY_ID) != len(TASKS):
        raise RuntimeError("повторяется id задания начальной школы")
    for t in TASKS:
        if t["grade"] not in (3, 4) or t["subject"] not in SUBJECT_BY_ID:
            raise RuntimeError(t["id"])
        school_formats.validate(t, norm)
        if not t["prompt"] or not t["explain"] or not t["accept"]:
            raise RuntimeError(t["id"])
        if t["choices"] and t["accept"][0] not in t["choices"]:
            raise RuntimeError("ответ не среди кнопок: " + t["id"])
        if len({norm(c) for c in t["choices"]}) != len(t["choices"]):
            raise RuntimeError("кнопки совпадают: " + t["id"])
        if not check(t, t["accept"][0]) or check(t, "___нет___"):
            raise RuntimeError("проверка ответа сломана: " + t["id"])
        if "expr" in t and str(_arith(t["expr"])) != t["accept"][0]:
            raise RuntimeError("пример не сходится: %s (%s)" % (t["id"], t["expr"]))
        # 3 и 4 классы: вторая подсказка — своя у каждого задания и без ответа (иначе ученик видит общую фразу)
        if t["grade"] in THEORY_GRADES and t["subject"] in ("math", "russian", "world") and (
                not t.get("hint") or hint_leaks(t["hint"], t)):
            raise RuntimeError("нет подсказки без ответа: " + t["id"])
    for grade in (3, 4):
        has = {s["id"] for s in subjects_for(grade)}
        if set(EXTRA_ORDER.get(grade, ())) - has:
            raise RuntimeError("слот «Ещё» ссылается на предмет, которого нет в классе: %s" % grade)
        for subj in SUBJECT_BY_ID:
            n = counts().get((grade, subj), 0)
            # без статики бывает предмет только из карточек генератора (литературное чтение) — и класс,
            # где этого предмета нет
            if not n and (subj not in has or _bank_cards(grade, subj)):
                continue
            if n < 20 or (grade == 4 and n > 40):
                raise RuntimeError("число заданий %s %s: %s" % (grade, subj, n))


_validate()
