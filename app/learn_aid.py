"""umedu 1.6.7: входная проверка темы, подсказка-минимум и «объясни, как думал».

Идеи взяты из LearnHarness (AGPL-3.0, github.com/amosblomqvist/learnharness): проверка перед темой, план от пробелов,
намёк по шагам, короткое пояснение ученика. Код написан для umedu заново. Всё на готовых заданиях банка, без LLM.

Модуль не импортирует junior/primary на уровне файла (они сами берут отсюда карту пробелов): модуль темы
передаётся параметром. Все данные привязаны к student_id; чужие строки по id не читаются.
"""
import json
import random
import re
from datetime import datetime, timedelta

ENTRY_MIN = 5            # меньше вопросов по теме — проверку не предлагаем
ENTRY_MAX = 7
KNOW_MAX_WRONG = 1       # «знаю» — не больше одной ошибки
NOTE_MAX = 500
HINT_LEVELS = 2          # 1 — минимальный намёк, 2 — полная подсказка (ответ не раскрывает)

HINT_INFLUENCE = (1.0, 0.6, 0.3)  # доля обычного шага модели после верного ответа

STATUS_TITLE = {"know": "знаю", "gap": "нужно разобраться"}
STALE = "stale"          # открыта, но не сдана: «хвост» захода до 1.6.8 (GET создавал строку) или сбой между
                         # созданием и сдачей. Не «знаю» и не «пробел», не попытка: finished_at остаётся пустым,
                         # поэтому entry_count / status_map / results её не видят (1.6.10)


def _now():
    return datetime.now().isoformat(timespec="seconds")


def school_scope(grade, subject, is_primary):
    return "%s-%s-%s" % ("pr" if is_primary else "jr", subject, grade)


def clean_text(text, limit=NOTE_MAX):
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(text or "")).replace("\r\n", "\n").strip()
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s[:limit].strip()


# Входная проверка
def topics_of(mod, grade, subject):
    """Темы предмета в порядке банка; номер в адресе — позиция с единицы."""
    return list(dict.fromkeys(t["topic"] for t in mod.tasks_for(grade, subject)))


def _gen_kinds(mod, grade, subject, topic):
    """Виды генератора начальной школы, чья тема совпадает с темой статики."""
    if getattr(mod, "__name__", "").rsplit(".", 1)[-1] != "primary":
        return ()
    from .content import primary_gen
    avail = primary_gen.KINDS_BY_SUBJECT.get((grade, subject), ())
    return tuple(k for k, title in primary_gen.TOPICS.items() if title == topic and k in avail)


def entry_ready(mod, grade, subject, topic):
    """Можно ли собрать 5+ вопросов: статика темы плюс генератор того же вида."""
    n = sum(1 for t in mod.tasks_for(grade, subject) if t["topic"] == topic)
    if _gen_kinds(mod, grade, subject, topic):
        n = max(n, ENTRY_MIN)
    return n >= ENTRY_MIN


def entry_rng(*parts):
    """Детерминированный генератор набора: ученик + область + тема (+ номер попытки)."""
    return random.Random("|".join(str(p) for p in parts))


def pick_entry_tasks(mod, grade, subject, topic, rng=None):
    """5–7 заданий темы: сначала статика (перемешана), недостающее добирает генератор того же вида."""
    rng = rng or random
    static = [t for t in mod.tasks_for(grade, subject) if t["topic"] == topic]
    rng.shuffle(static)
    out = static[:ENTRY_MAX]
    kinds = _gen_kinds(mod, grade, subject, topic)
    if kinds and len(out) < ENTRY_MIN + 1:
        from .content import primary_gen
        seen = {t["id"] for t in out}
        for _ in range(30):
            if len(out) >= ENTRY_MIN + 1:
                break
            task = primary_gen.make_random(grade, subject, seen, kinds=kinds, rng=rng)
            if task and task["id"] not in seen:
                seen.add(task["id"])
                out.append(task)
    return out[:ENTRY_MAX]


