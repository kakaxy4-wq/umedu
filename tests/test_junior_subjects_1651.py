"""История, литература и обществознание 5–7 классов: банк, кабинет ученика, план дня и форматы (1.6.51)."""
import re
from collections import Counter
from datetime import timedelta
from html import unescape
from pathlib import Path

import pytest

from app import config, junior, learn_aid, offer, school_assign, theory, try_pool, weak_topics, weekly_check
from app.db import connect
from test_app import _fam_csrf, client  # noqa: F401
from test_junior_bio5_1649 import SATURDAY, _csrf, _login_child, _sid, _student, _umedu
from test_primary import _child
from test_school_assignments import _make_teacher, _teacher_add_student

NEW = ("hist", "lit", "soc")
COURSES = [(grade, subject) for grade in (5, 6, 7) for subject in NEW]
FORMATS = {"hist": {5: ["picture"], 6: ["match"], 7: ["odd", "picture"]},
           "lit": {5: ["match", "picture"], 6: ["odd"], 7: ["picture"]},
           "soc": {5: ["odd"], 6: ["picture"], 7: ["match"]}}
LABEL = {"match": "Соедини пары", "odd": "Найди лишнее", "picture": "Задание по картинке"}


@pytest.mark.parametrize("grade,subject", COURSES)
def test_course_from_student_and_trial_pages(client, monkeypatch, grade, subject):
    _umedu(monkeypatch)
    _child(client, grade, "course", "Лида")
    _login_child(client, "course")
    title = junior.SUBJECT_BY_ID[subject]["title"]
    page = client.get(f"/u2/p/{subject}")
    assert page.status_code == 200 and f'u2-sub-ico {subject}' in page.text
    assert title in client.get("/u2/subjects").text and title.lower() in offer.school_subjects(grade)
    groups = page.context["view"]["groups"]
    assert len(groups) == 2 and page.context["view"]["total"] == 12
    topics = [g["topic"] for g in groups]
    assert next(item["topics"] for item in school_assign.catalog(grade) if item["id"] == subject) == topics
    trial = try_pool.pool(grade, subject)
    assert trial and all(junior.get_task(it["id"])["topic"] in topics and not junior.get_task(it["id"]).get("format")
                         for it in trial)
    assert f'u2-sub-ico {subject}' in client.get(f"/try?grade={grade}&subject={subject}&n=0").text

    positions, formats = Counter(), []
    for key, group in enumerate(groups, 1):
        assert group["total"] == 6 and group["done"] == 0 and group["has_theory"]
        lesson = theory.get(f"jr-{subject}-{grade}", key)
        assert lesson["topic"] == group["topic"] and lesson["status"] == "verified"
        assert lesson["source"].startswith("Дополнительный вводный курс") if subject == "soc" else "ФОП ООО" in lesson["source"]
        assert lesson["topic"] in client.get(group["theory"]["href"]).text
        assert "Входная проверка" in client.get(f"/u2/entry/{subject}/{key}").text
        for public in group["tasks"]:
            task = junior.get_task(public["id"])
            assert (task["subject"], task["grade"], task["topic"]) == (subject, grade, group["topic"])
            assert task["hint"] and task["explain"] and task["hint"] != task["explain"]
            assert learn_aid.school_hint_texts(junior, task)[1] == task["hint"]
            assert all(junior.check(task, a) for a in task["accept"])
            assert not junior.check(task, "") and not junior.check(task, "___нет___")
            html = client.get(f'/u2/p/{subject}/{task["id"]}').text
            if task.get("format"):
                formats.append(task["format"])
                assert LABEL[task["format"]] in html
                if task["format"] == "picture":
                    assert task["figure"] in html and junior.figure_ok(task["figure"])
            if not task["choices"]:
                assert task["format"] == "match" and task["pairs"] and not task["accept"][0] in unescape(html)
                continue
            choices = [unescape(v) for v in re.findall(r'<button class="jr-choice" name="answer" value="([^"]+)">', html)]
            assert choices == task["choices"] and len(choices) == 4
            correct = [i for i, c in enumerate(choices, 1) if junior.check(task, c)]
            assert len(correct) == 1
            positions.update(correct)
    assert formats == FORMATS[subject][grade]
    assert sum(positions.values()) == (12 if "match" not in formats else 11)
    assert set(positions) == {1, 2, 3, 4}
    assert max(positions.values()) - min(positions.values()) <= 1


