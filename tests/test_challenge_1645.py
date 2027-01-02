"""Вызов недели 3–8 классов (app/challenge.py, umedu 1.6.45).

Тематический набор раз в неделю для школьного пути 3–8 (3–4 и 5–8 младший путь).
Один набор на класс на неделю, одна попытка, грамота за пройденный вызов.
"""

import json
import re
from datetime import date, timedelta

from app import config
from test_app import client, login, sid_of  # noqa: F401

SATURDAY = date(2026, 12, 5)
MONDAY = date(2026, 11, 30)


def _umedu(monkeypatch, today=SATURDAY):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    monkeypatch.setattr(config, "today", lambda: today)


def _csrf(page):
    return re.search(r'name="csrf" content="([^"]+)"', page).group(1)


def _student_in(client):
    client.cookies.clear()
    r = client.post("/login", data={"username": "student", "password": "secret123"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    return _csrf(client.get("/u2/today").text)


def _read(fn):
    from app.db import connect

    conn = connect()
    try:
        return fn(conn)
    finally:
        conn.close()


def _one(sql, *args):
    return _read(lambda conn: conn.execute(sql, args).fetchone())


def _rows(sql, *args):
    return [dict(r) for r in _read(lambda conn: conn.execute(sql, args).fetchall())]


def _student_row(sid):
    return dict(_one("SELECT * FROM users WHERE id = ?", sid))


def _set_grade(client, monkeypatch, grade, today=SATURDAY):
    _umedu(monkeypatch, today)
    csrf = login(client, "student")
    r = client.post("/u2/me/grade", data={"csrf": csrf, "grade": grade}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    return csrf


def _set_junior(client, monkeypatch, grade, today=SATURDAY):
    csrf = _set_grade(client, monkeypatch, grade, today)
    r = client.post("/u2/start/junior", data={"csrf": csrf, "grade": grade}, follow_redirects=False)
    if r.status_code == 404:
        st = _student_row(sid_of())
        assert st["grade"] == grade
        return csrf
    assert r.status_code == 303, r.text[:200]
    return csrf


def _prepare(client, monkeypatch, grade, today=SATURDAY):
    if grade in (3, 4):
        _set_grade(client, monkeypatch, grade, today)
    else:
        _set_junior(client, monkeypatch, grade, today)
    return _student_in(client)


def _pick(grade, today=SATURDAY):
    from app import challenge
    return challenge.pick_items(grade, today)


def _mock_form(client, csrf, right=None):
    from app import challenge, primary, junior
    page = client.get("/u2/challenge/run")
    assert page.status_code == 200, page.text[:300]
    week = re.search(r'name="week" value="([^"]+)"', page.text).group(1)
    sid = sid_of()
    today = config.today()
    st = _student_row(sid)
    items, _theme = challenge.pick_items(st["grade"], today)
    form = {"csrf": csrf, "week": week}
    for i, it in enumerate(items):
        if right is None or i < right:
            task = primary.get_task(it["id"]) or junior.get_task(it["id"])
            form["a%s" % i] = str((task["accept"] or [""])[0])
        else:
            form["a%s" % i] = "___нет___"
    return form, items


def _week(today=SATURDAY):
    return (today - timedelta(days=today.weekday())).isoformat()


def _make_second_student(grade=5):
    from app.db import connect
    from app.auth import hash_password as generate_password_hash
    conn = connect()
    try:
        with conn:
            sid = conn.execute(
                "INSERT INTO users (username, password_hash, role, display_name, grade, subjects) "
                "VALUES (?, ?, 'student', ?, ?, ?)",
                ("other%d" % grade, generate_password_hash("secret123"), "Другой", grade, "junior" if grade >= 5 else "python"),
            ).lastrowid
        return sid
    finally:
        conn.close()


def _make_student(username, grade, subjects=None):
    from app.db import connect
    from app.auth import hash_password
    if subjects is None:
        subjects = "junior" if grade >= 5 else "python"
    conn = connect()
    try:
        with conn:
            conn.execute(
                "INSERT INTO users (username,password_hash,role,display_name,grade,subjects) VALUES (?,?,?,?,?,?)",
                (username, hash_password("secret123"), "student", username, grade, subjects),
            )
    finally:
        conn.close()


def _login_as(client, username):
    client.cookies.clear()
    r = client.post("/login", data={"username": username, "password": "secret123"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]


def test_access_for_school_path_grades(client, monkeypatch):
    _umedu(monkeypatch)
    for grade in (3, 4, 5, 6, 7, 8):
        name = "s%d" % grade
        _make_student(name, grade)
        _login_as(client, name)
        r = client.get("/u2/challenge")
        assert r.status_code == 200, (grade, r.status_code)
        assert "Вызов недели" in r.text


def test_404_for_exam_path_and_grade9(client, monkeypatch):
    _umedu(monkeypatch)
    # 9 класс (экзаменационный)
    _make_student("exam9", 9, subjects="python")
    _login_as(client, "exam9")
    assert client.get("/u2/challenge", follow_redirects=False).status_code == 404
    assert client.get("/u2/challenge/run", follow_redirects=False).status_code == 404
    # 10 класс (экзаменационный)
    _make_student("exam10", 10, subjects="python")
    _login_as(client, "exam10")
    assert client.get("/u2/challenge", follow_redirects=False).status_code == 404
    # 8 класс на экзаменационном пути (не junior)
    _make_student("exam8", 8, subjects="python")
    _login_as(client, "exam8")
    assert client.get("/u2/challenge", follow_redirects=False).status_code == 404


def test_pick_same_for_two_students_and_no_sid_dependency(client, monkeypatch):
    items_a, theme_a = _pick(5, SATURDAY)
    items_b, theme_b = _pick(5, SATURDAY)
    assert [x["id"] for x in items_a] == [x["id"] for x in items_b]
    assert theme_a == theme_b
    # два разных ученика одного класса видят тот же набор
    _prepare(client, monkeypatch, 5, SATURDAY)
    sid1 = sid_of()
    items1, theme1 = _read(lambda conn: __import__('app.challenge', fromlist=['pick_items']).pick_items(5, SATURDAY))
    sid2 = _make_second_student(5)
    items2, theme2 = _read(lambda conn: __import__('app.challenge', fromlist=['pick_items']).pick_items(5, SATURDAY))
    assert sid1 != sid2
    assert [x["id"] for x in items1] == [x["id"] for x in items2]
    assert theme1 == theme2


def test_pick_items_stay_within_candidate_topics_60_weeks():
    from app import challenge
    for grade in (3, 4, 5, 6, 7, 8):
        base = MONDAY
        for i in range(60):
            day = base + timedelta(days=7 * i)
            pick = challenge.theme_for(grade, day)
            assert pick, (grade, day)
            subject, _topics, title = pick
            topic_set = set(challenge._topics_of(pick))
            items, got_title = challenge.pick_items(grade, day)
            assert got_title == title
            assert len(items) == 6, (grade, day, title, len(items))
            for it in items:
                assert it["subject"] == subject, (grade, day, title, it["subject"])
                assert it["topic"] in topic_set, (grade, day, title, it["topic"], topic_set)


def test_pick_is_deterministic_and_changes_by_week(client, monkeypatch):
    items_a, theme_a = _pick(6, SATURDAY)
    items_b, theme_b = _pick(6, SATURDAY)
    assert [x["id"] for x in items_a] == [x["id"] for x in items_b]
    assert theme_a == theme_b
    items_next, theme_next = _pick(6, SATURDAY + timedelta(days=7))
    assert [x["id"] for x in items_next] == [x["id"] for x in _pick(6, SATURDAY + timedelta(days=7))[0]]
    assert theme_next == _pick(6, SATURDAY + timedelta(days=7))[1]
    # тема следующей недели отличается от текущей
    assert theme_next != theme_a
    assert [x["id"] for x in items_next] != [x["id"] for x in items_a]


def test_submit_and_result_and_no_resubmit(client, monkeypatch):
    csrf = _prepare(client, monkeypatch, 5)
    form, items = _mock_form(client, csrf, right=4)
    r = client.post("/u2/challenge/run", data=form)
    assert r.status_code == 200
    assert "4 из %s" % len(items) in r.text
    sid = sid_of()
    rows = _rows("SELECT * FROM school_challenge WHERE student_id = ? AND week = ?", sid, _week())
    assert len(rows) == 1
    assert rows[0]["right_count"] == 4
    assert rows[0]["passed"] == 1
    # повторная отправка не перезаписывает
    form2, _ = _mock_form_after_done(client, csrf, right=0)
    r2 = client.post("/u2/challenge/run", data=form2)
    assert r2.status_code == 200
    rows2 = _rows("SELECT * FROM school_challenge WHERE student_id = ? AND week = ?", sid, _week())
    assert len(rows2) == 1
    assert rows2[0]["right_count"] == 4
    # страница run редиректит на результат/обзор
    r3 = client.get("/u2/challenge/run", follow_redirects=False)
    assert r3.status_code in (302, 303)


def _mock_form_after_done(client, csrf, right=0):
    # когда попытка уже есть, run редиректит; собираем форму вручную
    from app import challenge, primary, junior
    sid = sid_of()
    today = config.today()
    st = _student_row(sid)
    items, _theme = challenge.pick_items(st["grade"], today)
    form = {"csrf": csrf, "week": _week(today)}
    for i, it in enumerate(items):
        if right is not None and i < right:
            task = primary.get_task(it["id"]) or junior.get_task(it["id"])
            form["a%s" % i] = str((task["accept"] or [""])[0])
        else:
            form["a%s" % i] = "___нет___"
    return form, items


def test_passed_threshold(client, monkeypatch):
    from app import challenge
    assert challenge.passed(4, 6) is True
    assert challenge.passed(6, 6) is True
    assert challenge.passed(3, 6) is False
    assert challenge.passed(0, 6) is False
    # другой размер: не меньше 2/3
    assert challenge.passed(4, 5) is True
    assert challenge.passed(3, 5) is False


def test_certificate_only_after_pass_and_route(client, monkeypatch):
    from app import certificates, challenge
    csrf = _prepare(client, monkeypatch, 5)
    sid = sid_of()
    # пока не пройден — грамоты нет
    assert [c for c in _read(lambda conn: certificates.earned(conn, sid)) if c["kind"] == "challenge"] == []
    # сдаём плохо
    form, items = _mock_form(client, csrf, right=2)
    r = client.post("/u2/challenge/run", data=form)
    assert r.status_code == 200
    assert "Грамота даётся за" in r.text
    assert "Следующий вызов" in r.text
    conn_certs = _read(lambda conn: certificates.earned(conn, sid))
    assert [c for c in conn_certs if c["kind"] == "challenge"] == []
    week = _week()
    r404 = client.get("/u2/challenge/gramota/%s" % week, follow_redirects=False)
    assert r404.status_code == 404

    # новая неделя, проходим
    _umedu(monkeypatch, today=SATURDAY + timedelta(days=7))
    csrf = _student_in(client)
    form2, items2 = _mock_form(client, csrf, right=5)
    r2 = client.post("/u2/challenge/run", data=form2)
    assert r2.status_code == 200
    assert "Вызов пройден" in r2.text
    conn_certs2 = _read(lambda conn: certificates.earned(conn, sid))
    ch = [c for c in conn_certs2 if c["kind"] == "challenge"]
    assert len(ch) == 1
    assert ch[0]["ref"] == _week(SATURDAY + timedelta(days=7))
    assert "Вызов недели пройден" == ch[0]["title"]
    # грамота открывается у школьника
    g = client.get("/u2/challenge/gramota/%s" % ch[0]["ref"])
    assert g.status_code == 200
    assert "Грамота" in g.text
    assert "Вызов недели пройден" in g.text
    assert "курс Python" not in g.text
    assert "🐍" not in g.text
    assert "преподаватель" not in g.text
    assert "команда umedu" in g.text
    # чужую (непройденную) грамоту не видно — другая неделя у того же ученика не пройдена
    # и чужой ученик: второй ученик не проходил
    sid2 = _make_second_student(5)
    # логин как второй ученик невозможен через пароль-хеш тут просто; проверим что его грамоты нет
    assert _read(lambda conn: certificates.find(conn, sid2, "challenge", ch[0]["ref"])) is None


def test_parent_sees_status_and_gramota_link(client, monkeypatch):
    _prepare(client, monkeypatch, 5)
    sid = sid_of()
    # привяжем родителя
    csrf = _student_in(client)
    page = client.get("/u2/today").text
    # создаём родителя напрямую
    from app.db import connect
    from app.auth import hash_password as generate_password_hash
    conn = connect()
    try:
        with conn:
            pid = conn.execute(
                "INSERT INTO parents (username, password_hash, display_name, consent_at, consent_version, created_at, active) "
                "VALUES (?, ?, ?, '2026-01-01', 'v1', '2026-01-01', 1)",
                ("mama", generate_password_hash("dlinnyi-parol"), "Мама"),
            ).lastrowid
            conn.execute("INSERT INTO parent_children (parent_id, student_id, created_at) VALUES (?, ?, '2026-01-01')",
                         (pid, sid))
    finally:
        conn.close()

    def _parent_in():
        client.cookies.clear()
        r = client.post("/family/login", data={"username": "mama", "password": "dlinnyi-parol"}, follow_redirects=False)
        assert r.status_code == 303

    _parent_in()
    p = client.get("/family/child/%d" % sid)
    assert p.status_code == 200
    assert "Вызов недели" in p.text
    assert "На этой неделе вызов ещё не сдан" in p.text
    assert "ещё не проходил" not in p.text

    # сдаём как ученик (пройдено) на этой неделе
    csrf = _student_in(client)
    form, _items = _mock_form(client, csrf, right=5)
    client.post("/u2/challenge/run", data=form)

    _parent_in()
    p2 = client.get("/family/child/%d" % sid)
    assert p2.status_code == 200
    assert "пройден" in p2.text
    assert "5 из 6" in p2.text
    assert "Открыть грамоту" in p2.text
    assert "рейтинг" not in p2.text.lower()
    assert "место" not in p2.text.lower()
    assert "лучше, чем" not in p2.text.lower()
    cert = next(row for row in p2.text.split('class="card cert-item">')[1:]
                if "Вызов недели пройден" in row.split("</div>")[0]).split("</div>")[0]
    assert cert.count("<svg") == cert.count('aria-hidden="true"') == 2
    assert "🏅" not in cert and "🖨" not in cert
    assert 'aria-label="Открыть: Вызов недели пройден (в новой вкладке)"' in cert
    week = _week()
    g = client.get("/family/child/%d/certificate/challenge/%s" % (sid, week))
    assert g.status_code == 200
    assert "Грамота" in g.text and "data-print" in g.text
    assert f'href="/family/child/{sid}/certificate/challenge/{week}"' in cert

    # новая неделя: ребёнок ещё не сдавал, но прошлый результат есть — показываем прошлый отдельно
    _umedu(monkeypatch, today=SATURDAY + timedelta(days=7))
    _parent_in()
    p3 = client.get("/family/child/%d" % sid)
    assert p3.status_code == 200
    assert "На этой неделе вызов ещё не сдан" in p3.text
    assert "Прошлый вызов" in p3.text
    assert "5 из 6" in p3.text
    # ссылка на грамоту прошлой недели должна работать
    g2 = client.get("/family/child/%d/certificate/challenge/%s" % (sid, week))
    assert g2.status_code == 200


def test_parent_token_challenge_certificate(client, monkeypatch):
    from app import students
    csrf = _prepare(client, monkeypatch, 5)
    sid = sid_of()
    form, _ = _mock_form(client, csrf, right=5)
    r = client.post("/u2/challenge/run", data=form)
    assert r.status_code == 200
    week = _week()
    def _mk_token(conn):
        t = students.new_parent_token(conn, sid)
        conn.commit()
        return t
    token = _read(_mk_token)
    p = client.get("/parent/%s" % token)
    assert p.status_code == 200
    assert "Вызов недели" in p.text
    assert "Открыть грамоту" in p.text
    g = client.get("/parent/%s/certificate/challenge/%s" % (token, week))
    assert g.status_code == 200
    assert "Грамота" in g.text
    # сертификат в списке на старой странице родителя
    assert "/certificate/challenge/%s" % week in p.text


def test_no_rating_words_on_challenge_pages(client, monkeypatch):
    csrf = _prepare(client, monkeypatch, 4)
    page = client.get("/u2/challenge")
    assert page.status_code == 200
    low = page.text.lower()
    for bad in ("рейтинг", "место", "лучше, чем"):
        assert bad not in low
    form, _ = _mock_form(client, csrf, right=4)
    res = client.post("/u2/challenge/run", data=form)
    low2 = res.text.lower()
    for bad in ("рейтинг", "место", "лучше, чем"):
        assert bad not in low2


def test_today_card(client, monkeypatch):
    _prepare(client, monkeypatch, 6)
    page = client.get("/u2/today")
    assert page.status_code == 200
    assert "Вызов недели" in page.text
    assert "Начать вызов" in page.text
    assert "/u2/challenge/run" in page.text


def test_jr_mock_timer_external_script():
    # source check: no inline timer script
    path = "app/templates/u2/jr_mock.html"
    src = open(path, encoding="utf-8").read()
    assert '/static/js/weekly-check-timer.js?v=' in src
    assert "function tick()" not in src
    assert "setTimeout(tick, 1000)" not in src


def test_version():
    assert config.VERSION == "1.6.50"
