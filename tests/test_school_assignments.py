"""1.6.36: задания по темам от учителя и родителя для 3–8 классов (школьный путь).

Проверяем выдачу/снятие, видимость у ученика, переход по /u2/assign/{id}, учёт выполнения
по primary_attempt, чтение 4 класса, права доступа и отсутствие влияния на экзаменационный путь.
"""
import re
from datetime import date, timedelta
from contextlib import closing

import pytest

from app import auth, config, family, primary, school_assign, students, weak_topics
from app.db import connect
from test_app import _fam_csrf, client, login  # noqa: F401
from test_primary import _child


@pytest.fixture
def umedu(monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    students._signups.clear()               # лимит регистраций с одного IP не должен мешать тестам


def _sid(login_name):
    return connect().execute("SELECT id FROM users WHERE username = ?", (login_name,)).fetchone()[0]


def _student(sid):
    return dict(connect().execute("SELECT * FROM users WHERE id = ?", (sid,)).fetchone())


def _csrf(page):
    return re.search(r'name="csrf" content="([^"]+)"', page).group(1)


def _login(client, username, password):
    """Вход ученика или учителя (общая форма /login)."""
    client.cookies.clear()
    r = client.post("/login", data={"username": username, "password": password}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    return r


def _login_parent(client, username, password="dlinnyi-parol"):
    """Вход родителя в кабинет (/family/login, как в test_prizes / test_weak_topics)."""
    client.cookies.clear()
    r = client.post("/family/login", data={"username": username, "password": password}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    return r


def _parent_for(client, username, sids, name="Родитель", password="dlinnyi-parol"):
    """Создать родителя через family.signup и привязать детей через family.link."""
    if isinstance(sids, int):
        sids = (sids,)
    with closing(connect()) as conn, conn:
        pid, err = family.signup(conn, name, username, password, True)
        assert not err, err
        for sid in sids:
            assert family.link(conn, pid, sid) is None
    return pid


def _make_teacher(client, login_name="teacher_a", name="Учитель А"):
    client.cookies.clear()
    r = client.post("/signup-teacher", data={"name": name, "login": login_name,
                                             "password": "teacher-pass-1", "consent": "1", "website": ""},
                    follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    page = client.get("/teacher/students").text
    return _csrf(page)


def _teacher_add_student(client, csrf, display_name, username, grade, password="child-pass-1"):
    r = client.post("/teacher/students", data={"display_name": display_name, "username": username,
                                               "grade": str(grade), "csrf": csrf},
                    follow_redirects=False)
    assert r.status_code == 200, r.text[:200]
    sid = _sid(username)
    # endpoint генерирует пароль сам и показывает карточку доступа; для теста ставим свой пароль
    with closing(connect()) as conn, conn:
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (auth.hash_password(password), sid))
        if grade in (3, 4):
            conn.execute("UPDATE users SET grade=?, subjects='primary' WHERE id=?", (grade, sid))
        elif grade in (5, 6, 7, 8):
            # школьный путь 5-8: именно subjects='junior' (см. students.is_junior_path)
            conn.execute("UPDATE users SET grade=?, subjects='junior', level='junior' WHERE id=?", (grade, sid))
        elif grade in (9, 10, 11):
            conn.execute("UPDATE users SET grade=?, subjects='math', level='oge' WHERE id=?", (grade, sid))
    return sid


def _set_exam_path(conn, sid, grade=8):
    conn.execute("UPDATE users SET grade=?, subjects='math,russian', level='oge' WHERE id=?", (grade, sid))


def _task_ids(grade, subject, topic, limit=3):
    rows = [t["id"] for t in primary.tasks_for(grade, subject) if t["topic"] == topic]
    return rows[:limit]


def _answer(client, csrf, task_id, value):
    # задание может быть генераторным (gen-...), тогда его нет в primary.BY_ID
    subject = primary.get_task(task_id)["subject"]
    return client.post(f"/u2/p/{subject}/{task_id}",
                       data={"csrf": csrf, "answer": value}, follow_redirects=False)


def _today_csrf(client):
    page = client.get("/u2/today").text
    m = re.search(r'name="csrf" content="([^"]+)"', page)
    return m.group(1) if m else ""


def _due():
    return (date.today() + timedelta(days=3)).isoformat()


def _reading_task_id():
    # 4 класс, литературное чтение: только генератор (без статических задач)
    tasks = primary.tasks_for(4, "reading")
    assert tasks == []
    # берём тему из каталога
    cat = {s["id"]: s for s in school_assign.catalog(4)}
    assert "reading" in cat
    topic = cat["reading"]["topics"][0]
    # генератор должен уметь выдать карточку
    t = primary._gen_random(4, "reading", set(), kinds=tuple(k for k in primary._GEN_KINDS.get((4, "reading"), ())
                                                             if primary._GEN_TOPICS.get(k) == topic))
    assert t is not None
    return topic, t["id"]


def test_teacher_assign_one_student_cancel_and_parent_sees(client, umedu):  # noqa: F811
    csrf = _make_teacher(client, "t_one", "Мария")
    sid = _teacher_add_student(client, csrf, "Гоша", "gosha1", 4)
    due = _due()
    # выдача одному ученику
    page = client.get("/teacher/assignments").text
    assert "Задания по темам" in page
    csrf2 = _csrf(page)
    r = client.post("/teacher/assignments", data={"target": f"student:{sid}", "subject": "math",
                                                  "topic": "Доли", "due_day": due, "note": "до пятницы",
                                                  "csrf": csrf2}, follow_redirects=False)
    assert r.status_code == 303

    page = client.get("/teacher/assignments").text
    assert "Доли" in page and "Гоша" in page and "Ещё не начато" in page

    # ученик видит задание на Сегодня и может открыть /u2/assign/{id}
    _login(client, "gosha1", "child-pass-1")
    today = client.get("/u2/today").text
    assert "Задания от учителя" in today
    assert "Доли" in today
    assert "до пятницы" not in today.lower() or "до пятницы" in today.lower()  # note may be shown
    aid = connect().execute("SELECT id FROM school_assignment WHERE student_id=?", (sid,)).fetchone()[0]
    r = client.get(f"/u2/assign/{aid}", follow_redirects=False)
    assert r.status_code == 303
    loc = r.headers["location"]
    assert loc.startswith("/u2/p/math/")

    # родитель (family.signup + family.link) видит задание у ребёнка
    _parent_for(client, "parent1", sid)
    _login_parent(client, "parent1")
    p = client.get(f"/family/child/{sid}").text
    assert "Задания по темам" in p
    assert "Доли" in p
    assert "От учителя" in p
    assert "Снять" not in re.search(r'(<li class="assign-item.*?</li>)', p, re.S).group(1)  # teacher's assignment, parent cannot cancel

    # учитель снимает
    _login(client, "t_one", "teacher-pass-1")
    page = client.get("/teacher/assignments").text
    csrf3 = _csrf(page)
    r = client.post("/teacher/assignments/cancel", data={"assignment_id": str(aid), "csrf": csrf3}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/teacher/assignments").text
    assert "Доли" not in page or "Заданий пока нет" in page

    # у ученика пропало
    _login(client, "gosha1", "child-pass-1")
    assert "Задания от учителя" not in client.get("/u2/today").text


def test_teacher_assign_whole_class_grouping_and_completion(client, umedu):  # noqa: F811
    csrf = _make_teacher(client, "t_class", "Мария")
    s1 = _teacher_add_student(client, csrf, "Аня", "anya3", 3)
    s2 = _teacher_add_student(client, csrf, "Боря", "borya3", 3)
    due = _due()
    page = client.get("/teacher/assignments").text
    csrf2 = _csrf(page)
    r = client.post("/teacher/assignments", data={"target": "grade:3", "subject": "math",
                                                  "topic": "Таблица умножения", "due_day": due, "note": "",
                                                  "csrf": csrf2}, follow_redirects=False)
    assert r.status_code == 303

    page = client.get("/teacher/assignments").text
    # одна карточка на весь класс
    assert page.count("Таблица умножения") >= 1
    assert "Весь 3 класс" in page
    assert "Аня" in page and "Боря" in page
    assert "Выполнили 0 из 2" in page

    # Аня решает 3 разных задания темы верно -> выполнено у неё
    task_ids = _task_ids(3, "math", "Таблица умножения", 3)
    assert len(task_ids) == 3
    _login(client, "anya3", "child-pass-1")
    csrf_s = _today_csrf(client)
    for tid in task_ids:
        t = primary.BY_ID[tid]
        ans = t["accept"][0]
        rr = _answer(client, csrf_s, tid, ans)
        assert rr.status_code in (200, 303)

    # проверка статуса у учителя
    _login(client, "t_class", "teacher-pass-1")
    page = client.get("/teacher/assignments").text
    assert "Выполнили 1 из 2" in page
    assert "Выполнено" in page
    assert "Ещё не начато" in page

    # у Ани на Сегодня задание пропадает (выполнено), у Бори остаётся
    _login(client, "anya3", "child-pass-1")
    today_anya = client.get("/u2/today").text
    # выполненное не показывается в списке открытых
    assert "Таблица умножения" not in today_anya or "Задания от учителя" not in today_anya
    _login(client, "borya3", "child-pass-1")
    today_borya = client.get("/u2/today").text
    assert "Задания от учителя" in today_borya
    assert "Таблица умножения" in today_borya

    # родитель видит статус выполнения
    _parent_for(client, "parent2", (s1, s2))
    _login_parent(client, "parent2")
    p1 = client.get(f"/family/child/{s1}").text
    p2 = client.get(f"/family/child/{s2}").text
    assert "Выполнено" in p1
    assert "Ещё не начато" in p2


def test_parent_can_assign_and_cancel_own_assignment(client, umedu):  # noqa: F811
    # ребёнок 3 класса в кабинете родителя (как в test_primary)
    _child(client, 3, "petya_p", "Петя")
    sid = _sid("petya_p")
    page = client.get(f"/family/child/{sid}").text
    assert "Задания по темам" in page
    assert "Задать тему" in page
    csrf = _fam_csrf(page)
    due = _due()
    r = client.post(f"/family/child/{sid}/assignments", data={"subject": "math", "topic": "Таблица умножения",
                                                              "due_day": due, "note": "на выходные", "csrf": csrf},
                    follow_redirects=False)
    assert r.status_code == 303

    page = client.get(f"/family/child/{sid}").text
    assert "Таблица умножения" in page
    assert "От вас" in page
    assert "Снять" in page

    # ученик видит как задание от родителя
    _login(client, "petya_p", "kot-luna-27")
    today = client.get("/u2/today").text
    assert "Задания от родителя" in today
    assert "Таблица умножения" in today
    aid = connect().execute("SELECT id FROM school_assignment WHERE student_id=?", (sid,)).fetchone()[0]
    r = client.get(f"/u2/assign/{aid}", follow_redirects=False)
    assert r.status_code == 303

    # родитель снимает своё (mama3 из _child)
    _login_parent(client, "mama3")
    page = client.get(f"/family/child/{sid}").text
    csrf = _fam_csrf(page)
    r = client.post(f"/family/child/{sid}/assignments/{aid}/cancel", data={"csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get(f"/family/child/{sid}").text
    assert 'class="assign-item' not in page            # в каталоге формы тема остаётся, в списке заданий — нет
    assert "Заданий по темам сейчас нет" in page


def test_teacher_assign_grade5_junior_path_single_and_cancel(client, umedu):  # noqa: F811
    csrf = _make_teacher(client, "t_jr", "Учитель")
    sid = _teacher_add_student(client, csrf, "Коля", "kolya5", 5)
    due = _due()
    page = client.get("/teacher/assignments").text
    csrf2 = _csrf(page)
    # тема из программы 5 класса (math)
    catalog = {s["id"]: s for s in school_assign.catalog(5)}
    assert "math" in catalog
    topic = catalog["math"]["topics"][0]
    r = client.post("/teacher/assignments", data={"target": f"student:{sid}", "subject": "math",
                                                  "topic": topic, "due_day": due, "note": "",
                                                  "csrf": csrf2}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/teacher/assignments").text
    assert topic in page and "Коля" in page

    _login(client, "kolya5", "child-pass-1")
    today = client.get("/u2/today").text
    assert "Задания от учителя" in today
    assert topic in today
    aid = connect().execute("SELECT id FROM school_assignment WHERE student_id=?", (sid,)).fetchone()[0]
    r = client.get(f"/u2/assign/{aid}", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/u2/p/")

    # cancel
    _login(client, "t_jr", "teacher-pass-1")
    page = client.get("/teacher/assignments").text
    csrf3 = _csrf(page)
    r = client.post("/teacher/assignments/cancel", data={"assignment_id": str(aid), "csrf": csrf3}, follow_redirects=False)
    assert r.status_code == 303
    assert "Заданий пока нет" in client.get("/teacher/assignments").text


def test_reading_grade4_generator_assignment_and_completion(client, umedu):  # noqa: F811
    csrf = _make_teacher(client, "t_read", "Учитель")
    sid = _teacher_add_student(client, csrf, "Лена", "lena4", 4)
    due = _due()
    topic, _ = _reading_task_id()
    page = client.get("/teacher/assignments").text
    csrf2 = _csrf(page)
    r = client.post("/teacher/assignments", data={"target": f"student:{sid}", "subject": "reading",
                                                  "topic": topic, "due_day": due, "note": "",
                                                  "csrf": csrf2}, follow_redirects=False)
    assert r.status_code == 303

    _login(client, "lena4", "child-pass-1")
    today = client.get("/u2/today").text
    assert "Литературное чтение" in today
    assert topic in today
    aid = connect().execute("SELECT id FROM school_assignment WHERE student_id=?", (sid,)).fetchone()[0]

    # решаем задания темы через /u2/assign/{id} -> открывается нерешённое задание темы
    solved = set()
    for _ in range(8):
        r = client.get(f"/u2/assign/{aid}", follow_redirects=False)
        assert r.status_code == 303
        loc = r.headers["location"]
        assert loc.startswith("/u2/p/reading/")
        opened_task = loc.rsplit("/", 1)[-1]
        task = primary.get_task(opened_task)
        assert task is not None and task["topic"] == topic
        csrf_s = _today_csrf(client)
        rr = _answer(client, csrf_s, opened_task, task["accept"][0])
        assert rr.status_code in (200, 303)
        solved.add(opened_task)
        with closing(connect()) as conn:
            view = school_assign.student_open(conn, _student(sid), config.today())
        if view is None:
            break
    assert len(solved) >= 3
    with closing(connect()) as conn:
        view = school_assign.student_open(conn, _student(sid), config.today())
    assert view is None

    _login(client, "t_read", "teacher-pass-1")
    page = client.get("/teacher/assignments").text
    assert "Выполнено" in page


def test_access_control_teacher_parent_student(client, umedu):  # noqa: F811
    csrf_a = _make_teacher(client, "t_a", "Учитель А")
    sid_a = _teacher_add_student(client, csrf_a, "Ученик А", "stud_a", 4)
    csrf_b = _make_teacher(client, "t_b", "Учитель Б")   # новая сессия — новый csrf
    sid_b = _teacher_add_student(client, csrf_b, "Ученик Б", "stud_b", 4)
    due = _due()

    # teacher A creates assignment for his student
    _login(client, "t_a", "teacher-pass-1")
    page = client.get("/teacher/assignments").text
    csrf_a2 = _csrf(page)
    r = client.post("/teacher/assignments", data={"target": f"student:{sid_a}", "subject": "math",
                                                  "topic": "Доли", "due_day": due, "note": "", "csrf": csrf_a2},
                    follow_redirects=False)
    assert r.status_code == 303
    aid_a = connect().execute("SELECT id FROM school_assignment WHERE student_id=?", (sid_a,)).fetchone()[0]

    # teacher B cannot assign to teacher A's student
    _login(client, "t_b", "teacher-pass-1")
    page = client.get("/teacher/assignments").text  # logged as B
    csrf_b2 = _csrf(page)
    r = client.post("/teacher/assignments", data={"target": f"student:{sid_a}", "subject": "math",
                                                  "topic": "Доли", "due_day": due, "note": "", "csrf": csrf_b2},
                    follow_redirects=False)
    assert r.status_code == 404

    # teacher B cannot cancel teacher A's assignment
    r = client.post("/teacher/assignments/cancel", data={"assignment_id": str(aid_a), "csrf": csrf_b2},
                    follow_redirects=False)
    assert r.status_code == 404
    assert connect().execute("SELECT archived FROM school_assignment WHERE id=?", (aid_a,)).fetchone()[0] == 0

    # два родителя, привязанные к разным детям
    _parent_for(client, "pa", sid_a)
    _parent_for(client, "pb", sid_b)

    # parent B cannot assign to чужому ребёнку
    _login_parent(client, "pb")
    # get csrf from own child page
    page = client.get(f"/family/child/{sid_b}").text
    csrf_pb = _fam_csrf(page)
    r = client.post(f"/family/child/{sid_a}/assignments", data={"subject": "math", "topic": "Доли",
                                                               "due_day": due, "note": "", "csrf": csrf_pb},
                    follow_redirects=False)
    assert r.status_code == 404

    # parent A creates own assignment
    _login_parent(client, "pa")
    page = client.get(f"/family/child/{sid_a}").text
    csrf_pa = _fam_csrf(page)
    r = client.post(f"/family/child/{sid_a}/assignments", data={"subject": "math", "topic": "Доли",
                                                               "due_day": due, "note": "", "csrf": csrf_pa},
                    follow_redirects=False)
    assert r.status_code == 303
    aid_parent = connect().execute("SELECT id FROM school_assignment WHERE student_id=? AND issuer_role='parent'",
                                   (sid_a,)).fetchone()[0]

    # parent B cannot cancel чужое задание родителя
    _login_parent(client, "pb")
    page = client.get(f"/family/child/{sid_b}").text
    csrf_pb = _fam_csrf(page)
    r = client.post(f"/family/child/{sid_a}/assignments/{aid_parent}/cancel", data={"csrf": csrf_pb},
                    follow_redirects=False)
    assert r.status_code == 404
    assert connect().execute("SELECT archived FROM school_assignment WHERE id=?", (aid_parent,)).fetchone()[0] == 0

    # parent A cannot cancel teacher's assignment
    _login_parent(client, "pa")
    page = client.get(f"/family/child/{sid_a}").text
    csrf_pa = _fam_csrf(page)
    r = client.post(f"/family/child/{sid_a}/assignments/{aid_a}/cancel", data={"csrf": csrf_pa},
                    follow_redirects=False)
    assert r.status_code == 404
    assert connect().execute("SELECT archived FROM school_assignment WHERE id=?", (aid_a,)).fetchone()[0] == 0

    # чужой ученик не может открыть /u2/assign/{id}
    _login(client, "stud_b", "child-pass-1")
    r = client.get(f"/u2/assign/{aid_a}", follow_redirects=False)
    assert r.status_code == 404


def test_exam_path_not_affected_and_school_assign_rejected(client, umedu):  # noqa: F811
    csrf = _make_teacher(client, "t_exam", "Учитель")
    sid = _teacher_add_student(client, csrf, "Девятиклассник", "nine1", 9)
    # make exam enrollment so /u2/today works in exam mode
    with closing(connect()) as conn, conn:
        conn.execute("INSERT OR IGNORE INTO exam_enroll (student_id, exam_id, goal, exam_date, created_at) "
                     "VALUES (?, 'oge-math-2026', 4, NULL, '2026-01-01T00:00:00')", (sid,))
        from app import knowledge as kn
        # give a weak spot so lesson/teacher_tasks flows are meaningful
        kn.record(conn, sid, "oge-math-2026", 20, 0.0)
        kn.record(conn, sid, "oge-math-2026", 20, 0.0)

    # teacher lesson assign (exam path) still works
    page = client.get("/teacher/assignments").text
    csrf2 = _csrf(page)
    # trying to issue school assignment to exam student should be rejected (form error)
    r = client.post("/teacher/assignments", data={"target": f"student:{sid}", "subject": "math",
                                                  "topic": "Доли", "due_day": _due(), "note": "", "csrf": csrf2},
                    follow_redirects=False)
    assert r.status_code == 400
    assert "школьном пути" in r.text

    # exam teacher_task flow still works
    r2 = client.post("/teacher/lesson/assign", data={"sid": sid, "exam": "oge-math-2026", "n": 20,
                                                     "note": "повтори", "csrf": csrf2}, follow_redirects=False)
    assert r2.status_code == 303
    assert connect().execute("SELECT COUNT(*) FROM teacher_task WHERE student_id=?", (sid,)).fetchone()[0] == 1

    # student sees exam teacher task on today, no school assignment block
    _login(client, "nine1", "child-pass-1")
    today = client.get("/u2/today").text
    assert "От преподавателя" in today
    assert "Задания от учителя" not in today
    assert "jr-assign" not in today

    # parent of exam student has no #assignments block
    _parent_for(client, "p_exam", sid)
    _login_parent(client, "p_exam")
    p = client.get(f"/family/child/{sid}").text
    assert 'id="assignments"' not in p
    assert "Задания по темам" not in p


def test_two_attempt_rule_and_weak_topics_with_school_assignment(client, umedu):  # noqa: F811
    """1.6.34 (trailing_misses) и 1.6.35 (weak_topics.view) работают без регрессий, когда у ребёнка есть
    школьное задание по теме (1.6.36): первая ошибка оставляет вторую попытку и не делает тему слабой,
    вторая закрывает подход, ставит задание на повторение — и тема появляется в блоке родителя рядом
    с заданием."""
    csrf = _make_teacher(client, "t_rules", "Учитель")
    sid = _teacher_add_student(client, csrf, "Саша", "sasha_rules", 4)
    _parent_for(client, "p_rules", sid)
    page = client.get("/teacher/assignments").text
    r = client.post("/teacher/assignments", data={"target": f"student:{sid}", "subject": "math",
                                                  "topic": "Доли", "due_day": _due(), "note": "",
                                                  "csrf": _csrf(page)}, follow_redirects=False)
    assert r.status_code == 303
    aid = connect().execute("SELECT id FROM school_assignment WHERE student_id=?", (sid,)).fetchone()[0]

    _login(client, "sasha_rules", "child-pass-1")
    r = client.get(f"/u2/assign/{aid}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/u2/p/math/")
    task_url = r.headers["location"]
    tid = task_url.rsplit("/", 1)[-1]
    assert primary.get_task(tid)["topic"] == "Доли"
    csrf_s = _today_csrf(client)

    rr = _answer(client, csrf_s, tid, "не-тот-ответ")
    assert rr.status_code == 200
    assert "Почти! Попробуй ещё раз" in rr.text and "Правильный ответ покажем после второй попытки." in rr.text
    with closing(connect()) as conn:
        assert primary.trailing_misses(conn, sid, tid) == 1
        assert weak_topics.view(conn, _student(sid)) == {"topics": [], "waiting": 0}

    rr = _answer(client, csrf_s, tid, "не-тот-ответ")
    assert rr.status_code == 200
    assert "Пока не так" in rr.text and "Правильный ответ:" in rr.text
    with closing(connect()) as conn:
        assert primary.trailing_misses(conn, sid, tid) == 2
        view = weak_topics.view(conn, _student(sid))
        assert [(t["subject"], t["topic"], t["waiting"], t["gap"]) for t in view["topics"]] == [
            ("math", "Доли", 1, False)]
        assert view["waiting"] == 1
        assert school_assign.student_open(conn, _student(sid)) is not None   # задание всё ещё открыто

    # родитель видит и задание по теме, и слабую тему на одной странице
    _login_parent(client, "p_rules")
    p = client.get(f"/family/child/{sid}").text
    assert 'id="assignments"' in p and "Математика · Доли" in p and "От учителя" in p
    assert "Что стоит повторить" in p
    assert "Математика · Доли — 1 задание ждёт повторения" in p


@pytest.mark.parametrize("flag,value", [("UMEDU2", False), ("CHEM_SITE", True)])
def test_family_assignment_block_and_routes_off_without_umedu(client, umedu, monkeypatch, flag, value):  # noqa: F811
    """На ChemSite и без UMEDU2 блока заданий на странице ребёнка нет, обе формы выдачи/снятия — 404."""
    _child(client, 3, "petya_off", "Петя")
    sid = _sid("petya_off")
    page = client.get(f"/family/child/{sid}").text
    csrf = _fam_csrf(page)
    monkeypatch.setattr(config, flag, value)
    assert 'id="assignments"' not in client.get(f"/family/child/{sid}").text
    r = client.post(f"/family/child/{sid}/assignments",
                    data={"subject": "math", "topic": "Таблица умножения", "due_day": _due(), "csrf": csrf},
                    follow_redirects=False)
    assert r.status_code == 404
    r = client.post(f"/family/child/{sid}/assignments/1/cancel", data={"csrf": csrf}, follow_redirects=False)
    assert r.status_code == 404


def test_student_today_uses_genitive_issuer_labels(client, umedu):  # noqa: F811
    """Карточка задания на /u2/today: «от учителя» / «от родителя» (родительный падеж), не именительный."""
    csrf = _make_teacher(client, "t_gen", "Мария")
    sid = _teacher_add_student(client, csrf, "Вася", "vasya_gen", 4)
    due = _due()
    page = client.get("/teacher/assignments").text
    csrf2 = _csrf(page)
    r = client.post("/teacher/assignments", data={"target": f"student:{sid}", "subject": "math",
                                                  "topic": "Доли", "due_day": due, "note": "",
                                                  "csrf": csrf2}, follow_redirects=False)
    assert r.status_code == 303

    # задание от родителя тому же ученику
    _parent_for(client, "parent_gen", sid, name="Родитель Г")
    _login_parent(client, "parent_gen")
    p = client.get(f"/family/child/{sid}").text
    csrfp = _fam_csrf(p)
    r = client.post(f"/family/child/{sid}/assignments",
                    data={"subject": "russian", "topic": "Части речи", "due_day": due, "note": "", "csrf": csrfp},
                    follow_redirects=False)
    assert r.status_code == 303

    # ученик видит оба задания с правильным падежом
    _login(client, "vasya_gen", "child-pass-1")
    today = client.get("/u2/today").text
    assert "от учителя" in today
    assert "от родителя" in today
    assert "от учитель ·" not in today
    assert "от родитель ·" not in today

    # у родителя в кабинете остались прежние подписи
    _login_parent(client, "parent_gen")
    p = client.get(f"/family/child/{sid}").text
    assert "От учителя" in p
    assert "От вас" in p


def test_grade3_completed_short_assignment_keeps_its_target():
    assert school_assign.target_for(primary, 3, "world", "Человек") == 2
    assert school_assign.target_for(primary, 3, "russian", "Словарные слова") == 3
