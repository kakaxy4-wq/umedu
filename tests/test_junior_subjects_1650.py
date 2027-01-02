"""Предметы 5–7 классов в банке, кабинете ученика и плане дня."""
import re
from collections import Counter
from datetime import timedelta
from html import unescape

import pytest

from app import challenge, config, junior, learn_aid, offer, school_assign, theory, try_pool, weak_topics, weekly_check
from app.db import connect
from test_app import _fam_csrf, client  # noqa: F401
from test_junior_bio5_1649 import SATURDAY, _csrf, _login_child, _sid, _student, _umedu
from test_primary import _child
from test_school_assignments import _make_teacher, _teacher_add_student

COURSES = [
    (5, "geo", 3), (6, "geo", 3), (7, "geo", 3),
    (5, "inf", 3), (6, "inf", 2), (7, "inf", 2),
    (6, "bio", 4), (7, "bio", 4),
]


@pytest.mark.parametrize("grade,subject,topic_count", COURSES)
def test_course_from_student_and_trial_pages(client, monkeypatch, grade, subject, topic_count):
    _umedu(monkeypatch)
    _child(client, grade, "course", "Лида")
    _login_child(client, "course")
    page = client.get(f"/u2/p/{subject}")
    title = junior.SUBJECT_BY_ID[subject]["title"]
    assert page.status_code == 200 and f'u2-sub-ico {subject}' in page.text
    assert title in client.get("/u2/subjects").text and title.lower() in offer.school_subjects(grade)
    groups = page.context["view"]["groups"]
    assert len(groups) == topic_count and page.context["view"]["total"] == topic_count * 6
    topics = [g["topic"] for g in groups]
    assert next(item["topics"] for item in school_assign.catalog(grade) if item["id"] == subject) == topics
    trial = try_pool.pool(grade, subject)
    assert trial and all(junior.get_task(it["id"])["topic"] in topics for it in trial)
    assert f'u2-sub-ico {subject}' in client.get(f"/try?grade={grade}&subject={subject}&n=0").text

    positions = Counter()
    for key, group in enumerate(groups, 1):
        assert group["total"] == 6 and group["done"] == 0 and group["has_theory"]
        lesson = theory.get(f"jr-{subject}-{grade}", key)
        assert lesson["topic"] == group["topic"] and lesson["status"] == "verified"
        assert lesson["topic"] in client.get(group["theory"]["href"]).text
        assert 'Входная проверка' in client.get(f"/u2/entry/{subject}/{key}").text
        for public in group["tasks"]:
            task = junior.get_task(public["id"])
            assert (task["subject"], task["grade"], task["topic"]) == (subject, grade, group["topic"])
            assert task["hint"] and task["explain"] and task["hint"] != task["explain"]
            assert learn_aid.school_hint_texts(junior, task)[1] == task["hint"]
            assert all(junior.check(task, a) for a in task["accept"])
            assert not junior.check(task, "") and not junior.check(task, "___нет___")
            if task["choices"]:
                html = client.get(f'/u2/p/{subject}/{task["id"]}').text
                choices = [unescape(v) for v in re.findall(r'<button class="jr-choice" name="answer" value="([^"]+)">', html)]
                assert choices == task["choices"] and len(choices) == 4
                correct = [i for i, c in enumerate(choices, 1) if junior.check(task, c)]
                assert len(correct) == 1
                positions.update(correct)
    assert set(positions) == {1, 2, 3, 4}
    assert max(positions.values()) - min(positions.values()) <= 1


@pytest.mark.parametrize("grade,core", [
    (5, {"math", "russian", "eng", "bio"}), (6, {"math", "russian", "eng"}),
    (7, {"math", "phys", "russian", "eng"}),
])
def test_rotation_and_weekly_subjects(grade, core):
    days = [{s["id"] for s in junior.day_subjects(grade, SATURDAY + timedelta(days=n))} for n in range(30)]
    assert all(len(subjects) == 5 and core <= subjects for subjects in days)
    all_subjects = core | {"bio", "geo", "inf", "hist", "lit", "soc"}
    assert set.union(*days) == all_subjects
    counts = Counter(subj for subjects in days for subj in subjects - core)
    assert len(set(counts.values())) == 1
    old = ["math", "phys", "russian"] if grade == 7 else ["math", "russian"]
    assert [s["id"] for s in weekly_check._subjects(grade)] == old
    assert {subj for subj, _, _ in challenge.CANDIDATES[grade]} == set(old)


@pytest.mark.parametrize("grade,subject", [(5, "inf"), (6, "geo"), (7, "bio")])
def test_focus_practice_and_review(client, monkeypatch, grade, subject):
    _umedu(monkeypatch)
    _child(client, grade, "focus", "Лена")
    sid = _sid("focus")
    topics = list(junior.topic_keys(grade, subject))
    url = f"/family/child/{sid}"
    card = client.get(url).text
    response = client.post(url + "/topic", data={"subject": subject, "topic": topics[-1], "csrf": _fam_csrf(card)})
    assert response.status_code == 200 and "Выбрано: " + topics[-1] in response.text
    _login_child(client, "focus")
    today = client.get("/u2/today").text
    assert "Выбрано: " + topics[-1] in today
    csrf = _csrf(today)
    data = {"csrf": csrf, "subject": subject, "topic": topics[1], "practice": "1"}
    assert client.post("/u2/today/focus", data={**data, "topic": "Чужая тема"}).status_code == 400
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
        assert plan["goal"] == 5


def test_new_formats_are_part_of_their_topics():
    tasks = [t for grade, subject, _ in COURSES for t in junior.tasks_for(grade, subject) if t.get("format")]
    assert Counter(t["format"] for t in tasks) == {"match": 1, "picture": 1, "odd": 1}
    picture = next(t for t in tasks if t["format"] == "picture")
    assert junior.figure_ok(picture["figure"])

@pytest.mark.parametrize("role,grade,subject", [("parent", 6, "geo"), ("teacher", 7, "inf")])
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
    assert topic in page.text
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


def test_reopening_saved_plan_preserves_extra_slots(client, monkeypatch):
    _umedu(monkeypatch)
    _child(client, 7, "saved", "Аня")
    sid = _sid("saved")
    math = junior.tasks_for(7, "math")
    old = [math[0], *(junior.tasks_for(7, subject)[0] for subject in ("phys", "russian", "eng")), *math[1:4]]
    with connect() as db:
        db.executemany("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, ?, ?)",
                       [(sid, SATURDAY.isoformat(), i, t["id"]) for i, t in enumerate(old)])
        day = junior.today_plan(db, sid, 7)
        reopened = junior.today_plan(db, sid, 7)
        assert reopened == day and day["goal"] == 5
        assert [it["id"] for it in day["extra_items"] if it["kind"] == "task"] == [t["id"] for t in math[1:4]]
        assert junior.day_extra(db, sid, grade=7) == 3
        assert [r[0] for r in db.execute("SELECT task_id FROM primary_day WHERE student_id=? ORDER BY slot",
                                         (sid,))][:len(old)] == [t["id"] for t in old]
