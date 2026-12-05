"""Знания ученика и прогноз umedu 2.0 — чистые функции поверх модели экзамена (app/exam_model.py).

По каждой паре (ученик, номер экзамена) храним p — вероятность решить номер на экзамене, число попыток и дату
последней. Для развёрнутых номеров и критериев p — доля баллов, которую ученик в среднем получает.

- update: после попытки p сдвигается к результату (экспоненциальное сглаживание). Шаг больше на первых попытках,
  чтобы прогноз быстро «нащупал» уровень, и меньше потом, чтобы одна ошибка не обрушила его.
- decay: без практики p возвращается к стартовому значению с полураспадом HALF_LIFE_DAYS.
- forecast: ожидаемый первичный балл = Σ p × баллы; вилка — ±1,28σ (≈80%), σ сужается с числом попыток.
- plan: жадно берём номер с наибольшим ожидаемым приростом баллов за минуту.
"""
import math
from datetime import date, timedelta

from . import config, learn_aid
from . import exam_model as em

PRIOR = 0.3                   # p номера, по которому ничего не знаем
SELF_P = 0.7                  # исходная оценка для отметки «знаю» по номеру ОГЭ
SELF_WEIGHT = 0.4             # учитываем эту долю отклонения самооценки от PRIOR
HALF_LIFE_DAYS = 30
ALPHA_MIN, ALPHA_FIRST = 0.15, 0.5
LEARN_RATE = 0.25             # какую долю разрыва (1 − p) закрывает одна тренировка номера
MINUTES = {"extended": 15, "file": 20, "program": 15, "essay": 30, "experiment": 20}   # остальные — 3 минуты
MAX_REPS = 3                  # сколько раз один номер может стоять в плане на день
MASTERED_STREAK = 3           # столько верных подряд — номер освоен
WEEK_GOAL_DAYS = 5            # цель недели: столько дней с занятиями (пн–вс)
Z80 = 1.28


def task_minutes(task):
    return task.get("minutes") or MINUTES.get(task["answer"], 3)


def update(state, score, today=None, influence=1.0):
    """state = {'p', 'n', 'last'} или None; score — доля полученных баллов за попытку (0…1).

    influence < 1 уменьшает шаг. Так один мини-пробник не может сдвинуть прогноз на много баллов сразу.
    """
    # Первая зачтённая попытка заменяет самооценку ОГЭ.
    st = decay(None if state and state.get("self_source") else state, today)
    alpha = max(ALPHA_MIN, ALPHA_FIRST / (1 + st["n"])) * min(max(float(influence), 0.0), 1.0)
    p = st["p"] + alpha * (min(max(score, 0.0), 1.0) - st["p"])
    return {"p": round(p, 4), "n": st["n"] + 1, "last": (today or config.today()).isoformat()}


def decay(state, today=None):
    """p с учётом забывания на сегодня. Без даты последней попытки — как есть."""
    if state and state.get("self_source"):
        state = {"n": 0, "last": state["last"], "p": PRIOR + SELF_WEIGHT * (state["p"] - PRIOR)}
    if not state or not state.get("last"):
        return dict(state or {"p": PRIOR, "n": 0})
    days = ((today or config.today()) - date.fromisoformat(state["last"])).days
    k = 0.5 ** (max(days, 0) / HALF_LIFE_DAYS)
    return {**state, "p": round(PRIOR + (state["p"] - PRIOR) * k, 4)}


def _p(states, key, today):
    return decay(states.get(key), today)


CONFIDENCE_FULL = 8       # с этого числа попыток показываем точку, до этого — вилку
MOCK_PRIMARY_CAP = 3.0    # один пробник двигает ожидаемый первичный балл не сильнее, чем на столько