def test_all_three_formats_are_used_in_the_new_courses():
    tasks = [t for grade, subject in COURSES for t in junior.tasks_for(grade, subject) if t.get("format")]
    assert Counter(t["format"] for t in tasks) == {"match": 3, "picture": 5, "odd": 3}
    assert Counter((t["subject"], t["grade"]) for t in tasks) == Counter({(s, g): len(f) for g, s in COURSES
                                                                         for f in [FORMATS[s][g]]})
    for task in tasks:
        assert task["topic"] in junior.topic_keys(task["grade"], task["subject"])
        assert task not in try_pool.pool(task["grade"], task["subject"])
        if task["format"] == "match":
            assert len(task["accept"][0]) <= 200      # попытка хранит ответ целиком, иначе выбранные пары не восстановятся
        if task["format"] == "picture":
            assert task["choices"] and junior.figure_ok(task["figure"])
            assert "Лента времени" in task["figure"] or "Схема" in task["figure"]


@pytest.mark.parametrize("grade,core", [
    (5, {"math", "russian", "eng", "bio"}), (6, {"math", "russian", "eng"}), (7, {"math", "phys", "russian", "eng"}),
])
def test_rotation_gives_all_new_subjects_in_a_week(grade, core):
    for start in (SATURDAY, SATURDAY + timedelta(days=17)):
        days = [{s["id"] for s in junior.day_subjects(grade, start + timedelta(days=n))} for n in range(6)]
        assert all(len(subjects) == 5 and core <= subjects for subjects in days)
        assert set.union(*days) == core | {"bio", "geo", "inf", *NEW}
    counts = Counter(s["id"] for n in range(30) for s in junior.day_subjects(grade, SATURDAY + timedelta(days=n))
                     if s["id"] in NEW)
    assert len(set(counts.values())) == 1 and all(counts.values())
    line = junior.plan_subjects_line(grade)
    assert all(junior.SUBJECT_BY_ID[s]["title"].lower() in line for s in NEW) and "чередуются по дням" in line
    assert [s["id"] for s in weekly_check._subjects(grade)] == (["math", "phys", "russian"] if grade == 7 else ["math", "russian"])


def test_new_subjects_reach_the_day_plan_within_a_week(client, monkeypatch):
    _umedu(monkeypatch)
    _child(client, 7, "week", "Глеб")
    sid = _sid("week")
    _login_child(client, "week")
    seen = set()
    for n in range(6):
        monkeypatch.setattr(config, "today", lambda n=n: SATURDAY + timedelta(days=n))
        with connect() as db:
            plan = junior.today_plan(db, sid, 7, extra=junior.day_extra(db, sid, grade=7))
        assert plan["goal"] == 5 and plan["extra_groups"] == []
        seen |= {it["subject"] for it in plan["recommended"] if it["kind"] == "task"}
    assert set(NEW) <= seen
    me = client.get("/u2/me").text
    assert "история, литература и обществознание чередуются по дням" in me


@pytest.mark.parametrize("grade,subject", [(5, "lit"), (6, "soc"), (7, "hist")])
def test_focus_practice_and_review(client, monkeypatch, grade, subject):
    _umedu(monkeypatch)
    _child(client, grade, "focus", "Лена")
    sid = _sid("focus")
    topics = list(junior.topic_keys(grade, subject))
    url = f"/family/child/{sid}"
    card = client.get(url).text
    assert junior.SUBJECT_BY_ID[subject]["title"] in card
    response = client.post(url + "/topic", data={"subject": subject, "topic": topics[-1], "csrf": _fam_csrf(card)})
    assert response.status_code == 200 and "Выбрано: " + topics[-1] in response.text
    _login_child(client, "focus")
    today = client.get("/u2/today").text
    assert "Выбрано: " + topics[-1] in today
    csrf = _csrf(today)
    data = {"csrf": csrf, "subject": subject, "topic": topics[1], "practice": "1"}
    assert client.post("/u2/today/focus", data={**data, "topic": "Чужая тема"}).status_code == 400
    assert client.post("/u2/today/focus", data={**data, "subject": "math"}).status_code == 404
    page = client.post("/u2/today/focus", data=data)
    assert page.status_code == 200
    task = junior.get_task(page.url.path.rsplit("/", 1)[-1])
    assert task["topic"] == topics[1] and task["subject"] == subject
    for _ in range(2):
        client.post(page.url.path, data={"csrf": csrf, "answer": "не знаю"})
    tomorrow = SATURDAY + timedelta(days=1)
    monkeypatch.setattr(config, "today", lambda: tomorrow)
    with connect() as db:
        weak = weak_topics.view(db, _student(sid))["topics"]
        assert any(it["subject"] == subject and it["topic"] == topics[1] and it["waiting"] == 1 for it in weak)
        plan = junior.today_plan(db, sid, grade)
        assert any(it["id"] == task["id"] and it["why"] == "повтори" for it in plan["recommended"])