def close_stale(conn, sid=None):
    """Закрыть открытые строки (finished_at IS NULL) статусом STALE: все или одного ученика. Возвращает, сколько закрыли.
    С 1.6.8 строка создаётся только при отправке ответов и сдаётся в том же запросе, поэтому любая открытая
    строка — брошенный «хвост»: GET её не показывает, POST со старым check id не принимает.
    Вызывается при старте (app.db.init_db, по флагу в settings) и лениво при отправке ответов.
    Идемпотентно: повторный вызов ничего не меняет, сданные строки не трогает."""
    sql, args = "UPDATE entry_check SET status = ? WHERE finished_at IS NULL AND status IS NOT ?", [STALE, STALE]
    if sid is not None:
        sql += " AND student_id = ?"
        args.append(sid)
    return conn.execute(sql, args).rowcount


def entry_create(conn, sid, scope, topic, items):
    cur = conn.execute("INSERT INTO entry_check (student_id, scope, topic, tasks, created_at) VALUES (?, ?, ?, ?, ?)",
                       (sid, scope, str(topic), json.dumps(list(items)), _now()))
    return cur.lastrowid


def entry_row(conn, sid, check_id):
    """Строка проверки, только если она этого ученика."""
    try:
        cid = int(check_id)
    except (TypeError, ValueError):
        return None
    return conn.execute("SELECT * FROM entry_check WHERE id = ? AND student_id = ?", (cid, sid)).fetchone()


def entry_finish(conn, sid, check_id, oks, answers):
    """Сохранить результат: oks — список True/False по порядку заданий. Сданную проверку второй раз не пишем,
    закрытый «хвост» (STALE) не досдаём — это не попытка."""
    row = entry_row(conn, sid, check_id)
    if not row or row["finished_at"] or row["status"] == STALE:
        return None
    total = len(oks)
    right = sum(1 for o in oks if o)
    status = "know" if total - right <= KNOW_MAX_WRONG else "gap"
    # В 3 классе результат проверки и ответ в ту же секунду меняют уровень по очереди.
    finished = _now()
    if row["scope"] in ("pr-math-3", "pr-russian-3", "pr-world-3"):
        finished = datetime.now().astimezone().isoformat(timespec="microseconds")
    cur = conn.execute(
        "UPDATE entry_check SET finished_at = ?, right_count = ?, total = ?, status = ?, answers = ? "
        "WHERE id = ? AND student_id = ? AND finished_at IS NULL AND status IS NOT ?",
        (finished, right, total, status, json.dumps([str(a)[:100] for a in answers], ensure_ascii=False), row["id"], sid, STALE))
    if not cur.rowcount:
        return None
    return {"right": right, "total": total, "status": status}


def entry_count(conn, sid, scope, topic):
    """Сколько проверок темы ученик уже сдал. Это же номер следующей попытки: из него строится набор
    и он едет в форме, поэтому повторный POST старой формы второй записи не создаёт."""
    return conn.execute("SELECT COUNT(*) FROM entry_check WHERE student_id = ? AND scope = ? AND topic = ? "
                        "AND finished_at IS NOT NULL", (sid, scope, str(topic))).fetchone()[0]


def entry_submit(conn, sid, scope, topic, items, oks, answers, attempt):
    """Создать строку проверки и сразу завершить её. Строка появляется только при отправке ответов.
    attempt — номер попытки, для которой собран набор (сколько было сдано, когда открыли страницу).
    Не совпал с текущим: форму уже сдали (повторный POST) или подделали, ничего не пишем.
    Возвращает (итог как entry_finish, id строки)."""
    if attempt != entry_count(conn, sid, scope, topic):
        return None, None
    cid = entry_create(conn, sid, scope, topic, items)
    return entry_finish(conn, sid, cid, oks, answers), cid


def status_map(conn, sid, scope):
    """{тема: 'know' | 'gap'} — последняя сданная проверка каждой темы области."""
    out = {}
    for r in conn.execute("SELECT topic, status FROM entry_check WHERE student_id = ? AND scope = ? "
                          "AND finished_at IS NOT NULL ORDER BY id", (sid, scope)):
        out[r["topic"]] = r["status"]
    return out