def forecast(exam, states, today=None):
    """Прогноз: ожидаемый первичный балл, вилка и перевод по шкале (отметка или тестовый балл).

    Упрощённая замена и общий пул вопросов весят меньше балла КИМ: иначе один лёгкий тест
    поднимает сразу несколько номеров. Пока попыток мало, доверие низкое и снаружи показывают вилку.
    """
    from .content import onsite_extra
    mean, var, expected, attempts = 0.0, 0.0, {}, 0
    self_count = know_count = 0
    self_points = band_extra = 0.0
    for key, pts in em.points(exam).items():
        st = _p(states, key, today)
        p = st["p"]
        attempts += st.get("n", 0)
        w = onsite_extra.weight(exam["id"], key)
        expected[key] = p * pts * w
        mean += expected[key]
        # неопределённость самого p: пока попыток мало, разброс шире биномиального
        spread = p * (1 - p)
        source = states.get(key, {}).get("self_source")
        if source and w:
            self_count += 1
            know_count += source == "know"
            self_points += expected[key]
            # Вилка покрывает и прогноз без самооценки, даже если ученик занизил оценку.
            band_extra += abs(p - PRIOR) * pts * w
            spread = max(spread, PRIOR * (1 - PRIOR))
        var += (pts * w) ** 2 * (spread + 0.25 / (1 + st.get("n", 0)))
    radius = Z80 * math.sqrt(var) + band_extra
    lo, hi = max(0, math.floor(mean - radius)), min(exam["max_points"], math.ceil(mean + radius))
    # условия (геометрия, грамотность) проверяем на ожидаемых баллах по номерам
    scaled = {k: em.result(exam, _scaled(expected, v)) for k, v in (("mid", mean), ("low", lo), ("high", hi))}
    key = "grade" if exam["scale"]["kind"] == "grade" else "test"
    confidence = round(attempts / (attempts + CONFIDENCE_FULL), 2)
    return {"primary": round(mean, 1), "low": lo, "high": hi, "attempts": attempts,
            "self_based": {"count": self_count, "points": round(self_points, 2), "know_count": know_count},
            "confidence": confidence, "show_point": attempts >= CONFIDENCE_FULL,
            key: scaled["mid"][key], key + "_low": scaled["low"][key], key + "_high": scaled["high"][key]}


def _scaled(expected, total):
    """Раскладывает total по номерам пропорционально ожидаемым баллам (с округлением, сумма = total)."""
    total = int(round(total))
    s = sum(expected.values())
    if s <= 0 or total <= 0:
        return {}
    raw = {k: v * total / s for k, v in expected.items()}
    out = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[:total - sum(out.values())]:
        out[k] += 1
    return out


def gain_per_minute(exam, task, states, today=None):
    p = _p(states, task["n"], today)["p"]
    return (1 - p) * task["points"] * LEARN_RATE / task_minutes(task)


def plan(exam, states, minutes=30, today=None, due=(), only=None):
    """План на день: сначала повторения с подошедшим сроком (due — номера), затем номера с наибольшим
    ожидаемым приростом баллов за минуту. Отдача убывает: после каждой запланированной тренировки p номера
    условно растёт на LEARN_RATE · (1 − p), так что слабый номер может встать в план несколько раз (до MAX_REPS),
    но только пока он выгоднее остальных. Возвращает [{'n', 'minutes', 'gain', 'why', 'times'}] в порядке
    первого появления номера."""
    by_n = {t["n"]: t for t in em.tasks(exam)}
    allowed = None if only is None else set(only)
    out, left = {}, minutes
    for n in due:
        if allowed is not None and n not in allowed:
            continue
        t = by_n.get(n)
        if t and task_minutes(t) <= left:
            out[n] = {"n": n, "minutes": task_minutes(t), "gain": 0.0, "why": "повторение", "times": 1}
            left -= task_minutes(t)
    p = {n: _p(states, n, today)["p"] for n in by_n}
    while left >= 3:
        best, best_g = None, 0.0
        for t in by_n.values():
            m = task_minutes(t)
            if (allowed is not None and t["n"] not in allowed) or t["n"] in due or m > left \
                    or out.get(t["n"], {}).get("times", 0) >= MAX_REPS:
                continue
            g = (1 - p[t["n"]]) * t["points"] * LEARN_RATE / m
            if g > best_g:
                best, best_g = t, g
        if not best:
            break
        n, m = best["n"], task_minutes(best)
        it = out.setdefault(n, {"n": n, "minutes": 0, "gain": 0.0, "why": "больше всего баллов за минуту", "times": 0})
        it["minutes"] += m
        it["gain"] = round(it["gain"] + best_g * m, 2)
        it["times"] += 1
        p[n] += LEARN_RATE * (1 - p[n])
        left -= m
    return list(out.values())


