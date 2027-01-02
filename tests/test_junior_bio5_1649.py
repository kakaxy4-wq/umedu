"""Биология 5 класса на младшем пути (umedu 1.6.49): предмет, теория «Разобраться», задания и сохранность
старого прогресса при появлении нового предмета в классе."""
import json
import re
from collections import Counter
from html import unescape
from datetime import date, timedelta
from pathlib import Path

import pytest

from app import (account, challenge, config, junior, learn_aid, offer, primary, school_assign, theme, theory, try_pool,
                 u2_gamification, weak_topics, weekly_check)
from app.db import connect
from test_app import _fam_csrf, client  # noqa: F401
from test_primary import _child
from test_school_assignments import _make_teacher, _teacher_add_student

SATURDAY = date(2026, 12, 5)
TOPICS = [
    "Биология — наука о живой природе",
    "Признаки живых организмов",
    "Клетка и микроскоп",
    "Царства живой природы",
]
GRADE5 = ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
LEAD5 = "Математика, русский, информатика, английский, биология, география, история, литература и обществознание, без ОГЭ и ЕГЭ. Каждый день короткие задания и шаг «Разобраться»."


def _umedu(monkeypatch, today=SATURDAY):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    if today is not None:
        monkeypatch.setattr(config, "today", lambda: today)


def _login_child(client, login_name, password="kot-luna-27"):
    client.cookies.clear()
    r = client.post("/login", data={"username": login_name, "password": password}, follow_redirects=False)
    assert r.status_code == 303, r.text


def _sid(login_name):
    return connect().execute("SELECT id FROM users WHERE username = ?", (login_name,)).fetchone()[0]


def _student(sid):
    return dict(connect().execute("SELECT * FROM users WHERE id = ?", (sid,)).fetchone())


def _csrf(page):
    return re.search(r'name="csrf" content="([^"]+)"', page).group(1)


def _main_subjects(day):
    return [g["subject"] for g in day["groups"]]


def _extra_subjects(day):
    return [g["subject"] for g in day["extra_groups"]]


def _task_ids(day, main=True):
    return [it["id"] for it in (day["recommended"] if main else day["extra_items"]) if it["kind"] == "task"]


def _plan(sid):
    conn = connect()
    try:
        with conn:
            return junior.today_plan(conn, sid, 5, extra=junior.day_extra(conn, sid, grade=5))
    finally:
        conn.close()


def _save_plan(sid, tasks):
    with connect() as conn:
        for slot, task in enumerate(tasks):
            conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, ?, ?)",
                         (sid, config.today().isoformat(), slot, task["id"]))


def _plan_rows(sid):
    return [tuple(r) for r in connect().execute(
        "SELECT slot, task_id FROM primary_day WHERE student_id = ? AND day = ? ORDER BY slot",
        (sid, config.today().isoformat()))]


def _progress(sid):
    """Журнал ответов, расписание повторов, звёзды и XP ученика — всё, что не должно меняться от пересборки плана."""
    conn = connect()
    try:
        return {
            "attempts": [tuple(r) for r in conn.execute(
                "SELECT id, task_id, ok, given, created_at FROM primary_attempt WHERE student_id = ? ORDER BY id", (sid,))],
            "reviews": [tuple(r) for r in conn.execute(
                "SELECT task_id, box, due FROM primary_review WHERE student_id = ? ORDER BY task_id", (sid,))],
            "stars": [tuple(r) for r in conn.execute(
                "SELECT source_kind, source_key, stars, reason, created_at FROM u2_star_award WHERE student_id = ? "
                "ORDER BY source_key", (sid,))],
            "xp": [tuple(r) for r in conn.execute(
                "SELECT dedupe_key, kind, xp, created_at FROM u2_xp_event WHERE student_id = ? ORDER BY dedupe_key", (sid,))],
        }
    finally:
        conn.close()