def results(conn, sid, limit=60):
    """Последние сданные проверки (по одной на тему) — для страницы родителя и «Я»."""
    rows = conn.execute("SELECT id, scope, topic, right_count, total, status, finished_at FROM entry_check "
                        "WHERE student_id = ? AND finished_at IS NOT NULL ORDER BY id DESC LIMIT ?",
                        (sid, limit * 3)).fetchall()
    seen, out = set(), []
    for r in rows:
        key = (r["scope"], r["topic"])
        if key in seen:
            continue
        seen.add(key)
        out.append(dict(r))
        if len(out) >= limit:
            break
    return out


def order_by_status(tasks, status):
    """Нерешённые задания: сначала темы с пробелом, потом без отметки, в конце «знаю». Порядок внутри темы прежний."""
    rank = {"gap": 0, "know": 2}
    return sorted(tasks, key=lambda t: rank.get(status.get(t["topic"]), 1))


def gap_first(tasks, status):
    """Первое нерешённое задание темы с пробелом или None."""
    return next((t for t in tasks if status.get(t["topic"]) == "gap"), None)


# Подсказка-минимум
def hint_weight(level):
    """Доля шага модели для верного ответа с этим уровнем подсказки."""
    return HINT_INFLUENCE[level]


def review_step(box, level):
    """Коробка после верного ответа в срок. Без подсказки — шаг вперёд, после намёка
    остаёмся на месте, после полной — шаг назад. Ниже коробки 0 (повтор завтра) не опускаемся.
    Шаг за последнюю коробку завершает повторение. При ошибке всегда сбрасываем в 0.
    """
    return max(0, box + 1 - level)


def _answer_tokens(answers):
    return [str(a).strip().lower() for a in answers if len(str(a).strip()) >= 2]


def leaks(text, answers):
    """Подсказка не должна содержать ответ целым словом или числом (однобуквенные ответы не проверяем)."""
    low = str(text or "").lower()
    for a in _answer_tokens(answers):
        if re.search(r"(?<![\w.,-])" + re.escape(a) + r"(?![\w])", low):
            return True
    return False


def minimal_nudge(task):
    """Уровень 1: только вид задания и тема, без чисел и слов условия."""
    if task.get("nudge"):
        return task["nudge"]
    if task.get("subject") == "inf" and task.get("grade") == 8:
        from .content.junior_inf8 import task_nudge
        return task_nudge(task)
    topic = task.get("topic") or ""
    tail = " Тема: «%s»." % topic if topic else ""
    if task.get("choices"):
        return "Сначала отбрось варианты, которые точно не подходят." + tail
    accept = [str(a) for a in task.get("accept") or []]
    if accept and all(re.fullmatch(r"-?\d+", a) for a in accept):
        return "Подумай, какое правило или действие здесь нужно. Что известно, а что надо найти?" + tail
    if accept and all(len(a) == 1 for a in accept):
        return "Вспомни правило темы и проверь слово по нему." + tail
    return "Перечитай условие по частям и найди, о чём именно спрашивают." + tail


def school_hint_texts(mod, task):
    """Две подсказки школьного задания: [минимум, полная]. Полная — подсказка банка без ответа."""
    answers = task.get("accept") or []
    first = minimal_nudge(task)
    if leaks(first, answers):
        first = minimal_nudge({**task, "topic": ""})
    second = str(mod.hint_for(task) or "").strip()
    if not second or second == first or leaks(second, answers):
        second = "Выпиши, что известно, вспомни правило и проверь каждый шаг. Если не выходит — открой «Разобраться»."
    return [first, second]


def oge_hint_texts(title, answer, first_step):
    """Две подсказки номера ОГЭ: [минимум, полная = первый шаг решения без ответа]."""
    first = "Тема номера: «%s». Выпиши, что дано и что нужно найти, и вспомни нужное правило или формулу." % title
    second = str(first_step or "").strip()
    if not second or leaks(second, [answer]):
        second = "Разбей задачу на шаги и считай по порядку. Если не получается — открой теорию «Разобраться»."
    return [first, second]