MASTER_P = 0.9                # «освоить номер» для пути к цели — довести шанс до 90 %


def path_to_goal(exam, states, goal, today=None, only=None):
    """Самый короткий по времени путь к цели: жадно берём номер (или критерий), освоение которого до MASTER_P даёт
    больше всего ожидаемых баллов на минуту тренировки, пока прогноз не дойдёт до цели. Возвращает
    {'steps': [{'n', 'p', 'reps'}], 'reached': bool}; reps — сколько тренировок нужно по модели plan."""
    key = "grade" if exam["scale"]["kind"] == "grade" else "test"
    states = {k: dict(v) for k, v in states.items()}
    by_n = {t["n"]: t for t in em.tasks(exam)}
    steps = []
    while forecast(exam, states, today)[key] < goal:
        best = None
        for n, pts in em.points(exam).items():
            if only is not None and n not in only:
                continue
            p = _p(states, n, today)["p"]
            if p >= MASTER_P or any(s["n"] == n for s in steps):
                continue
            minutes = task_minutes(by_n[n]) if n in by_n else 5      # критерий сочинения — часть одной работы
            score = ((MASTER_P - p) * pts / minutes, pts)
            if best is None or score > best[0]:
                best = (score, n, p)
        if not best:
            return {"steps": steps, "reached": False}
        _, n, p = best
        reps = math.ceil(math.log((1 - MASTER_P) / (1 - p)) / math.log(1 - LEARN_RATE))
        steps.append({"n": n, "p": p, "reps": reps})
        states[n] = {"p": MASTER_P, "n": max(states.get(n, {}).get("n", 0), 1), "last": (today or config.today()).isoformat()}
    return {"steps": steps, "reached": True}


PROJECT_MAX_DAYS = 400


def project(exam, states, today, until, minutes_per_day):
    """Прогноз на дату экзамена: каждый день до неё занимаемся minutes_per_day минут по плану (тренировка поднимает
    p на LEARN_RATE · (1 − p), как в plan), между тренировками действует забывание. Минуты копим, поэтому и
    «5 минут в день» даёт тренировку раз в несколько дней."""
    states = {k: dict(v) for k, v in states.items()}
    days = min((until - today).days, PROJECT_MAX_DAYS)
    bank = 0.0
    for i in range(1, days + 1):
        d = today + timedelta(days=i)
        bank += minutes_per_day
        if bank < 3:
            continue
        spent = 0
        for it in plan(exam, states, int(bank), d):
            st = decay(states.get(it["n"]), d)
            p = st["p"]
            for _ in range(it["times"]):
                p += LEARN_RATE * (1 - p)
            states[it["n"]] = {"p": round(p, 4), "n": st.get("n", 0) + it["times"], "last": d.isoformat()}
            spent += it["minutes"]
        bank -= spent
    return forecast(exam, states, until)