def _miss_twice(sid, task):
    with connect() as conn:
        junior.answer(conn, sid, task, "___нет___")
        junior.answer(conn, sid, task, "___нет___")


def test_biology_is_a_grade5_subject_with_four_topics_and_theory():
    assert [s["id"] for s in junior.SUBJECTS] == ["math", "geom", "phys", "chem", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert (junior.SUBJECT_BY_ID["bio"]["title"], junior.SUBJECT_BY_ID["bio"]["emoji"]) == ("Биология", "🌿")
    assert [s["id"] for s in junior.subjects_for(5)] == GRADE5
    for grade in (6, 7, 8):
        assert ("bio" in [s["id"] for s in junior.subjects_for(grade)]) == (grade < 8), grade
    assert junior.exam_id_of(5, "bio") == "jr-bio-5" and junior.theory_key_exists("jr-bio-5", 4)
    assert not junior.theory_key_exists("jr-bio-8", 1) and not junior.theory_key_exists("jr-bio-5", 5)
    assert junior.counts()[(5, "bio")] == 24

    bio = junior.tasks_for(5, "bio")
    assert len(bio) == 24 and list(dict.fromkeys(t["topic"] for t in bio)) == TOPICS
    assert [t["id"] for t in bio] == (["jb5in-%02d" % n for n in range(1, 7)] + ["jb5lv-%02d" % n for n in range(1, 7)]
                                      + ["jb5cl-%02d" % n for n in range(1, 7)] + ["jb5kg-%02d" % n for n in range(1, 7)])
    ids = [t["id"] for t in junior.TASKS]
    assert len(set(ids)) == len(ids) and ids.index("je8c2-06") < ids.index("jb5in-01") < ids.index("match5-01")
    for n, topic in enumerate(TOPICS):
        block = [t for t in bio if t["topic"] == topic]
        assert len(block) == 6 and learn_aid.entry_ready(junior, 5, "bio", topic)
        assert {t["grade"] for t in block} == {5} and {t["subject"] for t in block} == {"bio"}
        assert junior.topic_keys(5, "bio")[topic] == n + 1
        lesson = theory.get("jr-bio-5", n + 1)
        assert lesson["topic"] == topic and lesson["status"] == "verified" and 2 <= lesson["minutes"] <= 4
        for t in block:
            assert t["accept"][0].lower() in t["explain"].lower() and t["hint"]
            assert not learn_aid.leaks(t["hint"], t["accept"]) and t["accept"][0].lower() not in t["hint"].lower()
            assert learn_aid.school_hint_texts(junior, t)[1] == t["hint"]
            assert not t.get("format") and not t.get("figure") and " / " not in t["prompt"]
            for a in t["accept"]:
                assert junior.check(t, a), (t["id"], a)
            assert not junior.check(t, "___нет___") and not junior.check(t, "")
            if t["choices"]:
                assert t["accept"][0] in t["choices"] and [c for c in t["choices"] if c != t["accept"][0]]
    assert junior.check(junior.BY_ID["jb5kg-05"], "Грибница.") and junior.check(junior.BY_ID["jb5kg-05"], "мицелий")
    assert not junior.check(junior.BY_ID["jb5kg-05"], "гриб")
    assert not junior.public(junior.BY_ID["jb5in-05"])["numeric"] and not junior.public(junior.BY_ID["jb5in-05"])["letter"]
    counts = junior.counts()
    assert counts[(5, "eng")] == 24 and counts[(5, "math")] == 91 and counts[(5, "russian")] == 98
    assert list(junior.topic_keys(5, "eng").values()) == [1, 2, 3, 4]


def test_biology_choice_order_on_student_entry_and_trial_pages(client, monkeypatch):
    _umedu(monkeypatch)
    _child(client, 5, "bioorder", "Аня")
    _login_child(client, "bioorder")
    positions = Counter()
    for task in junior.tasks_for(5, "bio"):
        if task["choices"]:
            html = client.get("/u2/p/bio/" + task["id"]).text
            choices = [unescape(c) for c in re.findall(r'<button class="jr-choice" name="answer" value="([^"]+)">', html)]
            assert choices == task["choices"]
            correct = [i for i, choice in enumerate(choices, 1) if junior.check(task, choice)]
            assert len(correct) == 1
            positions.update(correct)
    assert positions == {1: 5, 2: 5, 3: 5, 4: 5}

    for n in range(1, 5):
        page = client.get(f"/u2/entry/bio/{n}")
        for i, tid in enumerate(json.loads(page.context["entry_items"])):
            choices = re.findall(fr'<input type="radio" name="a{i}" value="([^"]+)"', page.text)
            assert [unescape(c) for c in choices] == junior.get_task(tid)["choices"]

    client.cookies.clear()
    monkeypatch.setattr(theme, "THEME", "public")
    for n, item in enumerate(try_pool.pool(5, "bio")):
        html = client.get(f"/try?grade=5&subject=bio&n={n}").text
        choices = re.findall(r'<button class="try-choice" name="answer" value="([^"]+)">', html)
        assert [unescape(c) for c in choices] == junior.get_task(item["id"])["choices"]


def test_validate_keeps_biology_in_grades_5_to_7(monkeypatch):
    original = junior.TASKS
    base = junior.BY_ID["jb5in-01"]
    extra = {**base, "topic": "Тестовая тема"}
    monkeypatch.setattr(junior, "TASKS", original + [{**extra, "id": "jb8zz-01", "grade": 8}])
    with pytest.raises(RuntimeError, match="только в 5–7 классах"):
        junior._validate()
    monkeypatch.setattr(junior, "TASKS", original + [{**extra, "id": "jb5zz-%02d" % n} for n in range(1, 6)])
    with pytest.raises(RuntimeError, match="по 6 на тему"):
        junior._validate()
    monkeypatch.setattr(junior, "TASKS", original + [{**extra, "id": "jb5zz-%02d" % n} for n in range(1, 7)])
    junior._validate()


def test_grade5_student_pages_lessons_theory_and_answers(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 5, "bio5", "Аня")
    _child(client, 8, "bio8", "Олег")
    _login_child(client, "bio5")

    lessons = client.get("/u2/subjects")
    assert lessons.status_code == 200 and "Биология" in lessons.text and 'u2-sub-ico bio' in lessons.text

    page = client.get("/u2/p/bio")
    assert page.status_code == 200
    for topic in TOPICS:
        assert topic in page.text
    assert 'u2-sub-ico bio' in page.text and 'href="/u2/learn/jr-bio-5/1"' in page.text
    assert 'href="/u2/entry/bio/1"' in page.text and 'href="/u2/entry/bio/4"' in page.text

    for n in range(1, 5):
        learn = client.get("/u2/learn/jr-bio-5/%d" % n)
        assert learn.status_code == 200 and "Разобраться" in learn.text and TOPICS[n - 1] in learn.text
    assert client.get("/u2/learn/jr-bio-5/5").status_code == 404
    entry = client.get("/u2/entry/bio/1")
    assert entry.status_code == 200 and "Входная проверка: %s" % TOPICS[0] in entry.text
    assert client.get("/u2/entry/bio/5").status_code == 404

    me = client.get("/u2/me").text
    assert "Каждый день — по одному заданию на предмет: Математика, русский язык, английский язык и биология, а информатика, география, история, литература и обществознание чередуются по дням." in me

    today = client.get("/u2/today")
    assert "Биология" in today.text and "Разобраться" in today.text
    csrf = _csrf(today.text)
    choice = junior.BY_ID["jb5in-02"]
    task_page = client.get("/u2/p/bio/%s" % choice["id"])
    assert task_page.status_code == 200 and "Почти" not in task_page.text
    bad = client.post("/u2/p/bio/%s" % choice["id"], data={"answer": next(c for c in choice["choices"] if not junior.check(choice, c)), "csrf": csrf})
    assert bad.status_code == 200 and "Почти" in bad.text
    assert choice["explain"] not in bad.text and "Правильный ответ:" not in bad.text
    ok = client.post("/u2/p/bio/%s" % choice["id"], data={"answer": choice["accept"][0], "csrf": csrf})
    assert ok.status_code == 200 and "Верно" in ok.text and choice["explain"] in ok.text
    typed = junior.BY_ID["jb5in-05"]
    ok = client.post("/u2/p/bio/%s" % typed["id"], data={"answer": "  Ботаника ", "csrf": csrf})
    assert ok.status_code == 200 and "Верно" in ok.text
    assert "Дальше" in ok.text and 'href="/u2/p/bio/jb5in-06"' in ok.text

    _login_child(client, "bio8")
    assert client.get("/u2/p/bio").status_code == 404
    assert client.get("/u2/p/bio/jb5in-01").status_code == 404
    assert client.get("/u2/learn/jr-bio-5/1").status_code == 404
    assert client.get("/u2/entry/bio/1").status_code == 404
    assert "Биология" not in client.get("/u2/subjects").text


def test_gap_on_biology_topic_goes_to_day_plan_and_parent_sees_it(client, monkeypatch):  # noqa: F811
    """Пробел по входной проверке биологии ставит тему в план дня — как у остальных предметов."""
    _umedu(monkeypatch)
    _child(client, 5, "biogap", "Лена")
    sid = _sid("biogap")
    topic = TOPICS[2]
    scope = learn_aid.school_scope(5, "bio", False)
    items = [t["id"] for t in junior.tasks_for(5, "bio") if t["topic"] == topic][:6]
    conn = connect()
    try:
        with conn:
            result, _ = learn_aid.entry_submit(conn, sid, scope, topic, items, [False] * 6, [""] * 6,
                                               learn_aid.entry_count(conn, sid, scope, topic))
            assert result["status"] == "gap"
            plan = junior.today_plan(conn, sid, 5)
    finally:
        conn.close()
    bio = [it for it in plan["recommended"] if it["subject"] == "bio"]
    lesson = next(it for it in bio if it["kind"] == "theory")
    task = next(it for it in bio if it["kind"] == "task")
    assert (lesson["href"], lesson["topic"]) == ("/u2/learn/jr-bio-5/3", topic)
    assert (task["id"], task["why"]) == ("jb5cl-01", "пробел")
    assert weak_topics.view(connect(), _student(sid))["topics"] == [
        {"subject": "bio", "subject_title": "Биология", "topic": topic, "waiting": 0, "due": "",
         "gap": True, "note": "по входной проверке нужно разобраться"}]
    page = client.get("/family/child/%d" % sid).text
    assert LEAD5 in page and "Биология · %s — по входной проверке нужно разобраться" % topic in page


def test_fresh_grade5_plan_has_biology(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 5, "freshbio", "Даша")
    sid = _sid("freshbio")
    plan = _plan(sid)
    assert set(_main_subjects(plan)) == {"math", "russian", "eng", "bio", "geo"} and plan["goal"] == 5
    assert plan["extra_groups"] == [] and plan["used"]["bio"] <= junior.SUBJECT_DAY_MINUTES
    bio = [it for it in plan["recommended"] if it["subject"] == "bio"]
    assert [it["kind"] for it in bio] == ["theory", "task"]
    assert bio[0]["href"] == "/u2/learn/jr-bio-5/1" and bio[1]["why"] == "новое"


def test_old_two_task_plan_gets_biology_and_keeps_old_tasks(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 5, "oldbio2", "Оля")
    sid = _sid("oldbio2")
    math, rus = junior.tasks_for(5, "math")[0], junior.tasks_for(5, "russian")[0]
    _save_plan(sid, [math, rus])
    before = _plan_rows(sid)
    plan = _plan(sid)
    assert set(_main_subjects(plan)) == {"math", "russian", "eng", "bio", "geo"} and plan["goal"] == 5
    ids = _task_ids(plan)
    assert math["id"] in ids and rus["id"] in ids
    assert any(junior.get_task(i)["subject"] == "bio" for i in ids)
    assert _plan_rows(sid)[:2] == before
    assert len(_plan_rows(sid)) == 5 and _plan(sid) == plan


def test_old_plan_with_extra_keeps_extra_and_gets_biology_in_main(client, monkeypatch):  # noqa: F811
    """План, сохранённый после 1.6.41 (математика, русский, английский и одно «Ещё»), не теряет задания:
    биология приходит основной, прежнее дополнительное остаётся дополнительным."""
    _umedu(monkeypatch)
    _child(client, 5, "oldbio4", "Ян")
    sid = _sid("oldbio4")
    math, rus, eng = junior.tasks_for(5, "math")[0], junior.tasks_for(5, "russian")[0], junior.tasks_for(5, "eng")[0]
    extra_math = junior.tasks_for(5, "math")[1]
    _save_plan(sid, [math, rus, eng, extra_math])
    before = _plan_rows(sid)
    assert junior.day_extra(connect(), sid, grade=5) == 0           # четвёртый слот теперь основной, «Ещё» не считается
    plan = _plan(sid)
    assert set(_main_subjects(plan)) == {"math", "russian", "eng", "bio", "geo"} and plan["goal"] == 5
    assert "bio" in _main_subjects(plan) and "bio" not in _extra_subjects(plan)
    main_ids, extra_ids = _task_ids(plan), _task_ids(plan, main=False)
    assert {math["id"], rus["id"], eng["id"]} <= set(main_ids)
    assert extra_math["id"] in extra_ids and extra_math["id"] not in main_ids
    assert _plan_rows(sid)[:4] == before and len(_plan_rows(sid)) == 6
    again = _plan(sid)
    assert _task_ids(again) == main_ids and _task_ids(again, main=False) == extra_ids


def test_old_plan_without_english_gets_both_new_subjects_and_keeps_old_progress(client, monkeypatch):  # noqa: F811
    """План до 1.6.41: два предмета и «Ещё». Ответы, звёзды и повторы не меняются, старые задания остаются
    на своих местах, английский и биология добавляются основными. День — настоящий: ответ записывается
    с текущим временем, и решённое сегодня задание должно остаться решённым в плане."""
    _umedu(monkeypatch, today=None)
    _child(client, 5, "oldbio3", "Коля")
    sid = _sid("oldbio3")
    math_tasks = junior.tasks_for(5, "math")
    math, extra_math, rus = math_tasks[0], math_tasks[1], junior.tasks_for(5, "russian")[0]
    conn = connect()
    try:
        with conn:
            _save_plan(sid, [math, rus, extra_math])
            for t in math_tasks[:3]:                                # тема решена — звезда за тему
                junior.answer(conn, sid, t, t["accept"][0])
            junior.answer(conn, sid, rus, "___нет___")
            junior.answer(conn, sid, rus, "___нет___")              # две ошибки — повтор завтра
            u2_gamification.sync_stars(conn, sid, config.today())
    finally:
        conn.close()
    before, day_rows = _progress(sid), _plan_rows(sid)
    assert len(before["attempts"]) == 5 and len(before["reviews"]) == 1
    assert ("school_topic", "5:math:%s" % math["topic"], 1) in [r[:3] for r in before["stars"]]

    _login_child(client, "oldbio3")
    page = client.get("/u2/today")
    assert page.status_code == 200 and "Биология" in page.text and "Английский язык" in page.text
    plan = page.context["day"]
    assert set(_main_subjects(plan)) == {"math", "russian", "eng", "bio", ("geo", "inf", "hist", "lit", "soc")[config.today().toordinal() % 5]} and plan["goal"] == 5
    main_ids, extra_ids = _task_ids(plan), _task_ids(plan, main=False)
    assert {math["id"], rus["id"]} <= set(main_ids) and extra_math["id"] in extra_ids
    assert any(junior.get_task(i)["subject"] == "bio" for i in main_ids)
    assert any(junior.get_task(i)["subject"] == "eng" for i in main_ids)
    math_item = next(it for it in plan["recommended"] if it["kind"] == "task" and it["id"] == math["id"])
    rus_item = next(it for it in plan["recommended"] if it["kind"] == "task" and it["id"] == rus["id"])
    assert math_item["done"] and not rus_item["done"]
    assert _plan_rows(sid)[:3] == day_rows and len(_plan_rows(sid)) == 6
    assert _progress(sid) == before


def test_biology_review_returns_to_plan_and_to_parent(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 5, "revbio", "Таня")
    sid = _sid("revbio")
    task = junior.BY_ID["jb5cl-01"]
    _miss_twice(sid, task)
    assert connect().execute("SELECT due FROM primary_review WHERE student_id = ? AND task_id = ?",
                             (sid, task["id"])).fetchone()[0] == (SATURDAY + timedelta(days=1)).isoformat()
    assert task["id"] not in _task_ids(_plan(sid))

    view = weak_topics.view(connect(), _student(sid))
    assert [(t["subject"], t["subject_title"], t["topic"], t["waiting"], t["gap"]) for t in view["topics"]] == [
        ("bio", "Биология", TOPICS[2], 1, False)]
    page = client.get("/family/child/%d" % sid).text
    assert "Биология · %s — 1 задание ждёт повторения" % TOPICS[2] in page and LEAD5 in page

    monkeypatch.setattr(config, "today", lambda: SATURDAY + timedelta(days=1))
    plan = _plan(sid)
    bio = [it for it in plan["recommended"] if it["subject"] == "bio" and it["kind"] == "task"]
    assert [(it["id"], it["why"]) for it in bio] == [(task["id"], "повтори")]


def test_parent_and_teacher_can_assign_biology_topics(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 5, "assignbio", "Гриша")
    sid = _sid("assignbio")
    catalog = {s["id"]: s for s in school_assign.catalog(5)}
    assert list(catalog) == GRADE5 and catalog["bio"]["topics"] == TOPICS

    page = client.get("/family/child/%d" % sid).text
    assert "Задания по темам" in page and '<option value="bio">Биология</option>' in page
    assert '<optgroup label="Биология">' in page
    for topic in TOPICS:
        assert '<option value="%s">' % topic in page
    due = (config.today() + timedelta(days=3)).isoformat()
    r = client.post("/family/child/%d/assignments" % sid, data={"subject": "bio", "topic": TOPICS[3], "due_day": due,
                                                               "note": "к пятнице", "csrf": _fam_csrf(page)},
                    follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/family/child/%d" % sid).text
    assert "От вас" in page and TOPICS[3] in page and "Биология" in page

    csrf = _make_teacher(client, "t_bio", "Учитель")
    _teacher_add_student(client, csrf, "Мила", "mila5", 5)
    page = client.get("/teacher/assignments").text
    assert "Биология" in page
    csrf2 = _csrf(page)
    r = client.post("/teacher/assignments", data={"target": "student:%d" % _sid("mila5"), "subject": "bio",
                                                 "topic": TOPICS[1], "due_day": due, "note": "", "csrf": csrf2},
                    follow_redirects=False)
    assert r.status_code == 303
    assert TOPICS[1] in client.get("/teacher/assignments").text

    for login_name, password, title in (("assignbio", "kot-luna-27", "Задания от родителя"),
                                        ("mila5", "child-pass-1", "Задания от учителя")):
        _login_child(client, login_name, password)
        today = client.get("/u2/today").text
        assert title in today and "Биология" in today
        aid = connect().execute("SELECT id FROM school_assignment WHERE student_id = ?", (_sid(login_name),)).fetchone()[0]
        r = client.get("/u2/assign/%d" % aid, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/u2/p/bio/")
        task = junior.get_task(r.headers["location"].rsplit("/", 1)[-1])
        assert task["topic"] in TOPICS
        ok = client.post(r.headers["location"], data={"csrf": _csrf(today), "answer": task["accept"][0]})
        assert ok.status_code == 200 and "Верно" in ok.text


def test_weekly_check_and_challenge_keep_old_subjects(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 5, "wcbio", "Вася")
    sid = _sid("wcbio")
    assert [s["id"] for s in weekly_check._subjects(5)] == ["math", "russian"]
    for grade in (6, 7):
        assert "bio" not in [s["id"] for s in weekly_check._subjects(grade)]
    conn = connect()
    try:
        items = weekly_check.pick_items(conn, sid, _student(sid), config.today())
    finally:
        conn.close()
    assert {it["subject"] for it in items} == {"math", "russian"} and len(items) == 4
    assert "математика и русский" in weekly_check.lead_for(5) and "биология" not in weekly_check.lead_for(5)
    for grade, candidates in challenge.CANDIDATES.items():
        assert "bio" not in [c[0] for c in candidates] and "eng" not in [c[0] for c in candidates], grade


def test_biology_in_site_lists_trial_and_icons(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    monkeypatch.setattr(theme, "THEME", "public")
    assert offer.school_subjects(5) == ["математика", "русский язык", "информатика", "английский язык", "биология", "география", "история", "литература", "обществознание"]
    row = next(r for r in offer.by_grades() if r["grade"] == 5)
    assert row["text"] == "математика, русский язык, информатика, английский язык, биология, география, история, литература и обществознание"
    assert all(("биология" in offer.school_subjects(g)) == (5 <= g <= 7) for g in range(3, 11))
    landing = next(r for r in offer.landing_rows() if 5 in r["grades"])
    assert landing["grades"] == [5, 6] and landing["text"] == row["text"]

    client.cookies.clear()
    welcome = client.get("/welcome").text
    assert "<b>5–6 классы</b> — математика, русский язык, информатика, английский язык, биология, география, история, литература и обществознание." in welcome
    picker = client.get("/try?grade=5").text
    assert 'href="/try?grade=5&amp;subject=bio&amp;n=0">Биология</a>' in picker
    trial = client.get("/try?grade=5&subject=bio&n=0")
    assert trial.status_code == 200 and 'u2-sub-ico bio' in trial.text and TOPICS[0] in trial.text

    assert "bio" in [s["id"] for s in try_pool.subjects(5)]
    assert all(("bio" in [s["id"] for s in try_pool.subjects(g)]) == (g < 8) for g in (6, 7, 8))
    pool = try_pool.pool(5, "bio")
    assert 0 < len(pool) <= try_pool.POOL_SIZE and len({i["id"] for i in pool}) == len(pool)
    for item in pool:
        task = junior.get_task(item["id"])
        assert task["choices"] and task["choices"] != [task["accept"][0]]
        assert try_pool.check(item, task["accept"][0]) and not try_pool.check(item, "___нет___")
        assert "Верно" not in task["prompt"] and "Пока не так" not in task["prompt"]

    from app.main import templates
    icon = str(templates.env.get_template("u2/_icons.html").module.subject_icon("bio"))
    assert 'u2-sub-ico bio' in icon and icon.count("<svg") == 1
    css_dir = Path(__file__).resolve().parents[1] / "app" / "static" / "css"
    for name in ("u2.css", "app.css"):
        assert ".u2-sub-ico.bio" in (css_dir / name).read_text()


def test_picture3_03_explanation_and_version():
    task = primary.get_task("picture3-03")
    assert task["accept"] == ["4"]
    assert task["explain"] == ("Всего 12 бусин. Разделим их поровну: 12 : 3 = 4, "
                               "значит, в каждом пакетике по 4 бусины.")
    assert config.VERSION == "1.6.51" and account.GALLERY_CONSENT_VERSION == "2026-10-30"
