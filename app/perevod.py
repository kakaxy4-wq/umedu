"""Связка школьного плана 8 класса с переводным в 9 класс (umedu 1.6.11, AUDIT п.5).

Восьмиклассник на младшем пути занимается по школьному плану и дополнительно, не переходя на экзаменационный путь.
Раз в неделю он сдаёт короткий мини-пробник переводного по математике (perevod-9-2027): по одному номеру из каждой
темы, 15 минут, без подсказок. Результат показываем после всех заданий. Попытки пробника пишутся в тот же журнал, что и у
экзаменационного пути (skill_attempt / skill_state через knowledge.record), поэтому прогноз переводного
(knowledge.forecast) на обоих путях один и тот же. Если ученик перейдёт на экзаменационный путь, прогресс уже там.

Правило «не чаще раза в неделю» (пн–вс) обходится без новой таблицы: набор пробника недели детерминирован по
(ученик, неделя), обновление страницы не меняет задания. Сданным пробник считается, когда по каждому номеру
набора есть попытка с сидом этого набора. Из тех же строк восстанавливается история пробников (итоги по неделям).

Номера идут по кругу внутри темы: за столько недель, сколько в теме номеров, в пробнике побывает каждый номер темы.
То есть за 4 недели будут все 15 номеров экзамена.

Родителю восьмиклассника прогноз виден с первого дня, а не после первого пробника (parent_view: карточка на странице
ребёнка, parent_line: строка в карточке на /family). Запись в exam_enroll появляется только со сдачей, поэтому
карточка считается прямо из журнала. Пока данных нет, честно показываем «Прогноза пока нет».
"""
import random
from datetime import date, timedelta

from . import exam_model as em, knowledge as kn, students, u2_side

EXAM_ID = "perevod-9-2027"
LINK_GRADE = 8                 # переводной в 9 класс сдают восьмиклассники
PER_THEME = 1                  # номеров из каждой темы в недельном пробнике
MOCK_MINUTES = 15              # 5 тем × 3 минуты — как один предмет школьного плана
DEFAULT_GOAL = 4               # цель отметки, пока ученик не выбрал другую (как в форме выбора экзамена)
EPOCH = date(2026, 1, 5)       # понедельник: от него считается номер недели для ротации номеров
HISTORY_WEEKS = 8
WEAK_SHOWN = 3                  # «что подтянуть» родителю — не больше названий, чем в карточке экзамена (u2_web.WEAK_SHOWN)


def linked(st):
    """Ученик, для которого школьный план связан с переводным: 8 класс на младшем пути."""
    return bool(st and st.get("grade") == LINK_GRADE and students.is_junior_path(st))


def monday(today):
    return today - timedelta(days=today.weekday())


def exam():
    return em.load(EXAM_ID)


def next_when(today):
    """«с понедельника, 8 декабря» — когда откроется следующий пробник (правило: не чаще раза в неделю)."""
    d = monday(today) + timedelta(days=7)
    return "с понедельника, %d %s" % (d.day, u2_side.MONTHS[d.month])


def numbers(today):
    """Номера пробника недели: по PER_THEME из каждой темы, по кругу — каждая тема проходит все свои номера."""
    week = (monday(today) - EPOCH).days // 7
    out = []
    for g in exam()["groups"]:
        ns = sorted(g["tasks"])
        out += [ns[(week + i) % len(ns)] for i in range(min(PER_THEME, len(ns)))]
    return sorted(out)


def items(sid, today):
    """[(номер, сид варианта)] — набор пробника недели. Сиды зависят только от ученика и недели; условия
    внутри набора не повторяются (по отпечатку, как в мини-пробнике экзаменационного пути)."""
    from . import pick
    from . import u2_web                        # локально: u2_web тянет main и сам импортирует этот модуль
    r = random.Random("perevod|%s|%s|%s" % (EXAM_ID, sid, monday(today).isoformat()))
    out, seen = [], []
    for n in numbers(today):
        s = r.randrange(1, 10 ** 6)
        fp = u2_web._variant_fp(EXAM_ID, n, s)
        if fp and fp in seen:
            s = pick.choose_seed(lambda seed, n=n: u2_web._variant_fp(EXAM_ID, n, seed), seen, rng=r)
            fp = u2_web._variant_fp(EXAM_ID, n, s)
        if fp:
            seen.append(fp)
        out.append((n, s))
    return out


def _rows(conn, sid):
    return conn.execute("SELECT task_key, seed, score, given, day FROM skill_attempt WHERE student_id = ? AND exam_id = ?",
                        (sid, EXAM_ID)).fetchall()


def _result(rows, its):
    """Итог пробника с набором its по строкам журнала rows; None — пробник с этими вариантами не сдан
    (нет хотя бы одной попытки набора)."""
    have = {(r["task_key"], r["seed"]): r for r in rows}
    done = [have.get((str(n), s)) for n, s in its]
    if not its or any(r is None for r in done):
        return None
    day = max(r["day"] for r in done)
    d = date.fromisoformat(day)
    return {"day": day, "when": "%d %s" % (d.day, u2_side.MONTHS[d.month]),      # «5 декабря»
            "right": sum(r["score"] >= 1 for r in done), "total": len(its),
            "items": [{"n": n, "seed": s, "given": r["given"], "ok": r["score"] >= 1} for (n, s), r in zip(its, done)]}


def week_result(conn, sid, today):
    """Итог пробника текущей недели (dict) или None — на этой неделе его ещё не сдавали."""
    return _result(_rows(conn, sid), items(sid, today))


