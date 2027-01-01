"""Слабые темы ребёнка 3–8 класса: для страницы ребёнка в кабинете родителя и воскресного отчёта в Telegram.

Одна функция view — для страницы (family_web._parent_ctx) и для отчёта (parent_bot.child_text), поэтому
в Telegram родитель видит то же, что и в кабинете.

Что считается слабой темой. Тема предмета попадает в список, если по ней есть хотя бы один признак:

1. Ошибка подтвердилась, и задание ждёт повторения. Подход к заданию длится до верного ответа или второй
   ошибки (правило 1.6.34, primary.trailing_misses): первая ошибка подхода — ещё не провал, у ребёнка
   остаётся вторая попытка, и родителю одна ошибка не показывается. Ошибка считается подтвердившейся,
   когда на задании их не меньше двух — две за один подход или на разных повторах. Такое задание стоит
   в primary_review, пока не пройдено расписание повторения (верные ответы через 1, 3, 7 и 14 дней),
   поэтому тема «ждёт повторения», а когда ребёнок её выравнивает, уходит из списка сама.
2. Последняя сданная входная проверка темы (entry_check, школьные темы 4–8 классов) с итогом
   «нужно разобраться». Признак снимается, когда проверку пересдали с итогом «знаю» или когда тема
   отработана — решены все её обычные задания (у 4 класса задания генератора темы идут в счёт), как
   считала страница предмета до 1.6.48. Задания новых форматов (пары, «лишнее», картинка) — дополнительные:
   на странице предмета они в счётчике темы вместе с обычными, а слабую тему закрывают обычные — отработанная
   раньше тема не становится слабой снова, и одних новых форматов для закрытия мало.

Одна ошибка на задании — не слабая тема: возможно, ребёнок тут же исправился на второй попытке.
Оценок, процентов и сравнений с другими детьми нет — только темы и что ждёт повторения. Ответов
и входных проверок ещё не было — блока на странице нет; они есть, а слабых тем нет — одна спокойная строка.

Новых таблиц нет: считаем по primary_attempt, primary_review, entry_check и темам заданий
(primary.get_task / junior.get_task, счёт тем без новых форматов — course_counts). Экзаменационный путь
(ОГЭ, ЕГЭ) здесь не показывается — у него свои карточки прогноза и слабых номеров.
"""
from . import junior, learn_aid, primary, students

CONFIRMED_ERRORS = 2     # ошибок на задании, после которых ошибка считается подтвердившейся (за подход или на разных повторах)
TG_LIMIT = 4             # тем в строке отчёта в Telegram, остальные — «и ещё N»
GAP_NOTE = "по входной проверке нужно разобраться"


def _plural(n, one, few, many):
    n10, n100 = n % 10, n % 100
    return one if n10 == 1 and n100 != 11 else (few if 2 <= n10 <= 4 and not 12 <= n100 <= 14 else many)


def _note(waiting, gap):
    """Часть строки темы после названия: сколько заданий ждут повторения и итог входной проверки."""
    parts = []
    if waiting:
        parts.append("1 задание ждёт повторения" if waiting == 1 else
                     "%d %s ждут повторения" % (waiting, _plural(waiting, "задание", "задания", "заданий")))
    if gap:
        parts.append(GAP_NOTE)
    return " · ".join(parts)


def _lcfirst(text):
    """«Деление» → «деление» в середине фразы отчёта; аббревиатуру («НОД и НОК») не трогаем."""
    text = str(text or "")
    return text[:1].lower() + text[1:] if len(text) > 1 and text[1].islower() else text


def _waiting(conn, sid, mod, grade):
    """Темы, где ошибки подтвердились и задания ждут повторения: (предмет, тема) → [сколько заданий, ближайший срок].

    Берём только задания расписания повторения текущего класса (после смены класса старые повторы в план
    не приходят) и только те, где ошибок на задании не меньше CONFIRMED_ERRORS."""
    queued = {}
    for r in conn.execute("SELECT task_id, due FROM primary_review WHERE student_id = ?", (sid,)):
        task = mod.get_task(r["task_id"])
        if task and task["grade"] == grade and task["subject"] in mod.SUBJECT_BY_ID:
            queued[r["task_id"]] = (task, r["due"])
    out = {}
    if not queued:
        return out
    rows = conn.execute("SELECT task_id, SUM(ok = 0) AS misses FROM primary_attempt WHERE student_id = ? "
                        "AND task_id IN (%s) GROUP BY task_id" % ",".join("?" * len(queued)), (sid, *queued))
    for r in rows:
        if r["misses"] < CONFIRMED_ERRORS:
            continue
        task, due = queued[r["task_id"]]
        topic = out.setdefault((task["subject"], task["topic"]), [0, due])
        topic[0] += 1
        topic[1] = min(topic[1], due)
    return out


