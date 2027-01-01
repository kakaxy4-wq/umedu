"""umedu 2.0: подготовка к ОГЭ/ЕГЭ с прогнозом балла. Четыре вкладки, выбор экзамена и тренажёр по номерам.

Раздел /u2 включается флагом CQ_UMEDU2=1; без него все адреса раздела отвечают 404, действующий сайт не меняется.
Данные — app/knowledge.py (знания по номерам, прогноз, план) поверх app/exam_model.py (номера и шкалы).
"""
import json
import random
import re
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import school_formats
from . import teacher_lesson
from . import theory
from . import account, auth, certificates, challenge, config, family, junior, labs, learn_aid, oge_drill, perevod, primary, recovery, russian, weekly_check
from . import exam_model as em
from . import knowledge as kn
from .content import inf_gen, math_gen, oge_gen, oge_u2, oge16_gen, onsite_extra, phys_gen
from .content import robot as robot_content
from .content.oge import OGE_NUMBERS
from .content.ru import RULES as RU_RULES
from . import pick, school_assign, u2_badges, u2_gamification, u2_onsite, u2_prizes, u2_side, u2_theme
from .db import get_db
from . import students
from .main import back, need_sid, only_student, render, subject_id


def _enabled():
    if not config.UMEDU2:
        raise HTTPException(404)


router = APIRouter(prefix="/u2", dependencies=[Depends(_enabled)])

DAILY_MINUTES = 30            # по умолчанию; ученик меняет во вкладке «Я»
SUBJECT_DAY_MINUTES = 15      # «как семечки»: на один предмет в день не больше 15 минут, теория — внутри этих минут
MINUTE_CHOICES = (15, 30, 45, 60, 90)
REVIEW_AFTER_DAYS = 14        # номер, к которому не возвращались столько дней, попадает в план как повторение
REVIEW_MIN_P = 0.6
BANKS = {"oge-math-2026": math_gen.OGE, "ege-math-profile-2026": math_gen.EGE_PROFILE, "ege-inf-2026": inf_gen.EGE,
         "ege-math-base-2026": math_gen.EGE_BASE, "oge-phys-2026": phys_gen.OGE, "ege-phys-2026": phys_gen.EGE}


def _generated_map():
    out = {exam: set(keys) for exam, keys in u2_onsite.SHORT.items()}
    for exam_id, key in onsite_extra.FUNCS:
        out.setdefault(exam_id, set()).add(key)
    return out


GENERATED = _generated_map()
TITLES = {"oge-inf-2026": {n: t[0] for n, t in OGE_NUMBERS.items()}, **{e: b.TITLES for e, b in BANKS.items()}}
TABS = [("today", "Сегодня"), ("subjects", "Предметы"), ("progress", "Прогресс"), ("me", "Я")]


def _kind(exam):
    return "grade" if exam["scale"]["kind"] == "grade" else "test"


def _goal_range(exam):
    return (3, 5) if _kind(exam) == "grade" else (0, 100)


def _themed(exam):
    """Группы экзамена — темы, которые показывают рядом с номером (переводные: «№1 · Проценты» в теме
    «Текстовые задачи и проценты»). У ОГЭ и ЕГЭ группы — разделы самооценки и страницы предмета, номеру хватает
    своего заголовка: план, тренажёр и пробник ОГЭ показываются как раньше."""
    return bool(exam.get("themes"))


def _thresholds(exam):
    """Пороги отметок одной строкой: «3» — от 5, «4» — от 10, «5» — от 13 баллов (только шкала отметок)."""
    sc = exam["scale"]
    if sc["kind"] != "grade" or not sc["from"]:
        return ""
    top = int(list(sc["from"].values())[-1])
    return "%s %s" % (", ".join("«%s» — от %s" % (g, v) for g, v in sc["from"].items()),
                      u2_side.plural(top, "балл", "балла", "баллов"))


def _card(enr, states, today):
    """Всё, что вкладкам нужно знать об одном экзамене ученика."""
    exam = em.load(enr["exam_id"])
    fc = kn.forecast(exam, states, today)
    key = _kind(exam)
    lo, hi = _goal_range(exam)
    gap = (enr["goal"] - fc[key]) / (hi - lo) if enr["goal"] is not None else 0
    days = (date.fromisoformat(enr["exam_date"]) - today).days if enr["exam_date"] else None
    groups = []
    for g in exam.get("groups") or [{"name": p["name"], "tasks": [t["n"] for t in p["tasks"]]} for p in exam["parts"]]:
        ps = [kn.decay(states.get(n), today)["p"] for n in g["tasks"]]
        groups.append({"name": g["name"], "p": sum(ps) / len(ps), "tasks": g["tasks"]})
    return {"id": exam["id"], "title": f'{exam["exam"]} · {exam["subject"]}', "exam": exam, "kind": key,
            "goal": enr["goal"], "exam_date": enr["exam_date"], "days": days, "fc": fc, "gap": gap, "groups": groups,
            "attempts": sum(s["n"] for s in states.values()), "states": states, "mock": bool(GENERATED.get(exam["id"])),
            "themed": _themed(exam), "scale_official": bool(exam.get("verified", {}).get("scale", True)),
            "thresholds": "" if exam.get("verified", {}).get("scale", True) else _thresholds(exam)}


def _cards(conn, sid, today):
    return [_card(e, kn.load_states(conn, sid, e["exam_id"]), today) for e in kn.exams_of(conn, sid)]


def _due(exam, states, today, minutes):
    """Повторения: освоенные номера (p ≥ REVIEW_MIN_P), к которым давно не возвращались, — самые давние первыми.
    Занимают не больше половины времени, иначе на новое не остаётся."""
    old = sorted(((date.fromisoformat(s["last"]), k) for k, s in states.items()
                  if isinstance(k, int) and not s.get("self_source") and s.get("last") and s["p"] >= REVIEW_MIN_P
                  and (today - date.fromisoformat(s["last"])).days >= REVIEW_AFTER_DAYS))
    by_n = {t["n"]: t for t in em.tasks(exam)}
    out, left = [], minutes // 2
    for _, k in old:
        m = kn.task_minutes(by_n[k])
        if m <= left:
            out.append(k)
            left -= m
    return out


def _split(cards, total):
    """Минуты по экзаменам: пропорционально разрыву с целью, но каждому, где цель не достигнута, — хотя бы 5 минут,
    иначе экзамен с маленьким разрывом выпадает из плана совсем."""
    out = kn.split_minutes({c["id"]: c["gap"] for c in cards}, total)
    for c in cards:
        if c["gap"] > 0 and not out.get(c["id"]):
            richest = max(out, key=out.get)
            if out[richest] > 5:
                out[richest] -= 5
                out[c["id"]] = 5
    return out


def _minutes(conn, sid):
    row = conn.execute("SELECT daily_minutes FROM u2_prefs WHERE student_id = ?", (sid,)).fetchone()
    return row[0] if row else DAILY_MINUTES


def _page(request, conn, user, tab, name, **ctx):
    """Страница ученика с темой оформления: <html> получает data-bg с сервера, без вспышки при загрузке."""
    sid = ctx.get("sid") or subject_id(conn, user)
    return render(request, name, conn, user, tab=tab, tabs=TABS, **u2_theme.context(conn, sid), **ctx)


@router.get("")
def u2_home():
    return back("/u2/today")


def _school_mod(st):
    if not st:
        return None
    if students.is_primary_grade(st.get("grade")):
        return primary
    if students.is_junior_path(st):
        return junior
    return None


def _school_student(conn, user):
    sid = need_sid(conn, user)
    st = students.get_student(conn, sid)
    mod = _school_mod(st)
    if not st or not mod:
        return None
    return sid, st, mod


def _linked(st, mod):
    """Школьный план связан с переводным в 9 класс (app/perevod.py) — только у восьмиклассника на младшем пути."""
    return mod is junior and perevod.linked(st)


def _day_extra(conn, sid, st, mod):
    """Взято слотов «Ещё» за день. У начальной школы базовых слотов зависит от класса (4 класс — четыре,
    с литературным чтением), поэтому передаём класс; у младшего пути — как раньше."""
    return mod.day_extra(conn, sid, grade=st["grade"]) if mod is primary else mod.day_extra(conn, sid)