@pytest.mark.parametrize("grade,subject,first", [(7, "hist", "geo"), (7, "hist", "hist"), (5, "soc", "geo")])
def test_saved_day_plans_keep_their_tasks(client, monkeypatch, grade, subject, first):
    """План, сохранённый до 1.6.51, не перестраивается: чередующийся предмет дня остаётся, новый не добавляется."""
    _umedu(monkeypatch, today=SATURDAY + timedelta(days=3 if first == subject else 0))
    _child(client, grade, "saved", "Аня")
    sid = _sid("saved")
    core = [s["id"] for s in junior.day_split(grade)[0]]
    old = [junior.tasks_for(grade, s)[0] for s in [*core, first]]
    with connect() as db:
        db.executemany("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, ?, ?)",
                       [(sid, config.today().isoformat(), i, t["id"]) for i, t in enumerate(old)])
        day = junior.today_plan(db, sid, grade, extra=junior.day_extra(db, sid, grade=grade))
        reopened = junior.today_plan(db, sid, grade)
    assert reopened == day and day["goal"] == 5 and day["extra_groups"] == []
    assert [it["id"] for it in day["recommended"] if it["kind"] == "task"] == [t["id"] for t in old]


@pytest.mark.parametrize("role,grade,subject", [("parent", 6, "hist"), ("teacher", 7, "lit")])
def test_assigned_topic_opens_in_student_plan(client, monkeypatch, role, grade, subject):
    _umedu(monkeypatch)
    topic = list(junior.topic_keys(grade, subject))[-1]
    form = {"subject": subject, "topic": topic, "due_day": SATURDAY.isoformat(), "note": ""}
    if role == "parent":
        _child(client, grade, "assigned", "Маша")
        sid = _sid("assigned")
        page = client.get(f"/family/child/{sid}")
        form["csrf"] = _fam_csrf(page.text)
        url = f"/family/child/{sid}/assignments"
        password = "kot-luna-27"
    else:
        csrf = _make_teacher(client)
        sid = _teacher_add_student(client, csrf, "Маша", "assigned", grade)
        url = "/teacher/assignments"
        page = client.get(url)
        form.update(csrf=_csrf(page.text), target=f"student:{sid}")
        password = "child-pass-1"
    assert junior.SUBJECT_BY_ID[subject]["title"] in page.text
    assert client.post(url, data=form, follow_redirects=False).status_code == 303
    _login_child(client, "assigned", password)
    with connect() as db:
        aid = db.execute("SELECT id FROM school_assignment WHERE student_id=?", (sid,)).fetchone()[0]
    day = client.get("/u2/today").text
    assert f'href="/u2/assign/{aid}"' in day
    task_page = client.get(f"/u2/assign/{aid}")
    task = junior.get_task(task_page.url.path.rsplit("/", 1)[-1])
    assert (task["subject"], task["grade"], task["topic"]) == (subject, grade, topic)
    result = client.post(task_page.url.path, data={"csrf": _csrf(day), "answer": task["accept"][0]})
    assert result.context["res"]["ok"]


def test_site_lists_icons_and_version(client, monkeypatch):
    _umedu(monkeypatch)
    names = [junior.SUBJECT_BY_ID[s]["title"].lower() for s in NEW]
    assert offer.school_subjects(5)[-3:] == names and offer.school_subjects(7)[-3:] == names
    row = next(r for r in offer.by_grades() if r["grade"] == 5)
    assert row["text"].endswith(", ".join(names[:2]) + " и " + names[2])
    assert next(r for r in offer.landing_rows() if 5 in r["grades"])["grades"] == [5, 6]
    _child(client, 6, "lead", "Ученик")
    parent = client.get(f"/family/child/{_sid('lead')}").text
    assert "Математика, русский, информатика, английский, биология, география, история, литература и обществознание" in parent
    assert ", ".join(names[:2]) + " и " + names[2] in parent
    from app.main import templates
    icons = templates.env.get_template("u2/_icons.html").module
    for subject in NEW:
        icon = str(icons.subject_icon(subject))
        assert f'u2-sub-ico {subject}' in icon and icon.count("<svg") == 1
        assert icon != str(icons.subject_icon({"hist": "soc", "lit": "reading", "soc": "hist"}[subject]))
    assert 'u2-sub-ico reading' in str(icons.subject_icon("oge-lit-2026"))
    css_dir = Path(__file__).resolve().parents[1] / "app" / "static" / "css"
    for name in ("u2.css", "app.css"):
        css = (css_dir / name).read_text(encoding="utf-8")
        assert all(f".u2-sub-ico.{subject}" in css for subject in NEW)
    assert config.VERSION == "1.6.51"