def _gaps(conn, sid, mod, grade, subject_id, is_primary):
    """Темы предмета, где последняя входная проверка — «нужно разобраться», а обычные задания темы решены
    ещё не все (mod.course_counts — тот же счёт темы, что до заданий новых форматов 1.6.48)."""
    scope = learn_aid.school_scope(grade, subject_id, is_primary)
    status = {r[0]: r[1] for r in conn.execute(
        "SELECT topic, status FROM entry_check WHERE student_id = ? AND scope = ? AND finished_at IS NOT NULL "
        "ORDER BY id", (sid, scope))}                 # последняя сданная проверка темы перезаписывает прошлые
    bad = [t for t, s in status.items() if s == "gap"]
    if not bad:
        return set()
    known = set(learn_aid.topics_of(mod, grade, subject_id))
    counts = mod.course_counts(grade, subject_id, mod._solved(conn, sid))
    return {(subject_id, t) for t in bad
            if t in known and not (counts[t][1] and counts[t][0] >= counts[t][1])}


def _has_data(conn, sid, scopes):
    """Был ли хоть один школьный ответ или сданная входная проверка этого класса."""
    if conn.execute("SELECT 1 FROM primary_attempt WHERE student_id = ? LIMIT 1", (sid,)).fetchone():
        return True
    return bool(conn.execute("SELECT 1 FROM entry_check WHERE student_id = ? AND finished_at IS NOT NULL "
                             "AND scope IN (%s) LIMIT 1" % ",".join("?" * len(scopes)),
                             (sid, *scopes)).fetchone())


def view(conn, st):
    """Слабые темы ребёнка школьного пути (3–8 классы) или None, когда показывать нечего.

        {"topics": [{"subject", "subject_title", "topic", "waiting", "due", "gap", "note"}, …],
         "waiting": сколько заданий ждут повторения по всем темам}

    waiting — число заданий темы в расписании повторения с подтвердившимися ошибками, due — ближайший
    срок, gap — итог входной проверки «нужно разобраться», note — готовая строка для страницы.
    Темы с повторами идут первыми (у кого срок раньше), дальше — только с входной проверкой.
    None — ученик не на школьном пути либо ответов и входных проверок у него ещё нет.
    """
    sid, grade = st["id"], st.get("grade")
    is_primary = students.is_primary_grade(grade)
    mod = primary if is_primary else junior if students.is_junior_path(st) else None
    if mod is None:
        return None
    subjects = mod.subjects_for(grade)
    waiting = _waiting(conn, sid, mod, grade)
    gaps = set()
    for subj in subjects:
        gaps |= _gaps(conn, sid, mod, grade, subj["id"], is_primary)
    if not waiting and not gaps and not _has_data(
            conn, sid, [learn_aid.school_scope(grade, s["id"], is_primary) for s in subjects]):
        return None                                 # данных нет — блока на странице не будет
    subj_order = {s["id"]: i for i, s in enumerate(subjects)}
    topic_order = {(s["id"], t): i for s in subjects
                   for i, t in enumerate(learn_aid.topics_of(mod, grade, s["id"]))}
    topics = []
    for key in set(waiting) | gaps:
        n, due = waiting.get(key, (0, ""))
        topics.append({"subject": key[0], "subject_title": mod.SUBJECT_BY_ID[key[0]]["title"], "topic": key[1],
                       "waiting": n, "due": due, "gap": key in gaps, "note": _note(n, key in gaps)})
    topics.sort(key=lambda t: (not t["waiting"], t["due"], subj_order[t["subject"]],
                               topic_order.get((t["subject"], t["topic"]), len(topic_order))))
    return {"topics": topics, "waiting": sum(w[0] for w in waiting.values())}


def telegram_topics(data, limit=TG_LIMIT):
    """Названия тем для строки отчёта: «математика — деление, доли, русский язык — падежи» (предмет пишем один
    раз перед своими темами). Не больше limit тем, дальше — «и ещё N». Возвращает (список названий, сколько тем
    осталось за пределом)."""
    names, subject = [], None
    for t in data["topics"][:limit]:
        if t["subject_title"] != subject:
            names.append("%s — %s" % (_lcfirst(t["subject_title"]), _lcfirst(t["topic"])))
            subject = t["subject_title"]
        else:
            names.append(_lcfirst(t["topic"]))
    return names, max(0, len(data["topics"]) - len(names))