_NUM_WORDS = ("ноль", "одно", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять", "десять")


def _tasks_phrase(n):
    """Число заданий словами, как пишут в начале предложения: «Три задания» (3 класс), «Четыре задания»
    (4 класс), «Пять заданий»; больше десяти — цифрой."""
    n = max(0, int(n))
    many = 11 <= n % 100 <= 14 or n % 10 == 0 or n % 10 >= 5
    noun = "заданий" if many else ("задание" if n % 10 == 1 else "задания")
    return ("%s %s" % (_NUM_WORDS[n] if n < len(_NUM_WORDS) else n, noun)).capitalize()


def _cross_site_bounce(request: Request, url: str) -> HTMLResponse | None:
    """Чужой сайт не должен записать план дня: meta refresh вернёт запрос уже с нашего сайта."""
    if request.headers.get("sec-fetch-site") != "cross-site":
        return None
    return HTMLResponse(
        f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url={url}">'
        f'<title>umedu</title><p><a href="{url}">Открыть план на сегодня</a></p>',
        headers={"Cache-Control": "no-store"},
    )


def _gap_boost(exam, items, budget, status):
    """План от пробелов: номера, где входная проверка дала «нужно разобраться», идут первыми. Чтобы уложиться в
    минуты, с конца убираются обычные номера (повторения не трогаем); номер «знаю» из плана не исключаем."""
    gaps = {_cast_key(k) for k, v in status.items() if v == "gap"} & set(u2_onsite.onsite(exam["id"]))
    if not gaps:
        return items
    by_n = {it["n"]: it for it in items}
    review = [it for it in items if it["why"] == "повторение"]
    left = budget - sum(it["minutes"] for it in review)
    priority = []
    for task in em.tasks(exam):
        n = task["n"]
        if n not in gaps:
            continue
        item = by_n.get(n)
        if item and item["why"] == "повторение":
            continue
        if not item:
            item = {"n": n, "minutes": kn.task_minutes(task), "times": 1, "gain": 0.0}
        per = item["minutes"] // item["times"]
        times = min(item["times"], left // per)
        if times > 0:
            priority.append(dict(item, minutes=per * times, times=times, why="пробел"))
            left -= per * times
    out = [dict(it, why="пробел") for it in review if it["n"] in gaps] + priority
    out.extend(it for it in review if it["n"] not in gaps)
    for it in items:
        if it["n"] not in gaps and it["why"] != "повторение" and it["minutes"] <= left:
            out.append(it)
            left -= it["minutes"]
    return out


@router.get("/today", response_class=HTMLResponse)
def u2_today(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    bounced = _cross_site_bounce(request, "/u2/today")
    if bounced is not None:
        return bounced
    found = _school_student(conn, user)
    if found:
        sid, st, mod = found
        extra = _day_extra(conn, sid, st, mod)
        with conn:
            day = mod.today_plan(conn, sid, st["grade"], extra=extra)
        mins_line = ""
        if mod is junior:
            mins_line = "На сегодня около %s. Хочешь больше — жми «Ещё»." % junior.ru_minutes(day["minutes_total"])
        elif mod is primary:
            # число заданий словами и по классу: 3 класс — три, 4 класс — четыре (с литературным чтением)
            mins_line = "%s на сегодня. Хочешь больше — жми Ещё." % _tasks_phrase(day["goal"])
        school = primary.school_view(conn, sid, st["grade"]) if mod is primary else None
        return _page(request, conn, user, "today", "u2/jr_today.html",
                     plan=day["items"], day=day, grade=st["grade"], can_more=True,
                     mins_line=mins_line, goal_phrase=_tasks_phrase(day["goal"]), school=school,
                     # 1.6.36: задания по темам от учителя и родителя (app/school_assign.py); невыполненных нет — None
                     assignments=school_assign.student_open(conn, st, config.today()),
                     side=u2_side.today_side(conn, sid, st, mod, day),
                     gamif=u2_gamification.summary(conn, sid, config.today()),
                     perevod=perevod.overview(conn, sid, config.today()) if _linked(st, mod) else None,
                     weekly=(weekly_check.overview(conn, sid, st, config.today()) if weekly_check.eligible(st) else None),
                     challenge=(challenge.overview(conn, sid, st, config.today()) if challenge.eligible(st) else None))
    sid, today = need_sid(conn, user), config.today()
    cards = _cards(conn, sid, today)
    if not cards:
        return back("/u2/start")
    u2_badges.sync(conn, sid, today)
    minutes = _split(cards, _minutes(conn, sid))
    plans = []
    for c in cards:
        budget = min(minutes.get(c["id"]) or 0, SUBJECT_DAY_MINUTES)
        if budget:
            due = _due(c["exam"], c["states"], today, budget)
            planned = _gap_boost(c["exam"], _plan(c["exam"], c["states"], budget, today, due), budget,
                                 learn_aid.status_map(conn, sid, c["id"]))
            items = theory.fit_plan(c["id"], planned, budget, theory.seen_keys(conn, sid, c["id"]))
            for it in items:
                info = _task_info(c["exam"], it["n"])
                it["title"], it["theme"] = info["title"], info["theme"]
            plans.append({"card": c, "minutes": sum(i["minutes"] for i in items), "steps": items})
    teacher_tasks = teacher_lesson.open_for_student(conn, sid, today)
    for t in teacher_tasks:
        t["title"] = _task_info(em.load(t["exam_id"]), t["task_key"])["title"]
    return _page(request, conn, user, "today", "u2/today.html", cards=cards, plans=plans,
                 total=sum(p["minutes"] for p in plans), act=kn.activity(conn, sid, today), intro=_intro(cards, plans),
                 lab_offer=_lab_offer(conn, sid, cards, today), teacher_tasks=teacher_tasks,
                 gamif=u2_gamification.summary(conn, sid, today))


@router.post("/today/more")
def u2_today_more(conn=Depends(get_db), user=Depends(auth.check_csrf)):
    """Кнопка «Ещё»: ещё одно задание сверх лимита дня (у младших — 15 минут на предмет)."""
    only_student(user)
    found = _school_student(conn, user)
    if not found:
        raise HTTPException(404)
    sid, st, mod = found
    with conn:
        mod.today_plan(conn, sid, st["grade"], extra=_day_extra(conn, sid, st, mod) + 1)
    return back("/u2/today")


@router.post("/today/focus")
def u2_today_focus(subject: str = Form(""), topic: str = Form(""), practice: str = Form(""),
                   conn=Depends(get_db), user=Depends(auth.check_csrf)):
    """Что сейчас проходим в школе: ученик выбирает тему своей программы (3 и 4 классы)."""
    only_student(user)
    found = _school_student(conn, user)
    if not found or found[2] is not primary:
        raise HTTPException(404)
    sid, st, _mod = found
    with conn:
        if not primary.set_focus(conn, sid, st["grade"], subject, topic):
            raise HTTPException(400, "Такой темы нет")
    if practice == "1":
        return back("/u2/p/%s/practice" % subject)
    return back("/u2/today")


@router.get("/assign/{aid}")
def u2_assignment_open(aid: int, request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    """«Решать» у задания по теме (1.6.36): открывает нерешённое задание этой темы. Задание должно быть
    этого ученика и не снятым, иначе 404 — чужие задания по id не открываются."""
    found = _school_student(conn, user)
    if not found:
        raise HTTPException(404)
    sid, st, _mod = found
    assignment = school_assign.get_for_student(conn, sid, aid)
    if not assignment:
        raise HTTPException(404)
    task = school_assign.next_task_for_assignment(conn, st, assignment)
    if not task:
        raise HTTPException(404)
    return back("/u2/p/%s/%s" % (task["subject"], task["id"]))


def _intro(cards, plans):
    """Первые шаги: экзамен выбран → самооценка по разделам → первое задание. Отметки — по данным, без флагов;
    когда сделано всё, карточки нет."""
    if any(c["attempts"] for c in cards):
        return None
    first = cards[0]
    step = next((s for p in plans for s in p["steps"]), None)
    return [{"done": True, "text": "Выбрать экзамен и цель", "href": "/u2/me"},
            {"done": bool(first["states"]), "text": "Оценить себя по разделам — 1 минута, прогноз станет точнее",
             "href": f"/u2/diag/{first['id']}"},
            {"done": False, "text": "Решить первое задание из плана" + (f": №{step['n']}" if step else ""),
             "href": f"/u2/train/{plans[0]['card']['id']}/{step['n']}" if step else f"/u2/subject/{first['id']}"}]


@router.get("/subjects", response_class=HTMLResponse)
def u2_subjects(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    found = _school_student(conn, user)
    if found:
        sid, st, mod = found
        return _page(request, conn, user, "subjects", "u2/jr_subjects.html",
                     items=mod.summary(conn, sid, st["grade"])["subjects"], grade=st["grade"],
                     perevod=perevod.overview(conn, sid, config.today()) if _linked(st, mod) else None)
    sid = need_sid(conn, user)
    cards = _cards(conn, sid, config.today())
    solved = {}
    for exam_id, key in conn.execute(
            "SELECT DISTINCT exam_id, task_key FROM skill_attempt WHERE student_id = ? AND score >= 1", (sid,)):
        solved.setdefault(exam_id, set()).add(key)
    for card in cards:
        numbers = {str(t["n"]) for t in em.tasks(card["exam"])}
        card.update(done=len(numbers & solved.get(card["id"], set())), total=len(numbers))
    return _page(request, conn, user, "subjects", "u2/subjects.html", cards=cards)


@router.get("/subject/{exam_id}", response_class=HTMLResponse)
def u2_subject(exam_id: str, request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    sid, today = need_sid(conn, user), config.today()
    enr = next((e for e in kn.exams_of(conn, sid) if e["exam_id"] == exam_id), None)
    if not enr:
        raise HTTPException(404)
    c = _card(enr, kn.load_states(conn, sid, exam_id), today)
    with_theory, seen = theory.keys_for(exam_id), theory.seen_keys(conn, sid, exam_id)
    tasks = [{**t, "p": kn.decay(c["states"].get(t["n"]), today)["p"], "n_try": c["states"].get(t["n"], {}).get("n", 0),
              "mode": u2_onsite.mode_of(exam_id, t["n"]),
              "theory": ("seen" if str(t["n"]) in seen else "new") if t["n"] in with_theory else None}
             for t in em.tasks(c["exam"])]
    theory_count = {"all": len(with_theory), "seen": len({k for k in with_theory if str(k) in seen})}
    path = None
    scoring = u2_onsite.scoring_keys(exam_id)
    practice = [{"n": n, **_task_info(c["exam"], n)}
                for n in sorted(onsite_extra.practice_keys(exam_id), key=lambda x: str(x))]
    if not scoring:
        path = {"steps": [], "reached": False, "practice": practice}
    elif c["goal"] is not None and c["gap"] > 0:
        path = kn.path_to_goal(c["exam"], c["states"], c["goal"], today, only=scoring)
        for s in path["steps"]:
            s.update(_task_info(c["exam"], s["n"]))
        path["practice"] = practice
    return _page(request, conn, user, "subjects", "u2/subject.html", c=c, tasks=tasks, proj=_projection(conn, sid, c, today),
                 path=path, theory_count=theory_count)


PACE_DAYS = 14


def _projection(conn, sid, c, today):
    """Прогноз к дате экзамена: в нынешнем темпе (минуты за последние PACE_DAYS дней) и по выбранному плану."""
    if not c["exam_date"] or c["days"] is None or c["days"] <= 0:
        return None
    by_n = {t["n"]: t for t in em.tasks(c["exam"])}
    since = (today - timedelta(days=PACE_DAYS)).isoformat()
    done = conn.execute("SELECT task_key FROM skill_attempt WHERE student_id = ? AND exam_id = ? AND day > ?",
                        (sid, c["id"], since)).fetchall()
    pace = sum(kn.task_minutes(by_n[int(k)]) if k.isdigit() and int(k) in by_n else 3 for (k,) in done) / PACE_DAYS
    planned = _split(_cards(conn, sid, today), _minutes(conn, sid)).get(c["id"]) or 0
    until = date.fromisoformat(c["exam_date"])
    k = c["kind"]
    out = {"pace": round(pace), "planned": planned, "now": kn.project(c["exam"], c["states"], today, until, pace)[k],
           "plan": kn.project(c["exam"], c["states"], today, until, planned)[k]}
    return out


@router.get("/progress", response_class=HTMLResponse)
def u2_progress(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    found = _school_student(conn, user)
    if found:
        sid, st, mod = found
        days = u2_side.day_counts(conn, sid)
        return _page(request, conn, user, "progress", "u2/jr_progress.html",
                     overview=mod.summary(conn, sid, st["grade"]), grade=st["grade"],
                     notes=learn_aid.notes_recent(conn, sid, 5) if user["role"] == "student" else [],
                     hint_stats=learn_aid.hint_stats(conn, sid) if user["role"] == "student" else None,
                     side={"days": days, "max": max([d["n"] for d in days] or [1])})
    sid, today = need_sid(conn, user), config.today()
    cards = _cards(conn, sid, today)
    for c in cards:
        c["chart"] = _chart(kn.history(conn, sid, c["id"], today=today), c["exam"]["max_points"])
        c["mastery"] = _mastery(c["exam"], c["states"], kn.streaks(conn, sid, c["id"]), today)
    # боковая панель десктопа: серия дней и «как я думал» — только ученику о его собственных данных
    side = None
    if user["role"] == "student":
        act = kn.activity(conn, sid, today)
        act["word"] = u2_side.plural(act["streak"], "день", "дня", "дней")
        act["goal_word"] = u2_side.plural(act["goal"], "день", "дня", "дней")
        side = {"act": act, "hint_stats": learn_aid.hint_stats(conn, sid), "notes": learn_aid.notes_recent(conn, sid, 4)}
    return _page(request, conn, user, "progress", "u2/progress.html", cards=cards, side=side)


SAG_P = 0.5                   # ниже — номер «проседает», даже если последняя попытка верная


def _mastery(exam, states, streaks, today):
    """Номера по группам: освоено (MASTERED_STREAK верных подряд и не забыто), проседает (последняя попытка
    неверная, низкое p или освоенное забывается), в работе — остальные решённые хоть раз; не начатые — числом."""
    out = {"mastered": [], "sagging": [], "working": [], "untouched": 0}
    for key in em.points(exam):
        st, sk = states.get(key), streaks.get(key)
        if not st or not st["n"] or not sk:
            out["untouched"] += 1
            continue
        p = kn.decay(st, today)["p"]
        item = {**_task_info(exam, key), "p": p, "streak": sk["streak"]}
        if sk["streak"] >= kn.MASTERED_STREAK:
            if p >= REVIEW_MIN_P:
                out["mastered"].append(item)
                continue
            item["why"] = "давно не повторял"
        elif sk["last"] < 1:
            item["why"] = "последняя попытка неверная"
        elif p < SAG_P:
            item["why"] = "пока мало верных"
        else:
            out["working"].append(item)
            continue
        out["sagging"].append(item)
    out["sagging"].sort(key=lambda i: i["p"])
    return out


def _chart(rows, max_points, w=300, h=90):
    """Координаты для SVG: вилка первичного балла (многоугольник) и середина (линия) по дням. Нужно ≥ 2 дней."""
    if len(rows) < 2:
        return None
    d0 = date.fromisoformat(rows[0]["day"])
    span = max((date.fromisoformat(rows[-1]["day"]) - d0).days, 1)
    x = [round((date.fromisoformat(r["day"]) - d0).days / span * w, 1) for r in rows]
    y = lambda v: round(h - v / max_points * h, 1)  # noqa: E731
    top = " ".join(f"{a},{y(r['high'])}" for a, r in zip(x, rows))
    bottom = " ".join(f"{a},{y(r['low'])}" for a, r in reversed(list(zip(x, rows))))
    return {"w": w, "h": h, "band": f"{top} {bottom}", "line": " ".join(f"{a},{y(r['primary_mean'])}" for a, r in zip(x, rows)),
            "first": rows[0], "last": rows[-1], "days": span}


MISTAKES_SHOWN = 20


@router.get("/mistakes", response_class=HTMLResponse)
def u2_mistakes(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    """Последние ошибки в генерируемых номерах: условие пересобираем по сиду, рядом — свой ответ, верный и разбор.
    Номер, который уже решён верно позже ошибки, помечаем «исправлено»."""
    sid = need_sid(conn, user)
    exams = {e["exam_id"] for e in kn.exams_of(conn, sid)}
    rows = conn.execute("SELECT id, exam_id, task_key, seed, given, day FROM skill_attempt WHERE student_id = ? "
                        "AND score < 1 AND seed IS NOT NULL ORDER BY id DESC LIMIT ?", (sid, MISTAKES_SHOWN * 2)).fetchall()
    items = []
    for r in rows:
        key = int(r["task_key"]) if r["task_key"].isdigit() else r["task_key"]
        if r["exam_id"] not in exams or key not in GENERATED.get(r["exam_id"], ()):
            continue
        exam = em.load(r["exam_id"])
        v = _variant(r["exam_id"], key, r["seed"])
        fixed = conn.execute("SELECT 1 FROM skill_attempt WHERE student_id = ? AND exam_id = ? AND task_key = ? AND id > ? "
                             "AND score >= 1", (sid, r["exam_id"], r["task_key"], r["id"])).fetchone()
        items.append({"exam_id": r["exam_id"], "exam": f'{exam["exam"]} · {exam["subject"]}', "t": _task_info(exam, key),
                      "variant": oge_gen.public(v), "text": oge_drill.rich(v["text"]), "given": r["given"],
                      "answer": v["answer"], "explain": v["explain"], "day": r["day"], "fixed": bool(fixed)})
        if len(items) == MISTAKES_SHOWN:
            break
    return _page(request, conn, user, "progress", "u2/mistakes.html", items=items)


@router.get("/how", response_class=HTMLResponse)
def u2_how(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    """«Как считается прогноз» простыми словами. Числа берём из knowledge, чтобы текст не разошёлся с расчётом."""
    pct = lambda x: round(x * 100)  # noqa: E731
    k = {"prior": pct(kn.PRIOR), "first": pct(kn.ALPHA_FIRST), "min": pct(kn.ALPHA_MIN), "half": kn.HALF_LIFE_DAYS,
         "review": REVIEW_AFTER_DAYS, "learn": pct(kn.LEARN_RATE), "reps": kn.MAX_REPS, "streak": kn.MASTERED_STREAK}
    example, st = [], None
    for i, score in enumerate((1, 1, 0, 1), 1):
        st = kn.update(st, score)
        example.append({"label": "%d-я попытка: %s" % (i, "верно" if score else "ошибка"), "p": pct(st["p"])})
    return _page(request, conn, user, None, "u2/how.html", k=k, example=example)


def _how_line(st):
    """Блок «Как заниматься» говорит то, что есть в плане дня: предметы класса берём из самого плана."""
    grade = (st or {}).get("grade")
    if students.is_primary_grade(grade):
        return ("Каждый день — по одному заданию на предмет: %s. Если хочется ещё — кнопка «Ещё» в плане дня."
                % primary.subjects_line(grade))
    titles = [s["title"].lower() for s in junior.subjects_for(grade)]
    if not titles:
        return ""
    line = titles[0].capitalize() if len(titles) < 2 else ", ".join(titles[:-1]) + " и " + titles[-1]
    line = line[:1].upper() + line[1:]
    line = ("Каждый день — по одному заданию на предмет: %s. На предмет уходит 5–15 минут: если тема новая, "
            "перед заданием появится «Разобраться». Если хочется ещё — кнопка «Ещё» в плане дня." % line)
    if perevod.linked(st):
        line += " Раз в неделю на «Сегодня» — мини-пробник переводного в 9 класс: 15 минут, по нему считается прогноз."
    return line


@router.get("/me", response_class=HTMLResponse)
def u2_me(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    sid, today = need_sid(conn, user), config.today()
    st = students.get_student(conn, sid)
    grades = students.signup_grades()
    locked = user["role"] == "student" and _grade_locked(conn, user)
    # восьмиклассник сам выбирает путь: и на младшем, и на экзаменационном варианте показываем карточку в u2/me.html
    show_path = bool(user["role"] == "student" and st and st.get("grade") == 8)
    g8_path = "school" if st and students.is_junior_path(st) else "exams"
    # карточка «Код восстановления»: у ученика своя, преподаватель смотрит страницу ученика — ей не место
    rc = recovery.context(conn, request, recovery.USER, user["id"], "/u2/me", user["csrf"]) if user["role"] == "student" else {}
    if st and students.is_school_path(st) and not show_path:
        locked = True if students.is_primary_grade(st.get("grade")) else (user["role"] == "student" and locked)
        return _page(request, conn, user, "me", "u2/jr_me.html", grades=grades, grade=st["grade"],
                     grade_locked=locked, how_line=_how_line(st), badges=u2_badges.school_badges(conn, sid),
                     gamif=u2_gamification.summary(conn, sid, today), prizes=u2_prizes.list_for_student(conn, sid), **rc)
    if user["role"] == "student":
        u2_badges.sync(conn, sid, today)
    cards = [] if show_path and g8_path == "school" else _cards(conn, sid, today)
    return _page(request, conn, user, "me", "u2/me.html", cards=cards,
                 minutes=_minutes(conn, sid), choices=MINUTE_CHOICES, grades=grades,
                 gallery_on=account.granted(st) if st else False,
                 badges=u2_badges.school_badges(conn, sid) if g8_path == "school" else u2_badges.list_for(conn, sid),
                 grade_locked=locked, g8_path=g8_path, show_path=show_path, how_line=_how_line(st),
                 gamif=u2_gamification.summary(conn, sid, today), prizes=u2_prizes.list_for_student(conn, sid), **rc)


@router.post("/me/prizes/{prize_id}/claim")
def u2_claim_prize(prize_id: int, conn=Depends(get_db), user=Depends(auth.check_csrf)):
    sid = only_student(user)
    with conn:
        prize, _ = u2_prizes.claim_prize(conn, sid, prize_id)
    if prize:
        u2_prizes.notify_parent_claimed(conn, prize)
    return back("/u2/me#prizes")


def _grade_locked(conn, user):
    """Ребёнка, которого завёл родитель, и ученика 3–4 класса класс меняет только родитель."""
    st = students.get_student(conn, user["id"])
    if not st:
        return False
    linked = conn.execute("SELECT 1 FROM parent_children WHERE student_id = ?", (user["id"],)).fetchone()
    return bool(st["minor"] or linked or students.is_primary_grade(st.get("grade")))


@router.post("/me/grade")
def u2_me_grade(grade: int = Form(...), conn=Depends(get_db), user=Depends(auth.check_csrf)):
    only_student(user)
    if _grade_locked(conn, user):
        raise HTTPException(403, "Класс меняет родитель.")
    with conn:
        if not students.set_grade(conn, user["id"], grade):
            raise HTTPException(400, "Выбери класс")
    return back("/u2/today")


@router.post("/me/path")
def u2_me_path(path: str = Form(...), conn=Depends(get_db), user=Depends(auth.check_csrf)):
    only_student(user)
    st = students.get_student(conn, user["id"])
    if not st or st.get("grade") != 8:
        raise HTTPException(404)
    if path == "school":
        with conn:
            students.switch_to_junior(conn, user["id"], 8)
        return back("/u2/today")
    if path == "exams":
        with conn:
            if st.get("subjects") == "junior":
                students.switch_to_exams(conn, user["id"])
        return back("/u2/start")
    raise HTTPException(400, "Выбери путь")


@router.post("/me/minutes")
def u2_me_minutes(minutes: int = Form(...), conn=Depends(get_db), user=Depends(auth.check_csrf)):
    only_student(user)
    if minutes not in MINUTE_CHOICES:
        raise HTTPException(400, "Выбери время из списка")
    with conn:
        conn.execute("INSERT INTO u2_prefs (student_id, daily_minutes) VALUES (?, ?) "
                     "ON CONFLICT(student_id) DO UPDATE SET daily_minutes = excluded.daily_minutes", (user["id"], minutes))
    return back("/u2/me")


def _local_next(raw):
    """Адрес возврата из формы — только свой: путь начинается с «/», но не с «//чужой-сайт» (и без «\», который
    браузер читает как «/»). Иначе пусто — возвращаемся на страницу «Я»."""
    raw = str(raw or "").strip()
    if not raw.startswith("/") or raw.startswith("//") or "\\" in raw or any(ord(ch) < 33 for ch in raw):
        return ""
    return raw


def _wants_json(request):
    """Тему выбрали из скрипта (u2.js): ответ — JSON, страница не перезагружается."""
    return ("application/json" in request.headers.get("accept", "")
            or request.headers.get("x-requested-with", "").lower() == "fetch")


@router.post("/me/theme")
async def u2_me_theme(request: Request, conn=Depends(get_db), user=Depends(auth.check_csrf)):
    """Тема оформления (app/u2_theme.py): плитки на «Я» и меню в шапке. Плитка без JavaScript — обычная отправка
    формы: сохранили и вернулись на ту же страницу (next — только свой адрес). Из скрипта — fetch с Accept:
    application/json: тема уже применена в браузере, сервер только отвечает JSON. Тема — из формы или из JSON-тела."""
    sid = only_student(user)
    if "application/json" in request.headers.get("content-type", ""):
        try:
            data = await request.json()
        except ValueError:
            data = None
        form = data if isinstance(data, dict) else {}
    else:
        form = await request.form()
    theme = str(form.get("theme") or "").strip()
    if theme not in u2_theme.IDS:
        raise HTTPException(400, "Такой темы нет")
    u2_theme.set_bg_theme(conn, sid, theme)
    if _wants_json(request):
        return {"ok": True, "theme": theme}
    return back(_local_next(form.get("next")) or "/u2/me")


# Выбор экзамена и стартовая самооценка
# даты экзаменов ближайшего года (app/content/schedule-*.json); ключ — id экзамена без года модели: «oge-inf»
SCHEDULE = json.loads((Path(__file__).parent / "content" / "schedule-2027.json").read_text(encoding="utf-8"))
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября",
          "декабря")


def _dates(exam_id):
    return SCHEDULE["dates"].get(exam_id.rsplit("-", 1)[0], [])


def _ru_day(d):
    d = date.fromisoformat(d)
    return f"{d.day} {MONTHS[d.month - 1]}"


def _catalog():
    out = []
    for exam_id in em.all_ids():
        ex = em.load(exam_id)
        out.append({"id": exam_id, "exam": ex["exam"], "subject": ex["subject"], "title": f'{ex["exam"]} · {ex["subject"]}',
                    "kind": _kind(ex), "range": _goal_range(ex),
                    "min": ex["scale"].get("min_university"), "dates": _dates(exam_id),
                    "days": ", ".join(_ru_day(d) for d in _dates(exam_id)),
                    "ready": bool(u2_onsite.scoring_keys(exam_id)),
                    "note": SCHEDULE.get("notes", {}).get(exam_id.rsplit("-", 1)[0])})
    return sorted(out, key=lambda e: (e["exam"] != "ОГЭ", e["subject"]))


@router.get("/start", response_class=HTMLResponse)
def u2_start(request: Request, step: str = "", conn=Depends(get_db), user=Depends(auth.current_user)):
    sid = need_sid(conn, user)
    mine = {e["exam_id"]: e for e in kn.exams_of(conn, sid)}
    st = students.get_student(conn, sid)
    if step not in ("", "ОГЭ", "ЕГЭ", "Переводной"):
        step = ""
    # «Переводной» — префикс: экзамены называются «Переводной в 8 класс», «Переводной в 9 класс»
    catalog = [e for e in _catalog() if not step or e["exam"] == step or e["exam"].startswith(step + " ")]
    can_junior = bool(user and user["role"] == "student" and st and not students.is_school_path(st))
    junior_grades = {g: students.signup_grades()[g] for g in students.JUNIOR_GRADE_NUMS
                     if g in students.signup_grades()}
    return _page(request, conn, user, "me", "u2/start.html", catalog=catalog, mine=mine, schedule=SCHEDULE,
                 grade=(st or {}).get("grade"), step=step, can_junior=can_junior, junior_grades=junior_grades)


@router.post("/start/junior")
def u2_start_junior(grade: int = Form(0), conn=Depends(get_db), user=Depends(auth.check_csrf)):
    """Явный переход на младший путь 5–8. Автоматически экзаменационных учеников не переводим."""
    only_student(user)
    sid = need_sid(conn, user)
    st = students.get_student(conn, sid)
    if not st or students.is_school_path(st):
        raise HTTPException(404)
    chosen = grade or st.get("grade")
    with conn:
        if not students.switch_to_junior(conn, sid, chosen):
            raise HTTPException(400, "Выбери класс с 5 по 8")
    return back("/u2/today")


@router.post("/start")
def u2_start_submit(exam_id: str = Form(...), goal: int = Form(...), exam_date: str = Form(""),
                    conn=Depends(get_db), user=Depends(auth.check_csrf)):
    only_student(user)
    if exam_id not in em.all_ids():
        raise HTTPException(400, "Такого экзамена нет")
    if not u2_onsite.scoring_keys(exam_id):
        raise HTTPException(400, "По этому экзамену заданий на сайте пока нет")
    lo, hi = _goal_range(em.load(exam_id))
    if not lo <= goal <= hi:
        raise HTTPException(400, f"Цель — от {lo} до {hi}")
    if exam_date:
        try:
            date.fromisoformat(exam_date)
        except ValueError:
            raise HTTPException(400, "Дата экзамена в формате ГГГГ-ММ-ДД")
    with conn:
        kn.enroll(conn, user["id"], exam_id, goal, exam_date or None)
    if kn.load_states(conn, user["id"], exam_id):
        return back("/u2/today")                       # экзамен уже был — только обновили цель
    return back(f"/u2/diag/{exam_id}")


# самооценка раздела → стартовая вероятность решить его номера
LEVELS = [("не умею", 0.1), ("иногда", 0.35), ("обычно", 0.6), ("почти всегда", 0.85)]


def _sections(exam):
    """Разделы для самооценки: группы экзамена (или части), плюс критерии работы в целом (ГК, устная часть)."""
    groups = exam.get("groups") or [{"name": p["name"], "tasks": [t["n"] for t in p["tasks"]]} for p in exam["parts"]]
    crit = [{"name": c["name"], "tasks": [c["id"]]} for c in exam.get("criteria", [])]
    return [{"name": g["name"], "tasks": g["tasks"], "label": _ranges(g["tasks"])} for g in groups] + crit


def _ranges(nums):
    """[1, 2, 3, 5, 7, 8, 9] → «1–3, 5, 7–9»."""
    out, nums = [], sorted(nums)
    start = prev = nums[0]
    for n in nums[1:] + [None]:
        if n is not None and n == prev + 1:
            prev = n
            continue
        out.append(str(start) if start == prev else f"{start}–{prev}" if prev > start + 1 else f"{start}, {prev}")
        start = prev = n
    return ", ".join(out)


@router.get("/diag/{exam_id}", response_class=HTMLResponse)
def u2_diag(exam_id: str, request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    sid = need_sid(conn, user)
    enr = _enrolled(conn, sid, exam_id)
    exam = em.load(exam_id)
    return _page(request, conn, user, "today", "u2/diag.html", c=_card(enr, {}, config.today()),
                 sections=_sections(exam), levels=LEVELS)


@router.post("/diag/{exam_id}")
async def u2_diag_submit(exam_id: str, request: Request, conn=Depends(get_db), user=Depends(auth.check_csrf)):
    only_student(user)
    _enrolled(conn, user["id"], exam_id)
    form = await request.form()
    today = config.today()
    with conn:
        for i, sec in enumerate(_sections(em.load(exam_id))):
            raw = str(form.get(f"s{i}", ""))
            if raw.isdigit() and int(raw) < len(LEVELS):
                for key in sec["tasks"]:
                    kn.seed(conn, user["id"], exam_id, key, LEVELS[int(raw)][1], today)
        kn.log_forecast(conn, user["id"], exam_id, today)
    return back("/u2/today")


# Тренажёр: номер → попытка → запись в модель знаний
def _enrolled(conn, sid, exam_id):
    enr = next((e for e in kn.exams_of(conn, sid) if e["exam_id"] == exam_id), None)
    if not enr:
        raise HTTPException(404)
    return enr


def _task_key(exam, raw):
    key = int(raw) if raw.isdigit() else raw
    if key not in em.points(exam):
        raise HTTPException(404)
    return key


def _task_info(exam, key):
    """Название, баллы и раздел номера (или критерия ГК/ФК).

    title — своё название номера (title в JSON экзамена или TITLES банка); где его нет — имя группы, дальше — части.
    theme — имя группы-темы: только у экзаменов с themes (переводные), у остальных None, чтобы ОГЭ и ЕГЭ
    показывались как раньше.
    """
    crit = {c["id"]: c for c in exam.get("criteria", [])}
    group = next((g["name"] for g in exam.get("groups", []) if key in g["tasks"]), None)
    if key in crit:
        return {"key": key, "label": key, "title": crit[key].get("name", "Критерий"), "points": crit[key]["points"],
                "group": group, "theme": None}
    task = next(t for t in em.tasks(exam) if t["n"] == key)
    part = next(p["name"] for p in exam["parts"] if task in p["tasks"])
    return {"key": key, "label": f"№{key}", "title": task.get("title") or TITLES.get(exam["id"], {}).get(key) or group or part,
            "points": task["points"], "group": group or part, "theme": group if _themed(exam) and group else None}


def _plan(exam, states, minutes, today, due=()):
    """План дня — номера, которые проверяются на сайте и входят в прогноз.

    Тренировка развёрнутого ответа в план не ставится: она не должна занимать место сильного номера.
    Номер с одним и тем же условием на всех сидах не повторяем дважды.
    """
    only = set(u2_onsite.onsite(exam["id"])) - onsite_extra.practice_keys(exam["id"])
    due = [n for n in due if n in only]
    items = kn.plan(exam, states, minutes, today, due=due, only=only)
    for it in items:
        if it.get("times", 1) > 1 and not onsite_extra.varies(exam["id"], it["n"]):
            it["minutes"] = max(1, it["minutes"] // it["times"])
            it["times"] = 1
    left = minutes - sum(it["minutes"] for it in items)
    have = {it["n"] for it in items}
    for n in sorted(onsite_extra.practice_keys(exam["id"]), key=lambda x: (str(type(x).__name__), str(x))):
        if left < 3 or n in have:
            continue
        items.append({"n": n, "minutes": 3, "gain": 0.0, "why": "тренировка", "times": 1})
        left -= 3
    return items


def _next_step(exam, states, today, after, minutes):
    """Следующий номер по плану на сегодня, кроме только что решённого."""
    for st in _plan(exam, states, minutes, today):
        if st["n"] != after:
            return st["n"]
    return None


def _train_ctx(conn, sid, enr, key, today):
    exam = em.load(enr["exam_id"])
    states = kn.load_states(conn, sid, exam["id"])
    st = kn.decay(states.get(key), today)
    mode = u2_onsite.mode_of(exam["id"], key)
    th = theory.get(exam["id"], key)
    return {"c": _card(enr, states, today), "t": _task_info(exam, key), "p": st["p"], "tries": st.get("n", 0),
            "generated": mode == "gen", "mode": mode,
            "practice": onsite_extra.is_practice(exam["id"], key),
            "theory": th and {"minutes": th["minutes"], "topic": th["topic"],
                              "url": f"/u2/learn/{exam['id']}/{key}", **theory.state(conn, sid, exam["id"], key)}}


@router.get("/train/{exam_id}/{raw}", response_class=HTMLResponse)
def u2_train(exam_id: str, raw: str, request: Request, seed: int = 0, conn=Depends(get_db),
             user=Depends(auth.current_user)):
    sid, today = need_sid(conn, user), config.today()
    enr = _enrolled(conn, sid, exam_id)
    key = _task_key(em.load(exam_id), raw)
    ctx = _train_ctx(conn, sid, enr, key, today)
    if ctx["mode"] not in ("self", "soon"):
        if not 0 < seed < 10 ** 7:
            return back(f"/u2/train/{exam_id}/{key}?seed={_fresh_seed(conn, sid, exam_id, key)}")
        ctx.update(_play_ctx(exam_id, key, seed))
    ctx.update(_oge_aid_ctx(conn, user, exam_id, key, ctx.get("seed"), ctx["t"]["title"]))
    retry = ctx["mode"] == "gen" and request.query_params.get("retry") == "1"
    return _page(request, conn, user, "today", "u2/train.html", res={"pending": True} if retry else None, **ctx)


def _oge_hint_texts(exam_id, key, seed, title):
    v = _variant(exam_id, key, seed)
    steps = v.get("steps") or [""]
    return learn_aid.oge_hint_texts(title, v["answer"], steps[0])


def _oge_aid_ctx(conn, user, exam_id, key, seed, title):
    """Подсказки и входная проверка на странице номера ОГЭ (только сгенерированные номера)."""
    out = {"hints": [], "hint_more": False, "hint_url": "", "entry": None}
    if user["role"] != "student" or key not in GENERATED.get(exam_id, ()):
        return out
    sid = user["id"]
    status = learn_aid.status_map(conn, sid, exam_id).get(str(key))
    out["entry"] = {"url": "/u2/check/%s/%s" % (exam_id, key), "status": status,
                    "title": learn_aid.STATUS_TITLE.get(status, "")}
    if seed and 0 < seed < 10 ** 7:
        texts = _oge_hint_texts(exam_id, key, seed, title)
        shown = learn_aid.hints_shown(conn, sid, exam_id, "%s:%s" % (key, seed), texts)
        out["hints"] = [{"level": h["level"], "text": oge_drill.rich(h["text"])} for h in shown]
        out["hint_more"] = len(shown) < learn_aid.HINT_LEVELS
        out["hint_url"] = "/u2/train/%s/%s/hint" % (exam_id, key)
    return out


@router.post("/train/{exam_id}/{raw}/hint")
def u2_train_hint(exam_id: str, raw: str, seed: int = Form(0), retry: int = Form(0), conn=Depends(get_db),
                  user=Depends(auth.check_csrf)):
    only_student(user)
    sid = user["id"]
    _enrolled(conn, sid, exam_id)
    key = _task_key(em.load(exam_id), raw)
    if key not in GENERATED.get(exam_id, ()) or not 0 < seed < 10 ** 7:
        raise HTTPException(400)
    with conn:
        learn_aid.hint_next(conn, sid, exam_id, "%s:%s" % (key, seed))
    suffix = "&retry=1" if retry == 1 else ""
    return back(f"/u2/train/{exam_id}/{key}?seed={seed}{suffix}#hints")


MAX_ATTEMPTS_PER_DAY = 1000  # живой ученик столько не решит; защита журнала попыток от накрутки скриптом


def _budget(conn, sid, today, n=1):
    done = conn.execute("SELECT COUNT(*) FROM skill_attempt WHERE student_id = ? AND day = ?",
                        (sid, today.isoformat())).fetchone()[0]
    if done + n > MAX_ATTEMPTS_PER_DAY:
        raise HTTPException(429, "На сегодня заданий достаточно — продолжим завтра.")


def _variant(exam_id, key, seed):
    if onsite_extra.has(exam_id, key):
        return onsite_extra.make(exam_id, key, seed)
    if exam_id == "oge-inf-2026" and key in oge_u2.GENERATORS:
        return oge_u2.make(key, seed)
    bank = BANKS.get(exam_id)
    return bank.make(key, seed) if bank else oge_gen.make(key, seed)


def _cast_key(raw):
    return int(raw) if str(raw).isdigit() else raw


def _variant_fp(exam_id, key, seed):
    """Отпечаток условия для сида: один вопрос с другой перестановкой ответов — тот же."""
    mode = u2_onsite.mode_of(exam_id, key)
    try:
        if mode == "gen":
            return pick.fingerprint(_variant(exam_id, key, seed))
        if mode == "ru":
            item = u2_onsite.ru_item(exam_id, key, seed)
            return pick.fingerprint({"id": item["id"]})
        if mode == "robot":
            task = robot_content.TASKS[seed % len(robot_content.TASKS)]
            return pick.fingerprint({"id": task["id"]})
        if mode == "code":
            return pick.fingerprint(oge16_gen.make(seed))
    except Exception:
        return ""
    return ""


def _recent_fps(conn, sid, limit=pick.WINDOW):
    rows = conn.execute(
        "SELECT exam_id, task_key, seed FROM skill_attempt "
        "WHERE student_id = ? AND seed IS NOT NULL ORDER BY id DESC LIMIT ?",
        (sid, limit * 4)).fetchall()
    out, seen = [], set()
    for r in rows:
        fp = _variant_fp(r["exam_id"], _cast_key(r["task_key"]), r["seed"])
        if not fp or fp in seen:
            continue
        seen.add(fp)
        out.append(fp)
        if len(out) >= limit:
            break
    return out


def _fresh_seed(conn=None, sid=None, exam_id=None, key=None):
    """Новый сид, который не повторяет недавние условия этого ученика."""
    if conn is None or sid is None or exam_id is None or key is None:
        return random.randrange(1, 10 ** 6)
    avoid = _recent_fps(conn, sid)
    return pick.choose_seed(lambda s: _variant_fp(exam_id, key, s), avoid)


def _play_ctx(exam_id, key, seed):
    """Условие номера, которое можно показать до ответа."""
    mode = u2_onsite.mode_of(exam_id, key)
    if mode == "gen":
        v = _variant(exam_id, key, seed)
        return {"seed": seed, "variant": oge_gen.public(v), "text": oge_drill.rich(v["text"])}
    if mode == "ru":
        item = u2_onsite.ru_item(exam_id, key, seed)
        return {"seed": seed, "ru": russian.public(item)}
    if mode == "robot":
        task = robot_content.TASKS[seed % len(robot_content.TASKS)]
        return {"seed": seed, "robot": robot_content.public(task), "fields": robot_content.fields_for(task, seed),
                "help": robot_content.COMMANDS_HELP, "starter": task["starter"]}
    v = oge16_gen.make(seed)
    return {"seed": seed, "code": {"text": v["text"], "examples": [t for t in v["tests"] if not t["hidden"]],
                                   "tests": v["tests"], "id": v["id"]}}


def _steps_view(v):
    return [oge_drill.rich(s) for s in v.get("steps") or []]


@router.post("/train/{exam_id}/{raw}", response_class=HTMLResponse)
def u2_train_submit(exam_id: str, raw: str, request: Request, seed: int = Form(0), answer: str = Form(""),
                    score: int = Form(-1), hint: int = Form(0), why: str = Form(""), conn=Depends(get_db),
                    user=Depends(auth.check_csrf)):
    only_student(user)
    sid, today = user["id"], config.today()
    enr = _enrolled(conn, sid, exam_id)
    exam = em.load(exam_id)
    key = _task_key(exam, raw)
    before = _card(enr, kn.load_states(conn, sid, exam_id), today)
    if u2_onsite.mode_of(exam_id, key) == "soon":
        raise HTTPException(404)
    if key in GENERATED.get(exam_id, ()):
        if not 0 < seed < 10 ** 7:
            raise HTTPException(400)
        v = _variant(exam_id, key, seed)
        ok = _check(exam_id, v, answer[:100])
        task_ref = "%s:%s" % (key, seed)
        ctx_title = _task_info(exam, key)["title"]
        prompt = v["text"].split("\n\n", 1)[0]
        if not ok and hint != 1:
            with conn:
                level = learn_aid.hint_used(conn, sid, exam_id, task_ref)
                saved = learn_aid.note_save(conn, sid, exam_id, task_ref, why, ok, level, topic=ctx_title, prompt=prompt)
            th_offer = theory.note_answer(conn, sid, exam_id, key, False)
            ctx = _train_ctx(conn, sid, enr, key, today)
            ctx.update(_play_ctx(exam_id, key, seed), given=answer[:100])
            ctx.update(_oge_aid_ctx(conn, user, exam_id, key, seed, ctx_title))
            return _page(request, conn, user, "today", "u2/train.html", theory_offer=th_offer,
                         res={"ok": False, "pending": True, "why_saved": saved}, **ctx)
        _budget(conn, sid, today)
        if exam_id not in BANKS and key in oge_gen.GENERATORS:
            oge_drill.answer(conn, sid, key, seed, answer[:100])   # трофеи старого тренажёра
        got, given = (1.0 if ok else 0.0), answer.strip()[:100]
        res = {"ok": ok, "answer": v["answer"], "explain": v["explain"], "steps": _steps_view(v), "xp": 0}
    else:
        _budget(conn, sid, today)
        mx = em.points(exam)[key]
        if not 0 <= score <= mx:
            raise HTTPException(400, f"Баллы — от 0 до {mx}")
        got = score / mx
        res = {"ok": score == mx, "score": score, "max": mx}
        seed, given = None, None
    with conn:
        level = 0
        if seed is not None:
            level = learn_aid.hint_close(conn, sid, exam_id, task_ref, ok)
            res["why_saved"] = learn_aid.note_save(conn, sid, exam_id, task_ref, why, ok, level,
                                                   topic=ctx_title, prompt=prompt)
        kn.record(conn, sid, exam_id, key, got, today, seed=seed, given=given,
                  update_state=not onsite_extra.is_practice(exam_id, key), hint_level=level)
        u2_gamification.record_exam_attempt(conn, sid, exam_id, key, got >= 1.0, today=today, seed=seed)
        kn.log_forecast(conn, sid, exam_id, today)
    th_offer = theory.note_answer(conn, sid, exam_id, key, res["ok"])
    ctx = _train_ctx(conn, sid, enr, key, today)
    if ctx["generated"]:
        ctx.update(_play_ctx(exam_id, key, seed), given=answer[:100])
    ctx.update(_oge_aid_ctx(conn, user, exam_id, key, None, ctx["t"]["title"]))
    after = ctx["c"]
    k = after["kind"]
    delta = {"from": before["fc"][k], "to": after["fc"][k], "primary": round(after["fc"]["primary"] - before["fc"]["primary"], 1)}
    nxt = _next_step(exam, after["states"], today, key, _minutes(conn, sid))
    u2_badges.sync(conn, sid, today)
    return _page(request, conn, user, "today", "u2/train.html", res=res, delta=delta, next_key=nxt,
                 theory_offer=th_offer, **ctx)


# Входная проверка номера ОГЭ
async def _entry_student(request: Request, conn=Depends(get_db)):
    try:
        user = auth.current_user(request, conn)
    except auth.LoginRequired:
        if family.load(request, conn):
            raise HTTPException(403, "Входную проверку проходит ученик")
        raise
    only_student(user)
    return await auth.check_csrf(request, user)


def _check_target(conn, user, exam_id, raw):
    sid = user["id"]
    _enrolled(conn, sid, exam_id)
    key = _task_key(em.load(exam_id), raw)
    if key not in GENERATED.get(exam_id, ()) or u2_onsite.mode_of(exam_id, key) != "gen":
        raise HTTPException(404)
    return sid, key


def _form_int(value):
    """Целое из поля формы или None."""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _entry_post_target(conn, form, sid, scope, topic):
    """№ попытки из формы входной проверки; None — форму не принимаем. check пустой или 0 — набор едет скрытым
    полем items, строку создаст entry_submit (запись только при отправке ответов). Непустой check — страница,
    открытая ещё до 1.6.8 (или подделка): открытые строки с 1.6.10 не досдаются — «хвосты» заходов закрыты
    статусом 'stale' (app.db._close_stale_entry), сданную второй раз не пишем, чужую не трогаем."""
    raw = str(form.get("check", "") or "").strip()
    return _form_int(form.get("attempt")) if raw in ("", "0") else None


def _pick_entry_seeds(conn, sid, exam_id, key, rng=None):
    """5 вариантов номера с разными условиями (по отпечатку), не повторяющие недавние."""
    rng = rng or random
    avoid, seeds, fps = set(_recent_fps(conn, sid)), [], set()
    for _ in range(300):
        seed = rng.randrange(1, 10 ** 6)
        fp = _variant_fp(exam_id, key, seed)
        if not fp or fp in fps or fp in avoid and len(seeds) < learn_aid.ENTRY_MIN - 1:
            continue
        fps.add(fp)
        seeds.append(seed)
        if len(seeds) == learn_aid.ENTRY_MIN:
            break
    if len(seeds) < learn_aid.ENTRY_MIN:
        raise HTTPException(404)
    return seeds


def _entry_form_seeds(exam_id, key, raw):
    """Сиды вариантов из скрытого поля формы: 5–7 разных, каждый собирается в вариант. Иначе — пусто."""
    try:
        seeds = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        seeds = None
    if not isinstance(seeds, list) or not all(type(s) is int for s in seeds):
        return []
    if not learn_aid.ENTRY_MIN <= len(seeds) <= learn_aid.ENTRY_MAX or len(set(seeds)) != len(seeds):
        return []
    return seeds if all(0 < s < 10 ** 6 and _variant_fp(exam_id, key, s) for s in seeds) else []


@router.get("/check/{exam_id}/{raw}", response_class=HTMLResponse)
def u2_check(exam_id: str, raw: str, request: Request, conn=Depends(get_db), user=Depends(_entry_student)):
    """GET ничего не пишет в entry_check: сиды детерминированы по (ученик, номер, № попытки) и едут
    в форме скрытым полем. Запись появляется только при отправке ответов. Открытые строки заходов
    до 1.6.8 с 1.6.10 не показываем и не досдаём: это закрытые «хвосты», а не начатая попытка."""
    sid, key = _check_target(conn, user, exam_id, raw)
    attempt = learn_aid.entry_count(conn, sid, exam_id, key)
    cid = 0
    seeds = _pick_entry_seeds(conn, sid, exam_id, key, rng=learn_aid.entry_rng(sid, exam_id, key, attempt))
    exam = em.load(exam_id)
    items = []
    for sd in seeds:
        v = _variant(exam_id, key, sd)
        items.append({"text": oge_drill.rich(v["text"]), "variant": oge_gen.public(v)})
    t = _task_info(exam, key)
    return _page(request, conn, user, "today", "u2/entry.html", topic="%s · %s" % (t["label"], t["title"]),
                 check_id=cid, entry_items=json.dumps(seeds), attempt=attempt, res=None,
                 action="/u2/check/%s/%s" % (exam_id, key),
                 back_url="/u2/train/%s/%s" % (exam_id, key), course={"title": _card(_enrolled(conn, sid, exam_id), {}, config.today())["title"]},
                 items=items, oge=True)


@router.post("/check/{exam_id}/{raw}", response_class=HTMLResponse)
async def u2_check_submit(exam_id: str, raw: str, request: Request, conn=Depends(get_db),
                          user=Depends(_entry_student)):
    sid, key = _check_target(conn, user, exam_id, raw)
    url = "/u2/check/%s/%s" % (exam_id, key)
    form = await request.form()
    attempt = _entry_post_target(conn, form, sid, exam_id, str(key))
    if attempt is None:
        return back(url)
    seeds = _entry_form_seeds(exam_id, key, form.get("items"))
    if not seeds:
        return back(url)
    given = [str(form.get("a%d" % i, ""))[:100] for i in range(len(seeds))]
    detail, oks = [], []
    for sd, g in zip(seeds, given):
        v = _variant(exam_id, key, sd)
        ok = bool(g.strip()) and _check(exam_id, v, g)
        oks.append(ok)
        detail.append({"prompt": oge_drill.rich(v["text"]), "variant": oge_gen.public(v),
                       "given": g, "ok": ok, "answer": v["answer"], "explain": v["explain"]})
    with conn:
        learn_aid.close_stale(conn, sid)          # лениво: строка, оставшаяся открытой после старта, — «хвост»
        out, cid = learn_aid.entry_submit(conn, sid, exam_id, key, seeds, oks, given, attempt)
    if not out:
        return back(url)
    exam = em.load(exam_id)
    t = _task_info(exam, key)
    return _page(request, conn, user, "today", "u2/entry.html", topic="%s · %s" % (t["label"], t["title"]),
                 check_id=cid, items=[], oge=True,
                 res={**out, "detail": detail, "theory_url": f"/u2/learn/{exam_id}/{key}" if theory.get(exam_id, key) else "",
                      "practice_url": "/u2/train/%s/%s" % (exam_id, key)},
                 action="", back_url="/u2/train/%s/%s" % (exam_id, key),
                 course={"title": _card(_enrolled(conn, sid, exam_id), {}, config.today())["title"]})


def _theory_link(exam_id, key, offer):
    return {"theory": f"/u2/learn/{exam_id}/{key}"} if offer else {}


@router.get("/learn/{exam_id}/{raw}", response_class=HTMLResponse)
def u2_learn(exam_id: str, raw: str, request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    """«Разобраться»: правило, разобранный пример, типичные ошибки и «Углубиться» перед номером.
    Ученику открытие засчитывается как пройденный шаг и обнуляет счётчик ошибок подряд."""
    sid, today = need_sid(conn, user), config.today()
    if str(exam_id).startswith("jr-"):
        found = _school_student(conn, user)
        if not found or found[2] not in (junior, primary):
            raise HTTPException(404)
        sid, st, mod = found
        # теория младшего пути — 5–8 классы; у начальной школы — 3 и 4 классы (primary.THEORY_GRADES)
        slugs = junior._SUBJECT_BY_SLUG if mod is junior else primary.THEORY_SUBJECT_BY_SLUG
        parts = str(exam_id).split("-")
        try:
            key = int(raw)
            grade = int(parts[2]) if len(parts) == 3 else 0
        except ValueError:
            raise HTTPException(404)
        if grade != st["grade"] or parts[1] not in slugs:
            raise HTTPException(404)
        item = theory.get(exam_id, key)
        if not item or not mod.theory_key_exists(exam_id, key):
            raise HTTPException(404)
        again = theory.state(conn, sid, exam_id, key)["streak"] >= theory.WRONG_IN_A_ROW
        if user["role"] == "student":
            theory.mark_seen(conn, sid, exam_id, key, today)
        subject = slugs[parts[1]]
        title = mod.SUBJECT_BY_ID[subject]["title"]
        nxt = mod.first_open_for_theory(conn, sid, st["grade"], subject, key)
        next_href = "/u2/p/%s/%s" % (subject, nxt["id"]) if nxt else "/u2/today"
        return _page(request, conn, user, "today", "u2/learn.html",
                     c={"id": exam_id, "title": title}, t={"key": key, "label": item["topic"]},
                     th=item, again=again, solvable=True, next_href=next_href)
    enr = _enrolled(conn, sid, exam_id)
    exam = em.load(exam_id)
    key = _task_key(exam, raw)
    item = theory.get(exam_id, key)
    if not item:
        raise HTTPException(404)
    again = theory.state(conn, sid, exam_id, key)["streak"] >= theory.WRONG_IN_A_ROW
    if user["role"] == "student":
        theory.mark_seen(conn, sid, exam_id, key, today)
    return _page(request, conn, user, "today", "u2/learn.html", c=_card(enr, kn.load_states(conn, sid, exam_id), today),
                 t=_task_info(exam, key), th=item, again=again,
                 solvable=u2_onsite.mode_of(exam_id, key) != "soon")


@router.post("/api/ru/{exam_id}/{raw}")
async def u2_ru_answer(exam_id: str, raw: str, request: Request, conn=Depends(get_db), user=Depends(auth.check_csrf)):
    """Ответ в тренажёре русского внутри /u2. Первая ошибка — подсказка и не пишется в журнал."""
    only_student(user)
    sid, today = user["id"], config.today()
    _enrolled(conn, sid, exam_id)
    exam = em.load(exam_id)
    key = _task_key(exam, raw)
    if u2_onsite.mode_of(exam_id, key) != "ru":
        raise HTTPException(404)
    data = await request.json()
    try:
        seed = int(data.get("seed", 0))
    except (TypeError, ValueError):
        raise HTTPException(400)
    if not 0 < seed < 10 ** 7:
        raise HTTPException(400)
    item = u2_onsite.ru_item(exam_id, key, seed)
    if str(data.get("id", "")) != item["id"]:
        raise HTTPException(400)
    ok, detail = u2_onsite.check_ru(item, data.get("answer"))
    title, rule = RU_RULES[item["rule"]]
    pending = not ok and int(data.get("hint") or 0) != 1
    th = _theory_link(exam_id, key, theory.note_answer(conn, sid, exam_id, key, ok))
    task_ref = f"{key}:{seed}"
    if pending:
        with conn:
            learn_aid.hint_next(conn, sid, exam_id, task_ref, levels=1)
        return {"ok": False, "pending": True, "hint": u2_onsite.rule_hint(item), "rule_title": title, **th}
    _budget(conn, sid, today)
    given = json.dumps(data.get("answer"), ensure_ascii=False)[:100]
    with conn:
        kn.record(conn, sid, exam_id, key, 1.0 if ok else 0.0, today, seed=seed, given=given)
        u2_gamification.record_exam_attempt(conn, sid, exam_id, key, ok, today=today, seed=seed)
        kn.log_forecast(conn, sid, exam_id, today)
    u2_badges.sync(conn, sid, today)
    return {"ok": ok, "pending": False, "rule_title": title, "rule_text": rule, **detail, **th}


@router.post("/api/play/{exam_id}/{raw}")
async def u2_play(exam_id: str, raw: str, request: Request, conn=Depends(get_db), user=Depends(auth.check_csrf)):
    """Робот и №16: проверка в браузере, как в старых тренажёрах. В журнал — со второй ошибки или с верного ответа."""
    only_student(user)
    sid, today = user["id"], config.today()
    _enrolled(conn, sid, exam_id)
    exam = em.load(exam_id)
    key = _task_key(exam, raw)
    mode = u2_onsite.mode_of(exam_id, key)
    if mode not in ("robot", "code"):
        raise HTTPException(404)
    data = await request.json()
    try:
        seed = int(data.get("seed", 0))
    except (TypeError, ValueError):
        raise HTTPException(400)
    if not 0 < seed < 10 ** 7:
        raise HTTPException(400)
    if mode == "robot":
        task = robot_content.TASKS[seed % len(robot_content.TASKS)]
        hint, steps = task["hint"], [task["hint"], "Проверь программу на короткой стене и на длинной.",
                                     "Крась клетку в том же цикле, где идёшь вдоль стены."]
        solution = {"py": task["solution"], "ku": task["kumir"]}
        code = str(data.get("code", ""))[:50_000]
    else:
        v = oge16_gen.make(seed)
        hint, steps, solution = v["steps"][0], v["steps"], {"py": v["solution"]}
        code = str(data.get("code", ""))[:100_000]
    passed = bool(data.get("passed")) and bool(code.strip())
    th = _theory_link(exam_id, key, theory.note_answer(conn, sid, exam_id, key, passed))
    task_ref = f"{key}:{seed}"
    if not passed and int(data.get("hint") or 0) != 1:
        with conn:
            learn_aid.hint_next(conn, sid, exam_id, task_ref, levels=1)
        return {"ok": False, "pending": True, "hint": hint, **th}
    _budget(conn, sid, today)
    with conn:
        kn.record(conn, sid, exam_id, key, 1.0 if passed else 0.0, today, seed=seed, given=str(data.get("code", ""))[:100])
        u2_gamification.record_exam_attempt(conn, sid, exam_id, key, passed, today=today, seed=seed)
        kn.log_forecast(conn, sid, exam_id, today)
    u2_badges.sync(conn, sid, today)
    return {"ok": passed, "pending": False, "steps": steps, "solution": solution, **th}


def _lab_offer(conn, sid, cards, today):
    """Если номер, к которому привязан опыт, проседает — одна карточка на «Сегодня». Не чаще раза в 3 дня."""
    sagging = {}
    for c in cards:
        mastery = _mastery(c["exam"], c["states"], kn.streaks(conn, sid, c["id"]), today)
        sagging[c["id"]] = [(it["key"], it["p"]) for it in mastery["sagging"] if isinstance(it["key"], int)]
    offered = {r["lab_id"]: date.fromisoformat(r["day"]) for r in conn.execute(
        "SELECT lab_id, day FROM lab_offer WHERE student_id = ?", (sid,))}
    pick = labs.pick_offer(sagging, offered, today)
    if not pick:
        return None
    with conn:
        conn.execute("INSERT INTO lab_offer (student_id, lab_id, day) VALUES (?, ?, ?) "
                     "ON CONFLICT(student_id, lab_id) DO UPDATE SET day = excluded.day",
                     (sid, pick["id"], today.isoformat()))
    exam = em.load(pick["exam_id"])
    pick["exam_title"] = "%s · %s" % (exam["exam"], exam["subject"])
    pick["task_title"] = _task_info(exam, pick["task"])["title"]
    return pick


def _lab_or_404(lab_id):
    try:
        return labs.get(lab_id)
    except KeyError:
        raise HTTPException(404)


def _primary_task(conn, user, subject_id, task_id):
    found = _school_student(conn, user)
    if not found:
        raise HTTPException(404)
    sid, st, mod = found
    task = mod.get_task(task_id)
    if not task or not _primary_subject_ok(mod, st, subject_id):
        raise HTTPException(404)
    if task["subject"] != subject_id or task["grade"] != st["grade"]:
        raise HTTPException(404)
    return sid, st, task, mod


def _primary_subject_ok(mod, st, subject_id):
    """Предмет есть у модуля и в этом классе: литературного чтения в 3 классе нет — 404, как и чужой предмет."""
    if subject_id not in mod.SUBJECT_BY_ID:
        return False
    if mod is primary:
        return primary.has_subject(st["grade"], subject_id)
    return any(s["id"] == subject_id for s in mod.subjects_for(st["grade"]))


@router.get("/p/{subject_id}", response_class=HTMLResponse)
def u2_primary_subject(subject_id: str, request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    found = _school_student(conn, user)
    if not found:
        raise HTTPException(404)
    sid, st, mod = found
    if not _primary_subject_ok(mod, st, subject_id):
        raise HTTPException(404)
    view = mod.subject_view(conn, sid, st["grade"], subject_id)
    entry_info = {}
    if user["role"] == "student":
        grade = st["grade"]
        scope = learn_aid.school_scope(grade, subject_id, mod is primary)
        status = learn_aid.status_map(conn, sid, scope)
        entry_info = {topic: {"n": n, "status": status.get(topic)}
                      for n, topic in enumerate(learn_aid.topics_of(mod, grade, subject_id), 1)
                      if learn_aid.entry_ready(mod, grade, subject_id, topic)}
    # восьмикласснику на младшем пути страница математики напоминает о переводном (связка, 1.6.11)
    return _page(request, conn, user, "subjects", "u2/jr_subject.html", view=view, grade=st["grade"],
                 entry_info=entry_info, side=u2_side.subject(view, entry_info),
                 perevod=(perevod.overview(conn, sid, config.today())
                          if subject_id == "math" and _linked(st, mod) else None))


@router.get("/p/{subject_id}/practice", response_class=HTMLResponse)
def u2_primary_practice(subject_id: str, request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    """«Тренировать эту тему»: взять задание выбранной темы и открыть его как обычное.
    Маршрут объявлен до /p/{subject_id}/{task_id}, иначе «practice» считается id задания."""
    found = _school_student(conn, user)
    if not found or found[2] is not primary:
        raise HTTPException(404)
    sid, st, mod = found
    if not _primary_subject_ok(mod, st, subject_id):
        raise HTTPException(404)
    with conn:
        task = mod.practice_task(conn, sid, st["grade"], subject_id)
    if not task:
        raise HTTPException(404)
    return back("/u2/p/%s/%s" % (subject_id, task["id"]))


def _jr_theory_url(mod, task):
    """Ссылка «Открыть теорию» по теме задания: младший путь 5–8 классов и 3–4 классы, если теория по теме есть."""
    if mod is primary:
        return primary.theory_url(task)
    if mod is not junior:
        return ""
    tkey = junior.theory_key_of(task)
    return "/u2/learn/%s/%s" % (junior.exam_id_of(task["grade"], task["subject"]), tkey) if tkey else ""


def _aid_scope(st, mod, task):
    return learn_aid.school_scope(st["grade"], task["subject"], mod is primary)


def _aid_ctx(conn, user, st, mod, task, closed=False):
    """Подсказки и поле «как думал» для школьного задания: взятые уровни и можно ли взять следующий."""
    if user["role"] != "student" or closed:
        return {"hints": [], "hint_more": False, "hint_url": ""}
    scope = _aid_scope(st, mod, task)
    texts = learn_aid.school_hint_texts(mod, task)
    shown = learn_aid.hints_shown(conn, user["id"], scope, task["id"], texts)
    return {"hints": shown, "hint_more": len(shown) < learn_aid.HINT_LEVELS,
            "hint_url": "/u2/p/%s/%s/hint" % (task["subject"], task["id"])}


@router.get("/p/{subject_id}/{task_id}", response_class=HTMLResponse)
def u2_primary_task(subject_id: str, task_id: str, request: Request, conn=Depends(get_db),
                    user=Depends(auth.current_user)):
    sid, st, task, mod = _primary_task(conn, user, subject_id, task_id)
    misses = mod.trailing_misses(conn, sid, task["id"]) if user["role"] == "student" else 0
    res = None
    if misses == 1:
        res = {"ok": False, "reveal": False, "retry": True, "answer": "",
               "explain": "", "given": "", "next_id": None, "offer": False, "theory_url": _jr_theory_url(mod, task)}
        if task.get("format") == "match":
            last = conn.execute("SELECT ok, given FROM primary_attempt WHERE student_id = ? AND task_id = ? "
                                "ORDER BY id DESC LIMIT 1", (sid, task_id)).fetchone()
            if last and not last["ok"] and last["given"]:
                res["pairs"] = school_formats.saved_pair_feedback(task, last["given"])
    return _page(request, conn, user, "today", "u2/jr_task.html", task={**mod.public(task), "hint": ""}, res=res,
                 quote=primary.split_quote(primary.shown_prompt(task)), course=mod.SUBJECT_BY_ID[subject_id],
                 grade=st["grade"], **_aid_ctx(conn, user, st, mod, task))


@router.post("/p/{subject_id}/{task_id}/hint")
def u2_primary_hint(subject_id: str, task_id: str, conn=Depends(get_db), user=Depends(auth.check_csrf)):
    """«Подсказка»: сервер сам выбирает уровень — сначала минимальный намёк, потом полную подсказку."""
    only_student(user)
    sid, st, task, mod = _primary_task(conn, user, subject_id, task_id)
    with conn:
        learn_aid.hint_next(conn, sid, _aid_scope(st, mod, task), task["id"])
    return back("/u2/p/%s/%s#hints" % (subject_id, task["id"]))


async def _school_form(request: Request):
    return await request.form()


@router.post("/p/{subject_id}/{task_id}", response_class=HTMLResponse)
def u2_primary_answer(subject_id: str, task_id: str, request: Request, why: str = Form(""),
                      form=Depends(_school_form), conn=Depends(get_db), user=Depends(auth.check_csrf)):
    only_student(user)
    sid, st, task, mod = _primary_task(conn, user, subject_id, task_id)
    answer, pairs = school_formats.form_response(task, form, "answer", mod.norm)
    with conn:
        why = learn_aid.clean_text(why)
        # 3 класс: уровень темы до ответа — строка об изменении уровня только если этот ответ его изменил
        was = primary.topic_level(conn, sid, st["grade"], task["subject"], task["topic"])
        result = mod.answer(conn, sid, task, answer, why=why)
        ok, nxt, note = result[:3]
        offer = result[3] if len(result) > 3 else False
        if mod is primary:
            # 3 и 4 классы: две ошибки подряд по теме с теорией — «Разобраться», как у 5–8 классов
            offer = primary.theory_offer(conn, sid, task, ok)
        reveal = ok or mod.trailing_misses(conn, sid, task["id"]) >= 2
        u2_gamification.record_school_attempt(conn, sid, task, ok, today=config.today())
        level = (primary.level_change(conn, sid, st["grade"], task["subject"], task["topic"], was)
                 if mod is primary else None)
    # первая ошибка — «Почти!»: ответ не раскрываем и расписание повторения не озвучиваем
    note = note if reveal else None
    theory_url = _jr_theory_url(mod, task)
    return _page(request, conn, user, "today", "u2/jr_task.html", task={**mod.public(task), "hint": ""},
                 quote=primary.split_quote(primary.shown_prompt(task)), course=mod.SUBJECT_BY_ID[subject_id],
                 grade=st["grade"],
                 res={"ok": ok, "reveal": reveal, "retry": not ok and not reveal,
                      "answer": task["accept"][0] if reveal else "",
                      "explain": task["explain"] if reveal else "",
                      "pairs": pairs if not ok else [], "note": note, "given": answer,
                      "next_id": nxt["id"] if nxt and reveal else None,
                      "offer": bool(offer), "theory_url": theory_url, "why_saved": bool(why),
                      "topic_level": level},
                 **_aid_ctx(conn, user, st, mod, task, closed=reveal))


# Входная проверка темы (школа: 3–8 классы)
def _entry_target(conn, user, subject_id, n):
    found = _school_student(conn, user)
    if not found:
        raise HTTPException(404)
    sid, st, mod = found
    if not _primary_subject_ok(mod, st, subject_id):
        raise HTTPException(404)
    topics = learn_aid.topics_of(mod, st["grade"], subject_id)
    if not n.isdigit() or not 1 <= int(n) <= len(topics):
        raise HTTPException(404)
    topic = topics[int(n) - 1]
    if not learn_aid.entry_ready(mod, st["grade"], subject_id, topic):
        raise HTTPException(404)
    return sid, st, mod, topic, learn_aid.school_scope(st["grade"], subject_id, mod is primary)


def _entry_form_tasks(mod, grade, subject_id, topic, raw):
    """Задания входной проверки из скрытого поля формы: 5–7 разных id этой темы, класса и предмета.
    Иначе пусто: форму подделали или она от другой страницы."""
    try:
        ids = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        ids = None
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        return []
    if not learn_aid.ENTRY_MIN <= len(ids) <= learn_aid.ENTRY_MAX or len(set(ids)) != len(ids):
        return []
    tasks = [mod.get_task(i) for i in ids]
    return tasks if all(tasks) and all(t["topic"] == topic and t["grade"] == grade and t["subject"] == subject_id
                                       for t in tasks) else []


def _entry_theory(mod, st, subject_id, topic):
    if mod is primary:
        return primary.topic_theory_url(st["grade"], subject_id, topic)
    if mod is not junior:
        return ""
    key = junior.topic_keys(st["grade"], subject_id).get(topic)
    return "/u2/learn/%s/%s" % (junior.exam_id_of(st["grade"], subject_id), key) if key else ""


@router.get("/entry/{subject_id}/{n}", response_class=HTMLResponse)
def u2_entry(subject_id: str, n: str, request: Request, conn=Depends(get_db), user=Depends(_entry_student)):
    """GET ничего не пишет в entry_check: набор детерминирован по (ученик, тема, № попытки) и едет
    в форме скрытым полем — строка появляется только при отправке ответов. Открытые строки заходов
    до 1.6.8 с 1.6.10 не показываем и не досдаём: это закрытые «хвосты», а не начатая попытка."""
    sid, st, mod, topic, scope = _entry_target(conn, user, subject_id, n)
    attempt = learn_aid.entry_count(conn, sid, scope, topic)
    cid = 0
    tasks = learn_aid.pick_entry_tasks(mod, st["grade"], subject_id, topic,
                                       rng=learn_aid.entry_rng(sid, scope, topic, attempt))
    return _page(request, conn, user, "subjects", "u2/entry.html", topic=topic, check_id=cid,
                 entry_items=json.dumps([t["id"] for t in tasks]), attempt=attempt, res=None,
                 action="/u2/entry/%s/%s" % (subject_id, n), back_url="/u2/p/%s" % subject_id,
                 course=mod.SUBJECT_BY_ID[subject_id], items=[mod.public(t) for t in tasks], oge=False)


@router.post("/entry/{subject_id}/{n}", response_class=HTMLResponse)
async def u2_entry_submit(subject_id: str, n: str, request: Request, conn=Depends(get_db),
                          user=Depends(_entry_student)):
    sid, st, mod, topic, scope = _entry_target(conn, user, subject_id, n)
    url = "/u2/entry/%s/%s" % (subject_id, n)
    form = await request.form()
    attempt = _entry_post_target(conn, form, sid, scope, topic)
    if attempt is None:
        return back(url)
    tasks = _entry_form_tasks(mod, st["grade"], subject_id, topic, form.get("items"))
    if not tasks:
        return back(url)
    responses = [school_formats.form_response(t, form, f"a{i}", mod.norm) for i, t in enumerate(tasks)]
    given = [answer[:100] for answer, _ in responses]
    oks = [mod.check(t, g) for t, g in zip(tasks, given)]
    with conn:
        learn_aid.close_stale(conn, sid)          # лениво: строка, оставшаяся открытой после старта, — «хвост»
        # 3 класс: успешная проверка повышает уровень темы с 1 до 2 — строка только при реальном изменении
        was = primary.topic_level(conn, sid, st["grade"], subject_id, topic) if mod is primary else None
        out, cid = learn_aid.entry_submit(conn, sid, scope, topic, [t["id"] for t in tasks], oks, given, attempt)
        if out and out["status"] == "gap" and mod is junior:
            junior.update_day_after_gap(conn, sid, st["grade"], subject_id, topic)
        level = (primary.level_change(conn, sid, st["grade"], subject_id, topic, was)
                 if out and mod is primary else None)
    if not out:
        return back(url)
    detail = [{**({"star": True} if primary.is_star(t) else {}), "prompt": primary.shown_prompt(t),
               "figure": mod.public(t).get("figure"), "given": g, "ok": ok, "pairs": pairs if not ok else [],
               "answer": t["accept"][0], "explain": t["explain"]}
              for t, g, ok, (_, pairs) in zip(tasks, given, oks, responses)]
    practice = tasks[0]
    if st["grade"] == 3:
        practice = primary.grade3_topic_task(conn, sid, subject_id, topic)
    return _page(request, conn, user, "subjects", "u2/entry.html", topic=topic, check_id=cid, items=[],
                 res={**out, "detail": detail, "theory_url": _entry_theory(mod, st, subject_id, topic),
                      "practice_url": "/u2/p/%s/%s" % (subject_id, practice["id"])},
                 level=level,
                 action="", back_url="/u2/p/%s" % subject_id, course=mod.SUBJECT_BY_ID[subject_id], oge=False)


@router.get("/lab", response_class=HTMLResponse)
def u2_labs(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    need_sid(conn, user)
    items = []
    for lab in labs.all_labs():
        items.append({**lab, "exams_label": labs.exams_label(lab)})
    return _page(request, conn, user, "today", "u2/lab_list.html", labs=items)


@router.get("/lab/{lab_id}", response_class=HTMLResponse)
def u2_lab(lab_id: str, request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    sid = need_sid(conn, user)
    lab = _lab_or_404(lab_id)
    enrolled = {e["exam_id"] for e in kn.exams_of(conn, sid)}
    if user["role"] == "student":
        u2_badges.sync(conn, sid, config.today(), lab=True)
    return _page(request, conn, user, "today", "u2/lab.html", lab=lab, result=None,
                 transfer=labs.transfer_public(lab, enrolled),
                 lab_json=labs.client_json(lab, random.randrange(1, 10 ** 6)))


@router.post("/lab/{lab_id}/check")
def u2_lab_check(lab_id: str, kind: str = Form(...), predict: str = Form(""), value: str = Form(""),
                 user=Depends(auth.check_csrf)):
    only_student(user)
    lab = _lab_or_404(lab_id)
    if kind == "predict":
        return labs.check_predict(lab, predict)
    if kind == "reading":
        return labs.check_reading(lab, value)
    raise HTTPException(400, "Неизвестный шаг")


@router.post("/lab/{lab_id}/transfer", response_class=HTMLResponse)
async def u2_lab_transfer(lab_id: str, request: Request, conn=Depends(get_db), user=Depends(auth.check_csrf)):
    sid, today = only_student(user), config.today()
    lab = _lab_or_404(lab_id)
    enrolled_rows = kn.exams_of(conn, sid)
    enrolled = {e["exam_id"] for e in enrolled_rows}
    items = labs.visible_transfer(lab, enrolled)
    if not items:
        raise HTTPException(400, "Сначала выбери экзамен по физике")
    form = await request.form()
    answers = [str(form.get("a%d" % i, ""))[:100] for i in range(len(items))]
    graded = labs.grade_transfer(items, answers)
    _budget(conn, sid, today, len(graded))
    before = {}
    for g in graded:
        if g["exam"] not in before:
            enr = next(e for e in enrolled_rows if e["exam_id"] == g["exam"])
            before[g["exam"]] = _card(enr, kn.load_states(conn, sid, g["exam"]), today)
    with conn:
        for g in graded:
            kn.record(conn, sid, g["exam"], g["task"], 1.0 if g["ok"] else 0.0, today, given=g["given"] or None,
                      update_state=not onsite_extra.is_practice(g["exam"], g["task"]))
            u2_gamification.record_exam_attempt(conn, sid, g["exam"], g["task"], g["ok"], today=today)
        for exam_id in before:
            kn.log_forecast(conn, sid, exam_id, today)
    u2_badges.sync(conn, sid, today)
    deltas = []
    for exam_id, was in before.items():
        enr = next(e for e in enrolled_rows if e["exam_id"] == exam_id)
        after = _card(enr, kn.load_states(conn, sid, exam_id), today)
        k = after["kind"]
        deltas.append({"title": after["title"], "kind": k, "was": was["fc"][k], "now": after["fc"][k]})
    shown = []
    for g in graded:
        name = "ОГЭ" if g["exam"].startswith("oge") else "ЕГЭ"
        shown.append({"label": "%s №%s" % (name, g["task"]), "text": g["text"], "ok": g["ok"],
                      "given": g["given"], "explain": "" if g["ok"] else g["explain"]})
    return _page(request, conn, user, "today", "u2/lab.html", lab=lab, result={"items": shown, "deltas": deltas},
                 transfer=[], lab_json="")


# Мини-пробник
MOCK_MINUTES = 25


def _mock_items(exam, seed):
    """Набор пробника: генерируемые номера из разных частей экзамена на MOCK_MINUTES минут. Пара (экзамен, сид)
    всегда даёт тот же набор и те же варианты — проверка на сервере пересборкой, как в тренажёре."""
    r = random.Random(f"mock-{exam['id']}-{seed}")
    by_n = {t["n"]: t for t in em.tasks(exam)}
    nums = sorted(n for n in GENERATED.get(exam["id"], ())
                  if n in by_n and not onsite_extra.is_practice(exam["id"], n))
    r.shuffle(nums)
    picked, left = [], MOCK_MINUTES
    for n in nums:
        m = kn.task_minutes(by_n[n])
        if m <= left:
            picked.append((n, r.randrange(1, 10 ** 6)))
            left -= m
    seen = []
    fixed = []
    for n, s in picked:
        fp = _variant_fp(exam["id"], n, s)
        if fp and fp in seen:
            s = pick.choose_seed(lambda seed, n=n: _variant_fp(exam["id"], n, seed), seen, rng=r)
            fp = _variant_fp(exam["id"], n, s)
        if fp:
            seen.append(fp)
        fixed.append((n, s))
    return sorted(fixed)


def _mock_ctx(exam, seed):
    items = []
    for n, s in _mock_items(exam, seed):
        v = _variant(exam["id"], n, s)
        items.append({"t": _task_info(exam, n), "seed": s, "v": v, "variant": oge_gen.public(v),
                      "text": oge_drill.rich(v["text"])})
    return items


def _check(exam_id, v, given):
    if v.get("source") == "extra":
        return onsite_extra.check(v, given)
    bank = BANKS.get(exam_id)
    return bank.check(v, given) if bank else oge_gen.check(v, given)


@router.get("/mock/{exam_id}", response_class=HTMLResponse)
def u2_mock(exam_id: str, request: Request, seed: int = 0, conn=Depends(get_db), user=Depends(auth.current_user)):
    sid, today = need_sid(conn, user), config.today()
    enr = _enrolled(conn, sid, exam_id)
    exam = em.load(exam_id)
    if not GENERATED.get(exam_id):
        raise HTTPException(404)
    if not 0 < seed < 10 ** 7:
        return back(f"/u2/mock/{exam_id}?seed={random.randrange(1, 10 ** 6)}")
    c = _card(enr, kn.load_states(conn, sid, exam_id), today)
    return _page(request, conn, user, "today", "u2/mock.html", c=c, seed=seed, items=_mock_ctx(exam, seed),
                 minutes=MOCK_MINUTES, result=None)


@router.post("/mock/{exam_id}", response_class=HTMLResponse)
async def u2_mock_submit(exam_id: str, request: Request, conn=Depends(get_db), user=Depends(auth.check_csrf)):
    sid, today = only_student(user), config.today()
    enr = _enrolled(conn, sid, exam_id)
    exam = em.load(exam_id)
    form = await request.form()
    try:
        seed = int(form.get("seed", 0))
    except ValueError:
        raise HTTPException(400)
    if not GENERATED.get(exam_id) or not 0 < seed < 10 ** 7:
        raise HTTPException(400)
    before = _card(enr, kn.load_states(conn, sid, exam_id), today)
    items = _mock_ctx(exam, seed)
    _budget(conn, sid, today, len(items))
    # Даже все верные ответы пробника двигают ожидаемый первичный балл не сильнее чем на MOCK_PRIMARY_CAP.
    raw = sum(0.5 * it["t"]["points"] * onsite_extra.weight(exam_id, it["t"]["key"]) for it in items)
    influence = 1.0 if raw <= kn.MOCK_PRIMARY_CAP else kn.MOCK_PRIMARY_CAP / raw
    with conn:
        for it in items:
            it["given"] = str(form.get("a%s" % it["t"]["key"], "")).strip()[:100]
            it["ok"] = bool(it["given"]) and _check(exam_id, it["v"], it["given"])
            it["answer"], it["explain"] = it["v"]["answer"], it["v"]["explain"]
            kn.record(conn, sid, exam_id, it["t"]["key"], 1.0 if it["ok"] else 0.0, today, seed=it["seed"],
                      given=it["given"], update_state=not onsite_extra.is_practice(exam_id, it["t"]["key"]),
                      influence=influence)
            u2_gamification.record_exam_attempt(conn, sid, exam_id, it["t"]["key"], it["ok"], today=today, seed=it["seed"])
        kn.log_forecast(conn, sid, exam_id, today)
    u2_badges.sync(conn, sid, today, mock=True)
    c = _card(enr, kn.load_states(conn, sid, exam_id), today)
    k = c["kind"]
    delta = {"from": before["fc"][k], "to": c["fc"][k], "primary": round(c["fc"]["primary"] - before["fc"]["primary"], 1)}
    result = {"right": sum(it["ok"] for it in items), "total": len(items),
              "points": sum(it["t"]["points"] for it in items if it["ok"]), "max_points": sum(it["t"]["points"] for it in items)}
    return _page(request, conn, user, "today", "u2/mock.html", c=c, seed=seed, items=items, minutes=MOCK_MINUTES,
                 result=result, delta=delta)


# Переводной в 9 класс на младшем пути
def _linked_student(conn, user):
    """Восьмиклассник на младшем пути: для него школьный план связан с переводным (app/perevod.py). Иначе None."""
    found = _school_student(conn, user)
    if not found or not _linked(found[1], found[2]):
        return None
    return found


def _perevod_items(exam, pairs):
    """Условия пробника — в том же виде, что мини-пробник экзаменационного пути (формат условия и проверка общие)."""
    out = []
    for n, s in pairs:
        v = _variant(perevod.EXAM_ID, n, s)
        out.append({"t": _task_info(exam, n), "seed": s, "v": v, "variant": oge_gen.public(v), "text": oge_drill.rich(v["text"]),
                    "numeric": bool(re.fullmatch(r"-?\d+", str(v["answer"])))})
    return out


@router.get("/perevod", response_class=HTMLResponse)
def u2_perevod(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    """Темы переводного, прогноз и мини-пробник недели — восьмикласснику на младшем пути. Экзаменационный путь
    восьмиклассника ведёт на его страницу экзамена; остальным (3–7, 9–11 классы) раздел закрыт."""
    found = _linked_student(conn, user)
    if not found:
        st = students.get_student(conn, need_sid(conn, user))
        if st and st.get("grade") == perevod.LINK_GRADE and not students.is_school_path(st):
            return back("/u2/subject/%s" % perevod.EXAM_ID if perevod.enrollment(conn, st["id"]) else "/u2/start?step=Переводной")
        raise HTTPException(404)
    return _page(request, conn, user, "subjects", "u2/perevod.html", p=perevod.overview(conn, found[0], config.today()))


@router.post("/perevod/goal")
def u2_perevod_goal(goal: int = Form(...), conn=Depends(get_db), user=Depends(auth.check_csrf)):
    """Цель по отметке на странице переводного: 3, 4 или 5."""
    only_student(user)
    found = _linked_student(conn, user)
    if not found:
        raise HTTPException(404)
    with conn:
        if not perevod.set_goal(conn, found[0], goal):
            raise HTTPException(400, "Цель — «3», «4» или «5»")
    return back("/u2/perevod")


@router.get("/perevod/mock", response_class=HTMLResponse)
def u2_perevod_mock(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    """Мини-пробник недели: 5 заданий — по одному из каждой темы, без подсказок. Сданный на этой неделе не
    открывается второй раз. Преподаватель видит условия в режиме просмотра (кнопки сдачи нет)."""
    found = _linked_student(conn, user)
    if not found:
        raise HTTPException(404)
    sid, today = found[0], config.today()
    if perevod.week_result(conn, sid, today):
        return back("/u2/perevod")
    items = _perevod_items(perevod.exam(), perevod.items(sid, today))
    return _page(request, conn, user, "subjects", "u2/jr_mock.html", items=items, result=None,
                 minutes=perevod.MOCK_MINUTES, next=perevod.next_when(today), week=perevod.monday(today).isoformat())


@router.post("/perevod/mock", response_class=HTMLResponse)
async def u2_perevod_mock_submit(request: Request, conn=Depends(get_db), user=Depends(auth.check_csrf)):
    """Сдача пробника недели: каждая задача — попытка в журнале и шаг прогноза (с тем же потолком влияния, что у
    мини-пробника экзаменационного пути). Первый сданный пробник связывает ученика с экзаменом (exam_enroll):
    на экзаменационном пути прогресс и прогноз уже будут на месте. Повторная отправка (обновление страницы)
    ничего не пишет второй раз — показывает уже записанный итог. Форма несёт неделю набора (скрытое поле week):
    форма, открытая на прошлой неделе, в новый набор ничего не записывает."""
    sid = only_student(user)
    found = _linked_student(conn, user)
    if not found:
        raise HTTPException(404)
    today = config.today()
    form = await request.form()
    if str(form.get("week", "")).strip() != perevod.monday(today).isoformat():
        # вкладка пережила воскресенье (или форма подделана): ответы не относятся к набору этой недели — ничего
        # не пишем, ученик попадает на страницу переводного, где открыт уже новый набор
        return back("/u2/perevod")
    exam, pairs = perevod.exam(), perevod.items(sid, today)
    items = _perevod_items(exam, pairs)
    before = kn.forecast(exam, kn.load_states(conn, sid, perevod.EXAM_ID), today)
    _budget(conn, sid, today, len(items))
    # Даже все верные ответы пробника двигают ожидаемый первичный балл не сильнее чем на MOCK_PRIMARY_CAP.
    raw = sum(0.5 * it["t"]["points"] * onsite_extra.weight(perevod.EXAM_ID, it["t"]["key"]) for it in items)
    influence = 1.0 if raw <= kn.MOCK_PRIMARY_CAP else kn.MOCK_PRIMARY_CAP / raw
    with conn:
        # «сдан ли на этой неделе» проверяем и пишем в одной транзакции, сразу заняв блокировку на запись
        conn.execute("BEGIN IMMEDIATE")
        done = perevod.week_result(conn, sid, today)
        if done is None:
            perevod.link(conn, sid)
            for it in items:
                it["given"] = str(form.get("a%s" % it["t"]["key"], "")).strip()[:100]
                it["ok"] = bool(it["given"]) and _check(perevod.EXAM_ID, it["v"], it["given"])
                kn.record(conn, sid, perevod.EXAM_ID, it["t"]["key"], 1.0 if it["ok"] else 0.0, today,
                          seed=it["seed"], given=it["given"], influence=influence)
                u2_gamification.record_exam_attempt(conn, sid, perevod.EXAM_ID, it["t"]["key"], it["ok"], today=today, seed=it["seed"])
            kn.log_forecast(conn, sid, perevod.EXAM_ID, today)
            done = perevod.week_result(conn, sid, today)
    if done is None:                             # набор не записался целиком (такого быть не должно) — пустой итог не показываем
        return back("/u2/perevod")
    u2_badges.sync(conn, sid, today, mock=True)
    for it in items:
        row = next(r for r in done["items"] if r["n"] == it["t"]["key"])
        it.update(given=row["given"], ok=row["ok"], steps=_steps_view(it["v"]))
        it["answer"], it["explain"] = it["v"]["answer"], it["v"]["explain"]
    enr = perevod.enrollment(conn, sid) or {"exam_id": perevod.EXAM_ID, "goal": perevod.DEFAULT_GOAL, "exam_date": None}
    after = _card(enr, kn.load_states(conn, sid, perevod.EXAM_ID), today)
    # first — прогноза «до» не было вовсе (первые данные по экзамену): в результате говорим «прогноз появился»
    delta = {"from": before["grade"], "to": after["fc"]["grade"], "primary": round(after["fc"]["primary"] - before["primary"], 1),
             "from_low": before["grade_low"], "from_high": before["grade_high"],
             "first": not before["attempts"] and not before["self_based"]["count"]}
    return _page(request, conn, user, "subjects", "u2/jr_mock.html", items=items, c=after, result=done, delta=delta,
                 minutes=perevod.MOCK_MINUTES, next=perevod.next_when(today))


# Недельная проверка 3–7 классов (umedu 1.6.39)
def _weekly_student(conn, user):
    found = _school_student(conn, user)
    if not found or not weekly_check.eligible(found[1]):
        return None
    return found


@router.get("/weekly-check", response_class=HTMLResponse)
def u2_weekly_check(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    found = _weekly_student(conn, user)
    if not found:
        st = students.get_student(conn, need_sid(conn, user))
        if st and st.get("grade") == perevod.LINK_GRADE and perevod.linked(st):
            return back("/u2/perevod")
        raise HTTPException(404)
    sid, st, _mod = found
    p = weekly_check.overview(conn, sid, st, config.today())
    return _page(request, conn, user, "today", "u2/weekly_check.html", p=p)


@router.get("/weekly-check/mock", response_class=HTMLResponse)
def u2_weekly_check_mock(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    found = _weekly_student(conn, user)
    if not found:
        raise HTTPException(404)
    sid, st, _mod = found
    today = config.today()
    if weekly_check.week_result(conn, sid, today):
        return back("/u2/weekly-check")
    p = weekly_check.overview(conn, sid, st, today)
    items = weekly_check.pick_items(conn, sid, st, today)
    return _page(request, conn, user, "today", "u2/weekly_check_mock.html", p=p, items=items, result=None)


@router.post("/weekly-check/mock", response_class=HTMLResponse)
async def u2_weekly_check_mock_submit(request: Request, conn=Depends(get_db), user=Depends(auth.check_csrf)):
    sid = only_student(user)
    found = _weekly_student(conn, user)
    if not found:
        raise HTTPException(404)
    _sid2, st, _mod = found
    today = config.today()
    form = await request.form()
    if str(form.get("week", "")).strip() != weekly_check.monday(today).isoformat():
        return back("/u2/weekly-check")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        done = weekly_check.week_result(conn, sid, today)
        if done is None:
            answers = {str(i): str(form.get("a%s" % i, "")).strip()[:100]
                       for i in range(len(weekly_check.pick_items(conn, sid, st, today)))}
            done = weekly_check.submit(conn, sid, st, today, answers)
    if done is None:
        return back("/u2/weekly-check")
    p = weekly_check.overview(conn, sid, st, today)
    p["last"] = done
    p["open"] = False
    good, bad = weekly_check._breakdown(done["items"])
    p["good"], p["bad"] = good, bad
    return _page(request, conn, user, "today", "u2/weekly_check_mock.html", p=p, items=[], result=done)


# Вызов недели 3–8 классов (umedu 1.6.45)
def _challenge_student(conn, user):
    found = _school_student(conn, user)
    if not found or not challenge.eligible(found[1]):
        return None
    return found


@router.get("/challenge", response_class=HTMLResponse)
def u2_challenge(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    found = _challenge_student(conn, user)
    if not found:
        raise HTTPException(404)
    sid, st, _mod = found
    p = challenge.overview(conn, sid, st, config.today())
    return _page(request, conn, user, "today", "u2/challenge.html", p=p)


@router.get("/challenge/run", response_class=HTMLResponse)
def u2_challenge_run(request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    found = _challenge_student(conn, user)
    if not found:
        raise HTTPException(404)
    sid, st, _mod = found
    today = config.today()
    if challenge.week_result(conn, sid, today):
        return back("/u2/challenge")
    p = challenge.overview(conn, sid, st, today)
    items, _theme = challenge.pick_items(st["grade"], today)
    return _page(request, conn, user, "today", "u2/challenge_run.html", p=p, items=items, result=None)


@router.post("/challenge/run", response_class=HTMLResponse)
async def u2_challenge_run_submit(request: Request, conn=Depends(get_db), user=Depends(auth.check_csrf)):
    sid = only_student(user)
    found = _challenge_student(conn, user)
    if not found:
        raise HTTPException(404)
    _sid2, st, _mod = found
    today = config.today()
    form = await request.form()
    if str(form.get("week", "")).strip() != challenge.week_of(today):
        return back("/u2/challenge")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        done = challenge.week_result(conn, sid, today)
        if done is None:
            items, _theme = challenge.pick_items(st["grade"], today)
            answers = {str(i): str(form.get("a%s" % i, "")).strip()[:100]
                       for i in range(len(items))}
            done = challenge.submit(conn, sid, st, today, answers)
    if done is None:
        return back("/u2/challenge")
    p = challenge.overview(conn, sid, st, today)
    p["last"] = done
    p["open"] = False
    return _page(request, conn, user, "today", "u2/challenge_run.html", p=p, items=[], result=done)


@router.get("/challenge/gramota/{week}", response_class=HTMLResponse)
def u2_challenge_gramota(week: str, request: Request, conn=Depends(get_db), user=Depends(auth.current_user)):
    sid = need_sid(conn, user)
    st = students.get_student(conn, sid)
    if not st or not challenge.eligible(st):
        raise HTTPException(404)
    cert = certificates.find(conn, sid, "challenge", week)
    if not cert:
        raise HTTPException(404)
    from .main import cert_signer

    return render(request, "certificate.html", conn, user, cert=cert,
                  holder=certificates.holder_name(conn, sid),
                  teacher_name=cert_signer(conn), year=(cert["date"] or "")[:4],
                  back_url="/u2/challenge")


# Учитель: класс по экзаменам
WEAK_SHOWN = 3


def _class_row(conn, st, enr, today):
    states = kn.load_states(conn, st["id"], enr["exam_id"])
    c = _card(enr, states, today)
    tried = [(kn.decay(s, today)["p"], k) for k, s in states.items() if s["n"]]
    weak = []
    for p, k in sorted(tried)[:WEAK_SHOWN]:
        if p < REVIEW_MIN_P:
            info = _task_info(c["exam"], k)
            weak.append({"key": k, "label": info["label"], "title": info["title"], "p": p})
    since = (today - timedelta(days=7)).isoformat()
    week = conn.execute("SELECT COUNT(*) FROM skill_attempt WHERE student_id = ? AND exam_id = ? AND day >= ?",
                        (st["id"], enr["exam_id"], since)).fetchone()[0]
    last = max((s["last"] for s in states.values() if s["n"] and s.get("last")), default=None)
    return {"sid": st["id"], "name": st["display_name"], "c": c, "weak": weak, "week": week, "last": last}


@router.get("/class", response_class=HTMLResponse)
def u2_class(request: Request, conn=Depends(get_db), user=Depends(auth.teacher_required)):
    """Все ученики по экзаменам: прогноз, цель, разрыв, слабые номера, активность за неделю. Выше — у кого разрыв
    с целью больше."""
    today, exams = config.today(), {}
    for st in students.list_students(conn):
        for enr in kn.exams_of(conn, st["id"]):
            row = _class_row(conn, st, enr, today)
            ex = exams.setdefault(enr["exam_id"], {"title": row["c"]["title"], "kind": row["c"]["kind"], "rows": []})
            ex["rows"].append(row)
    for ex in exams.values():
        ex["rows"].sort(key=lambda r: (-r["c"]["gap"], r["name"]))
    return render(request, "u2/class.html", conn, user, tab=None, tabs=[], exams=list(exams.values()),
                  **u2_theme.context(conn, None))