def history(conn, sid, today, weeks=HISTORY_WEEKS):
    """Сданные недельные пробники, новые первыми: за последние weeks недель, включая текущую."""
    rows = _rows(conn, sid)
    out = []
    for back in range(weeks):
        res = _result(rows, items(sid, today - timedelta(days=7 * back)))
        if res:
            out.append(res)
    return out


def fc_line(fc):
    """Прогноз одной строкой для карточек: без прикрас, с пометкой, если данных мало."""
    if not fc["attempts"]:
        return "Прогноза пока нет — появится после первого мини-пробника."
    if not fc["show_point"]:
        return "Прогноз: вилка «%s»–«%s» · данных пока мало (решено заданий: %s)" % (fc["grade_low"], fc["grade_high"], fc["attempts"])
    if fc["grade_low"] != fc["grade_high"]:
        return "Прогноз: «%s» · от «%s» до «%s»" % (fc["grade"], fc["grade_low"], fc["grade_high"])
    return "Прогноз: «%s» · уверенно" % fc["grade"]


def fc_short(fc):
    """Прогноз одной строкой ещё короче — для карточки ребёнка на /family (после «·» в общем тексте)."""
    if not fc["attempts"]:
        return "переводной в 9 класс: прогноза пока нет"
    if not fc["show_point"]:
        return "переводной в 9 класс: вилка «%s»–«%s», данных пока мало" % (fc["grade_low"], fc["grade_high"])
    return "прогноз переводного: «%s»" % fc["grade"]


def enrollment(conn, sid):
    return next((e for e in kn.exams_of(conn, sid) if e["exam_id"] == EXAM_ID), None)


def link(conn, sid):
    """Первый сданный пробник связывает ученика с экзаменом (exam_enroll): на экзаменационном пути прогноз и
    прогресс уже будут на месте. Выбранные раньше цель и дату не трогаем. Вызывать внутри `with conn:`."""
    if enrollment(conn, sid):
        return False
    kn.enroll(conn, sid, EXAM_ID, DEFAULT_GOAL, None)
    return True


def set_goal(conn, sid, goal):
    """Цель отметки на странице переводного: 3, 4 или 5; дата экзамена, если была, остаётся. False — мимо шкалы."""
    if goal not in (3, 4, 5):
        return False
    kn.enroll(conn, sid, EXAM_ID, goal, (enrollment(conn, sid) or {}).get("exam_date"))
    return True


def overview(conn, sid, today):
    """Всё для страницы переводного, карточек младшего пути и отчёта родителю: прогноз (та же модель, что на
    экзаменационном пути), темы с номерами, состояние пробника недели и история."""
    from . import u2_web                        # локально: u2_web тянет main и сам импортирует этот модуль
    exam_ = exam()
    enr = enrollment(conn, sid) or {"exam_id": EXAM_ID, "goal": DEFAULT_GOAL, "exam_date": None}
    states = kn.load_states(conn, sid, EXAM_ID)
    c = u2_web._card(enr, states, today)
    themes = []
    for g in c["groups"]:
        tasks = []
        for n in g["tasks"]:
            st = states.get(n) or {}
            tasks.append({**u2_web._task_info(exam_, n), "p": kn.decay(st, today)["p"], "n_try": st.get("n", 0)})
        themes.append({"name": g["name"], "p": g["p"], "pct": round(g["p"] * 100), "tasks": tasks,
                       "tried": sum(1 for t in tasks if t["n_try"])})
    rows = _rows(conn, sid)
    last = _result(rows, items(sid, today))
    tried = sorted((kn.decay(states[n], today)["p"], n) for n, st in states.items() if st["n"])
    hist = history(conn, sid, today)
    # «Прошлые мини-пробники»: history идёт с текущей недели, поэтому сданный на этой неделе — её первый элемент;
    # он показан отдельно («На этой неделе: …») и в список прошлых не входит.
    return {"c": c, "themes": themes, "last": last, "history": hist, "past": hist[1:] if last else hist,
            "next": next_when(today),
            "seen": sum(1 for st in states.values() if st["n"]),
            "right": len({r["task_key"] for r in rows if r["score"] >= 1}),      # номеров экзамена, решённых хотя бы раз
            "weak": [u2_web._task_info(exam_, n)["title"] for p, n in tried if p < u2_web.REVIEW_MIN_P],
            "max": exam_["max_points"],
            "mock": {"open": last is None, "minutes": MOCK_MINUTES, "count": len(numbers(today)),
                     "next": monday(today) + timedelta(days=7), "last": last},
            "fc_line": fc_line(c["fc"])}


def parent_view(conn, sid, st, today):
    """Карточка переводного для страницы ребёнка в кабинете родителя и по секретной ссылке — только у
    восьмиклассника на младшем пути (иначе None: родителю ученика 4 класса и девятиклассника с ОГЭ ничего не
    добавляется). Прогноз считает та же модель, что ученику: до первого мини-пробника честно говорим, что прогноза
    пока нет, пока попыток мало — показываем вилку (fc_line, fc_short)."""
    if not linked(st):
        return None
    p = overview(conn, sid, today)
    return {**p, "short": fc_short(p["c"]["fc"]), "weak": p["weak"][:WEAK_SHOWN]}


def parent_line(conn, sid, st, today):
    """Одна строка о переводном для карточки ребёнка на /family; None — остальным. Только прогноз, без истории:
    страница родителя считает её для каждого ребёнка."""
    if not linked(st):
        return None
    return fc_short(kn.forecast(exam(), kn.load_states(conn, sid, EXAM_ID), today))
