"""Боковая панель десктопа (>=1024 px) на страницах umedu 2.0: серия дней, ближайшие повторы, статистика предмета.

Панель показывает только то, что уже есть в базе, и ничего не пишет. Школьный путь (3-8 классы) считает дни
занятий по журналу primary_attempt, повторы - по расписанию primary_review (junior.record / primary.record)."""
from datetime import date, timedelta

from . import config, students

WEEK_DAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
WEEKDAY_NAMES = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
MONTHS = ("", "января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")
CHART_DAYS = 14


def plural(n, one, few, many):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    return few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many


def _day_clause(d):
    """«Пт, 5 декабря» — короткий день недели и дата в родительном падеже."""
    return "%s, %d %s" % (WEEK_DAYS[d.weekday()].capitalize(), d.day, MONTHS[d.month])


def _attempt_days(conn, sid, since):
    """ISO-даты занятий начиная с `since` (дата): дни, когда была хотя бы одна попытка школьного задания."""
    rows = conn.execute("SELECT DISTINCT substr(created_at, 1, 10) FROM primary_attempt WHERE student_id = ? "
                        "AND substr(created_at, 1, 10) >= ?", (sid, since.isoformat())).fetchall()
    return {r[0] for r in rows}


def activity(conn, sid, today=None):
    """Серия дней занятий и неделя пн-вс — как kn.activity для экзаменационного пути, только по школьному журналу."""
    today = today or config.today()
    monday = today - timedelta(days=today.weekday())
    days = _attempt_days(conn, sid, min(monday, today - timedelta(days=400)))
    d, streak = (today if today.isoformat() in days else today - timedelta(days=1)), 0
    while d.isoformat() in days:
        streak += 1
        d -= timedelta(days=1)
    week = [(monday + timedelta(days=i)).isoformat() in days for i in range(7)]
    return {"streak": streak, "today": today.isoformat() in days, "week": week, "week_days": sum(week),
            "weekday": today.weekday(), "word": plural(streak, "день", "дня", "дней"),
            "week_word": plural(sum(week), "день", "дня", "дней")}


def day_counts(conn, sid, today=None, days=CHART_DAYS):
    """Сколько попыток было в каждый из последних `days` дней — столбики «Успехов»."""
    today = today or config.today()
    since = today - timedelta(days=days - 1)
    rows = conn.execute("SELECT substr(created_at, 1, 10) AS d, COUNT(*) FROM primary_attempt WHERE student_id = ? "
                        "AND substr(created_at, 1, 10) >= ? GROUP BY d", (sid, since.isoformat())).fetchall()
    counts = {r[0]: r[1] for r in rows}
    out = []
    for i in range(days):
        d = since + timedelta(days=i)
        n = counts.get(d.isoformat(), 0)
        out.append({"day": d, "n": n, "label": WEEK_DAYS[d.weekday()],
                    "title": "%s, %d %s: %s" % (WEEKDAY_NAMES[d.weekday()].capitalize(), d.day, MONTHS[d.month],
                                               plural_with(n, "задание", "задания", "заданий"))})
    return out


def plural_with(n, one, few, many):
    return "%d %s" % (n, plural(n, one, few, many))


def reviews(conn, sid, mod, grade, today=None, limit=3):
    """Ближайшие повторы по расписанию, сгруппированные по датам: сегодня (просроченные входят в план дня),
    завтра и дальше. Не больше `limit` строк и общее число повторов."""
    today = today or config.today()
    by_day = {}
    for r in conn.execute("SELECT task_id, due FROM primary_review WHERE student_id = ? AND due >= ? ORDER BY due",
                          (sid, today.isoformat())):
        task = mod.get_task(r["task_id"])
        if task and task["grade"] == grade:
            by_day.setdefault(r["due"], []).append(task)
    out = []
    for due, tasks in list(by_day.items())[:limit]:
        delta = (date.fromisoformat(due) - today).days
        titles = sorted({mod.SUBJECT_BY_ID[t["subject"]]["title"] for t in tasks if t["subject"] in mod.SUBJECT_BY_ID})
        out.append({"when": "Сегодня" if delta == 0 else "Завтра" if delta == 1 else _day_clause(date.fromisoformat(due)),
                    "today": delta == 0, "count": len(tasks), "titles": ", ".join(titles.lower() for titles in titles),
                    "count_word": plural(len(tasks), "задание", "задания", "заданий")})
    return {"rows": out, "total": sum(len(v) for v in by_day.values()), "more": max(0, sum(len(v) for v in by_day.values()) - sum(r["count"] for r in out))}


def today_side(conn, sid, st, mod, day, today=None):
    """Панель «Сегодня»: цель дня, серия, повторы и короткое «как заниматься»."""
    today = today or config.today()
    left = max(0, day["goal"] - day["done"])
    minutes = sum(it["minutes"] for it in day.get("recommended", []) if not it["done"] and not it.get("over"))
    how = (["Открой предмет из плана. Перед новым заданием будет «Разобраться» — 2-5 минут теории.",
            "Реши задание. Застрял — нажми «Подсказка».",
            "Объясни, как думал: пояснение увидит родитель."]
           if not students.is_primary_grade(st.get("grade")) else
           ["Открой задание из плана — по одному на предмет.",
            "Подумай и ответь. Застрял — нажми «Подсказка».",
            "Объясни, как думал: пояснение увидит родитель."])
    return {"left": left, "left_word": plural(left, "задание", "задания", "заданий"), "minutes": minutes,
            "act": activity(conn, sid, today), "reviews": reviews(conn, sid, mod, st["grade"], today), "how": how}


def subject(view, entry_info):
    """Панель страницы предмета: статистика, что подтянуть (темы начатые, но не завершённые), теория и входные проверки."""
    topics = []
    for g in view["groups"]:
        tasks = g["tasks"]
        total = g.get("total") or len(tasks)
        done = g.get("done")
        if done is None:
            done = sum(1 for t in tasks if t["done"])
        topics.append({"topic": g["topic"], "done": done, "total": total,
                       "pct": round(100 * done / total) if total else 0,
                       "next_id": next((t["id"] for t in tasks if not t["done"]), tasks[0]["id"] if tasks else None)})
    theory = [g["theory"] for g in view["groups"] if g.get("theory")]
    statuses = [info.get("status") for info in entry_info.values()]
    todo = next(((topic, info) for topic, info in entry_info.items() if not info.get("status")), None)
    done, total = view["done"], view["total"]
    return {
        "done": done, "total": total, "pct": view.get("pct") if view.get("pct") is not None else (round(100 * done / total) if total else 0),
        "topics_done": sum(1 for t in topics if t["total"] and t["done"] >= t["total"]), "topics_total": len(topics),
        "weak": sorted([t for t in topics if 0 < t["done"] < t["total"]], key=lambda t: t["pct"])[:3],
        "theory": {"seen": sum(1 for t in theory if t["seen"]), "all": len(theory)} if theory else None,
        "entry": {"know": statuses.count("know"), "gap": statuses.count("gap"), "todo": statuses.count(None),
                  "all": len(statuses), "next": {"n": todo[1]["n"], "topic": todo[0]} if todo else None} if entry_info else None,
    }
