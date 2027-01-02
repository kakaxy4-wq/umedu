"""Английский язык 8 класса на младшем пути (umedu 1.6.44)."""
import re
from datetime import date

from app import config, junior, theory
from app.db import connect
from test_app import client, sid_of  # noqa: F401
from test_primary import _child


SATURDAY = date(2026, 12, 5)


def _umedu(monkeypatch, today=SATURDAY):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    monkeypatch.setattr(config, "today", lambda: today)


def _login_child(client, login_name, password="kot-luna-27"):
    client.cookies.clear()
    r = client.post("/login", data={"username": login_name, "password": password}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r


def _sid(login_name):
    return connect().execute("SELECT id FROM users WHERE username = ?", (login_name,)).fetchone()[0]


def _main_subjects(day):
    return [g["subject"] for g in day["groups"]]


def _csrf(page):
    return re.search(r'name="csrf" content="([^"]+)"', page).group(1)


def test_grade8_english_subject_topics_and_theory(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    assert [s["id"] for s in junior.subjects_for(8)] == ["math", "geom", "phys", "chem", "russian", "inf", "eng"]
    assert [s["id"] for s in junior.subjects_for(5)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert [s["id"] for s in junior.subjects_for(6)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert [s["id"] for s in junior.subjects_for(7)] == ["math", "phys", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]

    eng8 = junior.tasks_for(8, "eng")
    assert len(eng8) == 24
    topics = list(dict.fromkeys(t["topic"] for t in eng8))
    assert topics == [
        "Past Perfect",
        "Страдательный залог (Passive Voice)",
        "Косвенная речь (Reported Speech)",
        "Условные предложения второго типа (Second Conditional)",
    ]
    topics5 = list(dict.fromkeys(t["topic"] for t in junior.tasks_for(5, "eng")))
    topics6 = list(dict.fromkeys(t["topic"] for t in junior.tasks_for(6, "eng")))
    topics7 = list(dict.fromkeys(t["topic"] for t in junior.tasks_for(7, "eng")))
    assert not set(topics) & set(topics5)
    assert not set(topics) & set(topics6)
    assert not set(topics) & set(topics7)

    for topic in topics:
        block = [t for t in eng8 if t["topic"] == topic]
        assert len(block) == 6
        assert {t["grade"] for t in block} == {8}
        assert {t["subject"] for t in block} == {"eng"}
        assert all(t.get("hint") for t in block)
        assert all(t.get("explain") for t in block)
        assert all(t["prompt"] for t in block)
        # подсказка направляет к правилу, но не называет ответ
        for t in block:
            hint = (t.get("hint") or "").lower()
            for ans in t["accept"]:
                assert ans.lower() not in hint, (t["id"], ans, t["hint"])

    keys = junior.topic_keys(8, "eng")
    for n, topic in enumerate(topics, 1):
        assert keys[topic] == n
        item = theory.get("jr-eng-8", n)
        assert item is not None
        assert item["status"] == "verified"
        assert item["topic"] == topic

    _child(client, 8, "eng8th", "Таня")
    with connect() as conn:
        conn.execute("UPDATE users SET subjects='junior' WHERE username='eng8th'")
    _login_child(client, "eng8th")
    for n in range(1, 5):
        r = client.get("/u2/learn/jr-eng-8/%s" % n)
        assert r.status_code == 200, (n, r.status_code)
        assert "Разобраться" in r.text


def test_grade8_english_lessons_pages_and_answers(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 8, "eng8a", "Аня")
    with connect() as conn:
        conn.execute("UPDATE users SET subjects='junior' WHERE username='eng8a'")

    _login_child(client, "eng8a")
    lessons = client.get("/u2/subjects")
    assert lessons.status_code == 200
    assert "Английский язык" in lessons.text
    assert "Математика" in lessons.text
    assert "Русский язык" in lessons.text
    assert "Физика" in lessons.text
    assert "Геометрия" in lessons.text
    assert "Химия" in lessons.text
    assert "Информатика" in lessons.text

    page = client.get("/u2/p/eng")
    assert page.status_code == 200
    assert "Past Perfect" in page.text
    assert "Косвенная речь" in page.text

    task = next(t for t in junior.tasks_for(8, "eng") if t["choices"])
    task_page = client.get("/u2/p/eng/%s" % task["id"])
    assert task_page.status_code == 200

    csrf = _csrf(client.get("/u2/today").text)
    bad = client.post("/u2/p/eng/%s" % task["id"], data={"answer": "___нет___", "csrf": csrf})
    assert bad.status_code == 200
    assert "Почти" in bad.text or "Не совсем" in bad.text or "Ответ" in bad.text

    ok = client.post("/u2/p/eng/%s" % task["id"], data={"answer": task["accept"][0], "csrf": csrf})
    assert ok.status_code == 200
    assert "Верно" in ok.text

    # проверка через модуль: верный и неверный для всех заданий 8 класса
    for t in junior.tasks_for(8, "eng"):
        assert junior.check(t, t["accept"][0]), t["id"]
        for alt in t["accept"][1:]:
            assert junior.check(t, alt), (t["id"], alt)
        assert not junior.check(t, "___нет___"), t["id"]


def test_grade8_day_plan_contains_eng_and_old_subjects_even_for_old_saved_plan(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 8, "old8", "Коля")
    with connect() as conn:
        conn.execute("UPDATE users SET subjects='junior' WHERE username='old8'")
    sid = _sid("old8")
    day = config.today().isoformat()
    math = next(t for t in junior.tasks_for(8, "math"))
    geom = next(t for t in junior.tasks_for(8, "geom"))
    phys = next(t for t in junior.tasks_for(8, "phys"))
    chem = next(t for t in junior.tasks_for(8, "chem"))
    rus = next(t for t in junior.tasks_for(8, "russian"))
    inf = next(t for t in junior.tasks_for(8, "inf"))
    conn = connect()
    with conn:
        for slot, task in enumerate([math, geom, phys, chem, rus, inf]):
            conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, ?, ?)",
                         (sid, day, slot, task["id"]))
        plan = junior.today_plan(conn, sid, 8, extra=junior.day_extra(conn, sid, grade=8))

    assert "eng" in _main_subjects(plan)
    assert set(_main_subjects(plan)) == {"math", "geom", "phys", "chem", "russian", "inf", "eng"}
    ids = [it["id"] for it in plan["recommended"] if it["kind"] == "task"]
    assert any(junior.get_task(i)["subject"] == "eng" for i in ids)
    for old in [math, geom, phys, chem, rus, inf]:
        assert old["id"] in ids

    # повторный вызов не дублирует
    with connect() as conn:
        plan2 = junior.today_plan(conn, sid, 8, extra=junior.day_extra(conn, sid, grade=8))
    eng_ids = [it["id"] for it in plan2["recommended"] if it["kind"] == "task" and it["subject"] == "eng"]
    assert len(eng_ids) == 1


def test_parent_sees_english_in_grade8_label(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 8, "engp8", "Петя")
    with connect() as conn:
        conn.execute("UPDATE users SET subjects='junior' WHERE username='engp8'")
    conn = connect()
    sid = conn.execute("SELECT id FROM users WHERE username='engp8'").fetchone()[0]
    card = client.get("/family/child/%d" % sid).text
    assert "Математика, геометрия, физика, химия, русский, информатика и английский, без ОГЭ и ЕГЭ. Каждый день короткие задания и шаг «Разобраться»." in card


def test_weekly_check_excludes_eng_and_keeps_grade8_count(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 8, "engwc8", "Вася")
    with connect() as conn:
        conn.execute("UPDATE users SET subjects='junior' WHERE username='engwc8'")
    sid = _sid("engwc8")
    from app import weekly_check

    conn = connect()
    try:
        st = dict(conn.execute("SELECT * FROM users WHERE id = ?", (sid,)).fetchone())
        subjects = [s["id"] for s in weekly_check._subjects(8)]
        assert subjects == ["math", "geom", "phys", "chem", "russian", "inf"]
        items = weekly_check.pick_items(conn, sid, st, config.today())
    finally:
        conn.close()
    assert items
    assert {it["subject"] for it in items} == {"math", "geom", "phys", "chem", "russian", "inf"}
    assert len(items) == 6  # 6 предметов * 1 задание, как раньше


def test_je7md_02_fixed_and_no_other_ambiguous_choices():
    # фикс из задачи: "have to" заменён на заведомо неверный "must to" / "should to"
    t = next(x for x in junior.tasks_for(7, "eng") if x["id"] == "je7md-02")
    assert t["accept"] == ["should"]
    assert t["choices"] == ["should", "must to", "should to"]
    assert "have to" not in t["choices"]
    assert "should to" in t["choices"]


def test_review_fixes_no_ambiguous_choices_or_missing_accepts():
    # 1.6.44 ревью: спорные отвлечения заменены на заведомо неверные
    t = next(x for x in junior.tasks_for(7, "eng") if x["id"] == "je7pp-01")
    assert t["accept"] == ["have done"]
    assert t["choices"] == ["have done", "have did", "do"]
    assert "did" not in t["choices"]

    t = next(x for x in junior.tasks_for(7, "eng") if x["id"] == "je7pp-04")
    assert t["accept"] == ["has lost"]
    assert t["choices"] == ["has lost", "have lost", "loses"]
    assert "lost" not in t["choices"]

    t = next(x for x in junior.tasks_for(7, "eng") if x["id"] == "je7md-01")
    assert t["accept"] == ["must"]
    assert t["choices"] == ["must", "should to", "may"]
    assert "should" not in t["choices"]

    t = next(x for x in junior.tasks_for(7, "eng") if x["id"] == "je7pc-01")
    assert t["accept"] == ["was cooking"]
    assert t["choices"] == ["was cooking", "was cook", "were cooking"]
    assert "cooked" not in t["choices"]

    t = next(x for x in junior.tasks_for(7, "eng") if x["id"] == "je7pc-02")
    assert t["accept"] == ["were watching"]
    assert t["choices"] == ["were watching", "was watching", "were watch"]
    assert "watched" not in t["choices"]

    t = next(x for x in junior.tasks_for(7, "eng") if x["id"] == "je7fc-01")
    assert t["accept"] == ["will stay"]
    assert t["choices"] == ["will stay", "stayed", "will staying"]
    assert "stay" not in t["choices"]

    t = next(x for x in junior.tasks_for(8, "eng") if x["id"] == "je8pv-06")
    assert t["accept"] == ["Was this museum opened in 2005?"]
    assert t["choices"] == [
        "Was this museum opened in 2005?",
        "Did this museum opened in 2005?",
        "Were this museum opened in 2005?",
    ]
    assert "Was this museum open in 2005?" not in t["choices"]

    # backshift-опциональность в косвенной речи: без сдвига — не ловушка
    t = next(x for x in junior.tasks_for(8, "eng") if x["id"] == "je8rs-01")
    assert "He said that he is tired." not in t["choices"]
    t = next(x for x in junior.tasks_for(8, "eng") if x["id"] == "je8rs-02")
    assert "She said that she likes this song." not in t["choices"]
    t = next(x for x in junior.tasks_for(8, "eng") if x["id"] == "je8rs-04")
    assert "Tom said that he can swim." not in t["choices"]
    t = next(x for x in junior.tasks_for(8, "eng") if x["id"] == "je8rs-05")
    assert "She said that she will call me." not in t["choices"]

    # je8rs-03 (ввод): допустим вариант с сохранением "we"
    t = next(x for x in junior.tasks_for(8, "eng") if x["id"] == "je8rs-03")
    assert "He said that we were busy." in t["accept"]
    assert "He said we were busy." in t["accept"]
    assert "He said that they were busy." in t["accept"]