def split_minutes(gaps, minutes):
    """Делит время между предметами пропорционально разрыву «цель − прогноз» (не меньше 0).
    gaps = {предмет: разрыв}; при нулевых разрывах — поровну. Минуты кратны 5."""
    if not gaps:
        return {}
    g = {k: max(v, 0) for k, v in gaps.items()}
    s = sum(g.values())
    share = {k: (v / s if s else 1 / len(g)) for k, v in g.items()}
    out = {k: int(minutes * v // 5 * 5) for k, v in share.items()}
    for k in sorted(share, key=lambda k: -share[k]):
        if sum(out.values()) + 5 > minutes:
            break
        out[k] += 5
    return out


# --- хранение (таблицы exam_enroll, skill_state в app/db.py) ---

def enroll(conn, sid, exam_id, goal=None, exam_date=None):
    em.load(exam_id)                                   # неизвестный экзамен — ошибка сразу, а не мусор в базе
    conn.execute("INSERT INTO exam_enroll (student_id, exam_id, goal, exam_date, created_at) VALUES (?, ?, ?, ?, ?) "
                 "ON CONFLICT(student_id, exam_id) DO UPDATE SET goal = excluded.goal, exam_date = excluded.exam_date",
                 (sid, exam_id, goal, exam_date, config.today().isoformat()))


def exams_of(conn, sid):
    return [dict(r) for r in conn.execute("SELECT exam_id, goal, exam_date FROM exam_enroll WHERE student_id = ? "
                                          "ORDER BY created_at, exam_id", (sid,))]


def load_states(conn, sid, exam_id):
    rows = conn.execute("SELECT task_key, p, n, last FROM skill_state WHERE student_id = ? AND exam_id = ?", (sid, exam_id))
    states = {(int(k) if k.isdigit() else k): {"p": p, "n": n, "last": last} for k, p, n, last in rows}
    if exam_id.startswith("oge-"):
        # При n = 0 в skill_state хранится исходный ответ анкеты, в том числе у старых учеников.
        for st in states.values():
            if st["n"] == 0:
                st["self_source"] = "section"
        for topic, status in learn_aid.status_map(conn, sid, exam_id).items():
            key = int(topic) if topic.isdigit() else topic
            if status == "know" and not states.get(key, {}).get("n"):
                states[key] = {"p": SELF_P, "n": 0, "last": None, "self_source": "know"}
        if exam_id == "oge-inf-2026" and any(st.get("self_source") for st in states.values()):
            from . import oge_drill
            for number in oge_drill.attempted_numbers(conn, sid):
                if states.get(number, {}).get("self_source"):
                    del states[number]
    return states


def log_forecast(conn, sid, exam_id, today=None):
    """Пересчитывает прогноз и записывает его за сегодня (одна строка в день, последняя попытка дня побеждает)."""
    today = today or config.today()
    exam = em.load(exam_id)
    fc = forecast(exam, load_states(conn, sid, exam_id), today)
    key = "grade" if exam["scale"]["kind"] == "grade" else "test"
    conn.execute("INSERT INTO forecast_log (student_id, exam_id, day, primary_mean, low, high, result) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(student_id, exam_id, day) DO UPDATE SET "
                 "primary_mean = excluded.primary_mean, low = excluded.low, high = excluded.high, result = excluded.result",
                 (sid, exam_id, today.isoformat(), fc["primary"], fc["low"], fc["high"], fc[key]))
    return fc


def history(conn, sid, exam_id, days=90, today=None):
    since = ((today or config.today()) - timedelta(days=days)).isoformat()
    return [dict(r) for r in conn.execute(
        "SELECT day, primary_mean, low, high, result FROM forecast_log WHERE student_id = ? AND exam_id = ? AND day >= ? "
        "ORDER BY day", (sid, exam_id, since))]


def seed(conn, sid, exam_id, key, p, today=None):
    """Стартовое p по самооценке ученика. Попыткой не считается (n = 0 — вилка прогноза остаётся широкой) и не
    затирает номер, по которому уже были попытки."""
    conn.execute("INSERT INTO skill_state (student_id, exam_id, task_key, p, n, last) VALUES (?, ?, ?, ?, 0, ?) "
                 "ON CONFLICT(student_id, exam_id, task_key) DO UPDATE SET p = excluded.p, last = excluded.last "
                 "WHERE skill_state.n = 0",
                 (sid, exam_id, str(key), round(min(max(p, 0.0), 1.0), 4), (today or config.today()).isoformat()))


def record(conn, sid, exam_id, key, score, today=None, seed=None, given=None, update_state=True, influence=1.0,
           hint_level=None):
    """Записывает попытку по номеру (или критерию) и возвращает новое состояние.

    У верного ответа вес подсказки умножается на вес тренировки или пробника. Если подсказку
    уже закрыли для записи пояснения, передают её уровень. Иначе берём его по варианту задания.
    update_state=False — тренировка части навыка: попытка есть в журнале, прогноз по номеру не меняется.
    """
    exam = em.load(exam_id)
    if key not in em.points(exam):
        raise KeyError(f"{exam_id}: нет номера {key!r}")
    if seed is not None and hint_level is None:
        hint_level = learn_aid.hint_close(conn, sid, exam_id, f"{key}:{seed}", score >= 1)
    if score >= 1 and hint_level:
        influence *= learn_aid.hint_weight(hint_level)
    if not update_state:
        # московская дата, а не UTC: тренировка после полуночи по МСК должна попадать в «сегодня»
        day = (today or config.today()).isoformat()
        conn.execute("INSERT INTO skill_attempt (student_id, exam_id, task_key, score, seed, given, day) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)", (sid, exam_id, str(key), score, seed, given, day))
        return load_states(conn, sid, exam_id).get(key)
    st = update(load_states(conn, sid, exam_id).get(key), score, today, influence)
    conn.execute("INSERT INTO skill_state (student_id, exam_id, task_key, p, n, last) VALUES (?, ?, ?, ?, ?, ?) "
                 "ON CONFLICT(student_id, exam_id, task_key) DO UPDATE SET p = excluded.p, n = excluded.n, last = excluded.last",
                 (sid, exam_id, str(key), st["p"], st["n"], st["last"]))
    conn.execute("INSERT INTO skill_attempt (student_id, exam_id, task_key, score, seed, given, day) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)", (sid, exam_id, str(key), score, seed, given, st["last"]))
    return st


def activity(conn, sid, today=None):
    """Дни занятий по журналу попыток: серия (дней подряд, сегодняшний ещё не потерян, пока он не кончился)
    и неделя пн–вс — какие дни уже были."""
    today = today or config.today()
    monday = today - timedelta(days=today.weekday())
    since = min(monday, today - timedelta(days=400)).isoformat()
    days = {date.fromisoformat(d) for (d,) in conn.execute(
        "SELECT DISTINCT day FROM skill_attempt WHERE student_id = ? AND day >= ?", (sid, since))}
    d, streak = (today if today in days else today - timedelta(days=1)), 0
    while d in days:
        streak += 1
        d -= timedelta(days=1)
    week = [monday + timedelta(days=i) in days for i in range(7)]
    return {"streak": streak, "today": today in days, "week": week, "week_days": sum(week), "goal": WEEK_GOAL_DAYS,
            "weekday": today.weekday()}


def streaks(conn, sid, exam_id):
    """{номер: {'streak': верных подряд с конца, 'last': балл последней попытки}} по журналу попыток."""
    out = {}
    for k, score in conn.execute("SELECT task_key, score FROM skill_attempt WHERE student_id = ? AND exam_id = ? "
                                 "ORDER BY id DESC", (sid, exam_id)):
        key = int(k) if k.isdigit() else k
        s = out.get(key)
        if s is None:
            out[key] = {"streak": int(score >= 1), "last": score, "open": score >= 1}
        elif s["open"]:
            if score >= 1:
                s["streak"] += 1
            else:
                s["open"] = False
    return {k: {"streak": s["streak"], "last": s["last"]} for k, s in out.items()}