def hint_used(conn, sid, scope, task_id):
    """Самый высокий уровень подсказки, взятый до ответа (0 — не брал)."""
    row = conn.execute("SELECT MAX(level) FROM hint_log WHERE student_id = ? AND scope = ? AND task_id = ? "
                       "AND closed_at IS NULL", (sid, scope, str(task_id))).fetchone()
    return row[0] or 0


def hint_next(conn, sid, scope, task_id, levels=HINT_LEVELS):
    """Выдать следующий уровень по порядку. Уровень выбирает сервер, а не запрос: сразу полную не получить."""
    cur = hint_used(conn, sid, scope, task_id)
    if cur >= levels:
        return cur
    hint_open(conn, sid, scope, task_id, cur + 1)
    return cur + 1


def hint_open(conn, sid, scope, task_id, level):
    """Записать показанный уровень. В старом русском тренажёре правило открывается сразу целиком."""
    conn.execute("INSERT OR IGNORE INTO hint_log (student_id, scope, task_id, level, created_at) VALUES (?, ?, ?, ?, ?)",
                 (sid, scope, str(task_id), level, _now()))


def hints_shown(conn, sid, scope, task_id, texts):
    """Тексты уже взятых подсказок: [(уровень, текст)]."""
    return [{"level": i, "text": texts[i - 1]} for i in range(1, hint_used(conn, sid, scope, task_id) + 1)
            if i <= len(texts)]


def hint_close(conn, sid, scope, task_id, ok):
    """Ответ дан: открытые подсказки закрываются этим ответом. Возвращает взятый уровень (0 — без подсказки)."""
    rows = conn.execute("UPDATE hint_log SET closed_at = ?, ok = ? WHERE student_id = ? AND scope = ? "
                        "AND task_id = ? AND closed_at IS NULL RETURNING level",
                        (datetime.now().isoformat(timespec="microseconds"), int(ok), sid, scope, str(task_id)))
    return max((row[0] for row in rows), default=0)


def hint_stats(conn, sid, days=14):
    """Для родителя и «Я»: в скольких ответах была подсказка, какой уровень, сколько из них верных."""
    since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    rows = conn.execute("SELECT scope, task_id, closed_at, MAX(level) AS lvl, MAX(ok) AS ok FROM hint_log "
                        "WHERE student_id = ? AND closed_at IS NOT NULL AND closed_at >= ? "
                        "GROUP BY scope, task_id, closed_at", (sid, since)).fetchall()
    return {"answers": len(rows), "minimal": sum(1 for r in rows if r["lvl"] == 1),
            "full": sum(1 for r in rows if r["lvl"] >= 2), "right": sum(1 for r in rows if r["ok"]), "days": days}


# «Объясни, как думал»
def note_save(conn, sid, scope, task_id, text, ok, hints, topic="", prompt=""):
    """Сохранить пояснение к ответу. Пустое не пишем. Возвращает True, если записано."""
    text = clean_text(text)
    if not text:
        return False
    conn.execute("INSERT INTO thought_note (student_id, scope, task_id, topic, prompt, text, ok, hints, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (sid, scope, str(task_id), clean_text(topic, 120), clean_text(prompt, 160), text,
                  1 if ok else 0, int(hints or 0), _now()))
    return True


def notes_recent(conn, sid, limit=20):
    """Последние заметки — как их показывают (страницы ученика и родителя): условие задания 3 класса
    приходит без маркера звёздочки и с признаком star (primary.shown_item); в базе заметка не меняется."""
    from . import primary  # лениво: primary сам импортирует learn_aid
    return [primary.shown_item(dict(r), id_key="task_id") for r in conn.execute(
        "SELECT id, scope, task_id, topic, prompt, text, ok, hints, created_at FROM thought_note "
        "WHERE student_id = ? ORDER BY id DESC LIMIT ?", (sid, limit))]


def parent_block(conn, sid):
    """Всё новое для страницы родителя одним словарём."""
    return {"stats": hint_stats(conn, sid), "notes": notes_recent(conn, sid, 12), "entry": results(conn, sid, 30)}
