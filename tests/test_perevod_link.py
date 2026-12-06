"""Связка школьного плана 8 класса с переводным в 9 класс (app/perevod.py, 1.6.11).

Восьмиклассник на младшем пути видит карточку переводного на «Сегодня» и сдаёт еженедельный мини-пробник прямо
из школьного плана; попытки пишутся в тот же журнал, что на экзаменационном пути (skill_attempt / skill_state),
и попадают в прогноз. Родитель видит прогноз с первого дня — до первого пробника честно «прогноза пока нет».
Ученик 4 класса, семиклассник, девятиклассник с ОГЭ и восьмиклассник на экзаменационном пути ничего нового
не получают. Тесты тем переводных — в test_perevod_groups.py."""
import re
from datetime import date, timedelta

from app import config
from test_app import client, login, sid_of  # noqa: F401 — фикстура TestClient с временной базой

SATURDAY = date(2026, 12, 5)          # неделя с понедельника 30 ноября
MONDAY = date(2026, 11, 30)
EXAM = "perevod-9-2027"
THEMES = ("Текстовые задачи и проценты", "Одночлены и многочлены", "Неравенства и числа", "Геометрия", "Логика и подсчёт")


def _umedu(monkeypatch, today=SATURDAY):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    monkeypatch.setattr(config, "today", lambda: today)


def _csrf(page):
    return re.search(r'name="csrf" content="([^"]+)"', page).group(1)


def _student_in(client):
    """Сеанс ученика «student»: вход через форму, токен — из его плана дня."""
    client.cookies.clear()
    r = client.post("/login", data={"username": "student", "password": "secret123"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    return _csrf(client.get("/u2/today").text)


def _junior8(client, monkeypatch, today=SATURDAY):
    """Ученик «student» становится восьмиклассником на младшем пути. Возвращает csrf его сеанса."""
    _umedu(monkeypatch, today)
    csrf = login(client, "student")
    assert client.post("/u2/me/grade", data={"csrf": csrf, "grade": 8}, follow_redirects=False).status_code == 303
    r = client.post("/u2/start/junior", data={"csrf": csrf, "grade": 8}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    return csrf


def _read(fn):
    """Чтение из временной базы во время теста: fn(conn) → результат; соединение закрыто, ничего не пишет."""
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


def _week_set(sid=None):
    """Набор пробника недели ученика: [(номер, сид варианта)] — тот же, что сервер кладёт в форму."""
    from app import perevod

    return perevod.items(sid or sid_of(), config.today())


def _numbers(page_text):
    return sorted(int(n) for n in re.findall(r'name="a(\d+)"', page_text))


def _mock_form(client, csrf, right=0):
    """Открыть мини-пробник недели и собрать форму: right — сколько заданий набора (по порядку номеров) отвечаем
    верно, остальные — «___нет___»."""
    from app import u2_web

    page = client.get("/u2/perevod/mock")
    assert page.status_code == 200, page.text[:300]
    week = re.search(r'name="week" value="([^"]+)"', page.text).group(1)
    assert week == (config.today() - timedelta(days=config.today().weekday())).isoformat(), "неделя набора — понедельник"
    form = {"csrf": csrf, "week": week}
    for i, (n, seed) in enumerate(_week_set()):
        form["a%d" % n] = str(u2_web._variant(EXAM, n, seed)["answer"]) if i < right else "___нет___"
    assert _numbers(page.text) == sorted(int(k[1:]) for k in form if k.startswith("a")), "поля формы — номера набора"
    return form, page


def _attempts(sid):
    return _rows("SELECT task_key, seed, score, given, day FROM skill_attempt WHERE student_id = ? AND exam_id = ? "
                 "ORDER BY id", sid, EXAM)


def _states(sid):
    from app import knowledge as kn

    return _read(lambda conn: kn.load_states(conn, sid, EXAM))


def _forecast(sid):
    from app import exam_model as em, knowledge as kn

    return kn.forecast(em.load(EXAM), _states(sid), config.today())


def _history(sid, today):
    from app import perevod

    return _read(lambda conn: perevod.history(conn, sid, today))


def _parent(client, sids, login_name="mama8"):
    """Родитель с кабинетом и детьми sids; после вызова клиент вошёл как родитель."""
    from app import family
    from app.db import connect

    with connect() as c:
        pid, err = family.signup(c, "Анна Сергеевна", login_name, "dlinnyi-parol", True)
        assert pid and not err, err
        for sid in sids:
            assert family.link(c, pid, sid) is None
    _parent_in(client, login_name)
    return pid


def _parent_in(client, login_name="mama8"):
    client.cookies.clear()
    r = client.post("/family/login", data={"username": login_name, "password": "dlinnyi-parol"}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]


def _child(conn, pid, name, grade, login_name):
    from app import family, students

    sid, err = students.signup(conn, name, grade, login_name, "kot-luna-27", True, "test", parent_id=pid)
    assert sid and not err, err
    assert family.link(conn, pid, sid) is None
    return sid


def _secret_link(client, sid):
    """Страница ребёнка по секретной ссылке — без входа, как её открывает родитель без кабинета."""
    from app import students
    from app.db import connect

    client.cookies.clear()
    with connect() as c:
        token = students.new_parent_token(c, sid)
    return client.get("/parent/%s" % token)


# ------------------------------------------------------------------ ученик 8 класса на младшем пути
def test_junior8_sees_link_on_school_screens(client, monkeypatch):  # noqa: F811
    from app import perevod

    _junior8(client, monkeypatch)
    sid = sid_of()
    assert perevod.linked(_student_row(sid))
    assert _one("SELECT COUNT(*) FROM exam_enroll WHERE student_id = ?", sid)[0] == 0, "до первого пробника записи нет"

    today = client.get("/u2/today").text
    assert 'class="u2-card jr-perevod is-open" aria-labelledby="jr-perevod-h">' in today
    assert "Прогноза пока нет — появится после первого мини-пробника." in today
    assert '<a class="u2-btn" href="/u2/perevod/mock">Мини-пробник · 15 минут</a>' in today
    assert "5 заданий по темам, 15 минут, без подсказок" in today and "Все задания" not in today
    subjects = client.get("/u2/subjects").text
    assert "Переводной в 9 класс" in subjects and "Верно 0 из 15" in subjects and 'href="/u2/perevod"' in subjects
    math = client.get("/u2/p/math").text
    assert "jr-perevod-slim" in math and "Темы и прогноз →" in math
    assert "Раз в неделю на «Сегодня» — мини-пробник переводного в 9 класс: 15 минут, по нему считается прогноз." \
        in client.get("/u2/me").text
    for grade_page in ("/u2/p/geom", "/u2/progress"):
        assert "jr-perevod" not in client.get(grade_page).text, grade_page

    page = client.get("/u2/perevod").text
    assert "Все задания" not in page
    for name in THEMES:
        assert "<h2>%s</h2>" % name in page, name
    assert "Мини-пробник недели" in page and "Прогноза пока нет: он появится после первого мини-пробника." in page
    assert '<a class="u2-btn" href="/u2/perevod/mock">Начать · 15 минут</a>' in page
    assert "Прошлые мини-пробники" not in page


def test_mock_writes_attempts_to_forecast_and_links_exam(client, monkeypatch):  # noqa: F811
    csrf = _junior8(client, monkeypatch)
    sid = sid_of()
    form, page = _mock_form(client, csrf, right=4)
    assert "Мини-пробник · 15 минут" in page.text and "Все задания" not in page.text
    assert page.text.count('<h2 id="jr-mock-') == 5
    task_themes = re.findall(r'<p class="th-kicker">([^<]+)</p>\s*<h2 id="jr-mock-', page.text)
    assert sorted(task_themes) == sorted(THEMES)
    assert "Сдать и посмотреть результат" in page.text and "Подсказка" not in page.text

    r = client.post("/u2/perevod/mock", data=form)
    assert r.status_code == 200, r.text[:300]
    assert "4 из 5 верно" in r.text and "Прогноз появился: вилка" in r.text, "первого прогноза «до» не было"
    assert r.text.count('<span class="u2-chip ">верно</span>') == 4 and r.text.count("u2-chip-bad") == 1
    assert "Следующий мини-пробник — с понедельника, 7 декабря." in r.text

    # попытки — в том же журнале, что на экзаменационном пути, с сидами набора недели
    rows = _attempts(sid)
    assert len(rows) == 5 and sorted(r["score"] for r in rows) == [0.0, 1.0, 1.0, 1.0, 1.0]
    assert {r["day"] for r in rows} == {SATURDAY.isoformat()}
    assert [r["task_key"] for r in rows] == [str(n) for n, _ in _week_set(sid)], "записаны номера набора недели"
    states = _states(sid)
    assert sorted(states) == sorted(int(r["task_key"]) for r in rows) and all(st["n"] == 1 for st in states.values())
    assert _one("SELECT goal, exam_date FROM exam_enroll WHERE student_id = ? AND exam_id = ?", sid, EXAM)[:] == (4, None), \
        "первый пробник связывает ученика с экзаменом (цель по умолчанию, без даты)"
    assert _one("SELECT COUNT(*) FROM forecast_log WHERE student_id = ? AND exam_id = ? AND day = ?",
                sid, EXAM, SATURDAY.isoformat())[0] == 1
    fc = _forecast(sid)
    assert fc["attempts"] == 5 and not fc["show_point"] and fc["grade_low"] <= fc["grade"] <= fc["grade_high"]

    # сданный на этой неделе пробник второй раз не открывается; на «Сегодня» и в «Уроках» — итог недели
    r = client.get("/u2/perevod/mock", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/u2/perevod"
    today = client.get("/u2/today").text
    assert 'class="u2-card jr-perevod" aria-labelledby="jr-perevod-h">' in today and "<span class=\"u2-chip\">сдан</span>" in today
    assert "На этой неделе: 4 из 5 · следующий с понедельника, 7 декабря" in today
    assert "Прогноза пока нет" not in today and "данных пока мало (решено заданий: 5)" in today
    assert 'href="/u2/perevod/mock"' not in today, "сдать повторно с «Сегодня» нельзя"
    assert "<span class=\"u2-chip\">сдан</span>" in client.get("/u2/subjects").text
    page = client.get("/u2/perevod").text
    assert "На этой неделе: <b>4 из 5</b> · 5 декабря" in page
    assert "Прошлые мини-пробники" not in page, "текущая неделя — не прошлая"


def test_resubmission_does_not_write_twice(client, monkeypatch):  # noqa: F811
    csrf = _junior8(client, monkeypatch)
    sid = sid_of()
    form, _ = _mock_form(client, csrf, right=3)
    first = client.post("/u2/perevod/mock", data=form)
    assert "3 из 5 верно" in first.text
    assert len(_attempts(sid)) == 5
    # обновление страницы (повтор той же формы) и повтор с другими ответами — показывают записанный итог
    again = client.post("/u2/perevod/mock", data=form)
    other = client.post("/u2/perevod/mock", data=dict(form, **{"a%d" % n: "1" for n, _ in _week_set(sid)}))
    for r in (again, other):
        assert r.status_code == 200 and "3 из 5 верно" in r.text and "Прогноз появился" not in r.text
    assert len(_attempts(sid)) == 5 and _forecast(sid)["attempts"] == 5
    assert "На этой неделе: <b>3 из 5</b>" in client.get("/u2/perevod").text


def test_new_week_opens_new_set_and_keeps_history(client, monkeypatch):  # noqa: F811
    csrf = _junior8(client, monkeypatch)
    sid = sid_of()
    form, _ = _mock_form(client, csrf, right=3)
    first_numbers = [n for n, _ in _week_set(sid)]
    assert client.post("/u2/perevod/mock", data=form).status_code == 200
    assert len(_attempts(sid)) == 5

    # понедельник следующей недели: открывается новый набор, номера не повторяются
    monday = MONDAY + timedelta(days=7)
    monkeypatch.setattr(config, "today", lambda: monday)
    today = client.get("/u2/today").text
    assert 'class="u2-card jr-perevod is-open" aria-labelledby="jr-perevod-h">' in today
    page = client.get("/u2/perevod/mock")
    assert page.status_code == 200
    second_numbers = _numbers(page.text)
    assert second_numbers == [n for n, _ in _week_set(sid)] and len(second_numbers) == 5
    assert not set(second_numbers) & set(first_numbers), "соседние недели — разные номера"
    page = client.get("/u2/perevod").text
    assert '<ul class="jr-mock-history" aria-label="Прошлые мини-пробники">' in page
    assert page.count("<li><span>") == 1 and "<li><span>5 декабря</span><b>3 из 5</b></li>" in page

    # форма прошлой недели (вкладка пережила воскресенье) и форма с чужой неделей ничего не пишут
    for stale in (form, dict(form, week="1999-01-04")):
        r = client.post("/u2/perevod/mock", data=stale, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/u2/perevod"
    assert len(_attempts(sid)) == 5

    form2, _ = _mock_form(client, csrf, right=5)
    r = client.post("/u2/perevod/mock", data=form2)
    assert "5 из 5 верно" in r.text and re.search(r"Прогноз: «\d» → «\d»", r.text), "прогноз уже был: «было → стало»"
    assert len(_attempts(sid)) == 10 and _forecast(sid)["attempts"] == 10
    page = client.get("/u2/perevod").text
    assert page.count("<li><span>") == 1 and "<li><span>5 декабря</span><b>3 из 5</b></li>" in page, "прошлых — только 5 декабря"
    assert "На этой неделе: <b>5 из 5</b> · 7 декабря" in page
    assert "На этой неделе: 5 из 5" in client.get("/u2/today").text
    hist = _history(sid, monday)
    assert [h["day"] for h in hist] == ["2026-12-07", "2026-12-05"] and [h["right"] for h in hist] == [5, 3]


def test_week_set_is_deterministic_and_covers_exam_in_four_weeks():
    from app import exam_model as em, perevod

    theme_of = {n: g["name"] for g in em.load(EXAM)["groups"] for n in g["tasks"]}
    seen = []
    for back in range(4):
        monday = MONDAY + timedelta(days=7 * back)
        nums = perevod.numbers(monday)
        assert nums == perevod.numbers(monday + timedelta(days=6)), "набор один на всю неделю пн–вс"
        assert len(nums) == 5 and len({theme_of[n] for n in nums}) == 5, "по одному номеру из каждой темы"
        seen += nums
    assert len(seen) == 20 and sorted(set(seen)) == list(range(1, 16)), "за 4 недели в пробнике побывают все 15 номеров"
    mine = perevod.items(11, SATURDAY)
    assert mine == perevod.items(11, SATURDAY + timedelta(days=1)) and len(mine) == 5
    assert mine != perevod.items(11, SATURDAY + timedelta(days=7)), "другая неделя — другой набор"
    assert mine != perevod.items(12, SATURDAY), "у другого ученика — свой набор"


# ------------------------------------------------------------------ родитель
def test_parent_sees_perevod_forecast_before_and_after_first_mock(client, monkeypatch):  # noqa: F811
    csrf = _junior8(client, monkeypatch)
    sid = sid_of()
    _parent(client, [sid])

    # до первого мини-пробника записи в exam_enroll ещё нет, а прогноз у родителя уже есть — честный «пока нет»
    secret = _secret_link(client, sid)
    assert secret.status_code == 200 and "Прогноза пока нет — появится после первого мини-пробника." in secret.text
    _parent_in(client)
    child = client.get("/family/child/%d" % sid)
    assert child.status_code == 200 and child.text.count('class="card fc-card perevod-card"') == 1
    assert "Прогноза пока нет — появится после первого мини-пробника." in child.text
    assert "Мини-пробник этой недели ещё не сдан" in child.text and "вилка" not in child.text
    assert "Следующий — с понедельника, 7 декабря." in child.text
    assert "Прогноза пока нет: заданий по этому экзамену ещё не решено." not in child.text, "не карточка экзамена"
    home = client.get("/family").text
    assert "переводной в 9 класс: прогноза пока нет" in home and home.count("Анна Сергеевна") >= 1

    # первый пробник сдан — у родителя вилка с пометкой «данных мало», как у ученика на «Сегодня»
    form, _ = _mock_form(client, _student_in(client), right=3)
    assert "3 из 5 верно" in client.post("/u2/perevod/mock", data=form).text
    assert "данных пока мало (решено заданий: 5)" in client.get("/u2/today").text, "ученик видит ту же вилку"
    _parent_in(client)
    fc = _forecast(sid)
    line = "Прогноз: вилка «%d»–«%d» · данных пока мало (решено заданий: 5)" % (fc["grade_low"], fc["grade_high"])
    child = client.get("/family/child/%d" % sid).text
    assert child.count('class="card fc-card perevod-card"') == 1 and "Прогноза пока нет" not in child
    assert line in child and "На этой неделе:</b> 3 из 5 верно · 5 декабря" in child
    assert "Что подтянуть: " in child
    short = "переводной в 9 класс: вилка «%d»–«%d», данных пока мало" % (fc["grade_low"], fc["grade_high"])
    assert short in client.get("/family").text
    assert line in _secret_link(client, sid).text, "по секретной ссылке — тот же прогноз"


def test_parent_of_grade4_junior7_and_oge_students_sees_no_perevod(client, monkeypatch):  # noqa: F811
    from app import family, students
    from app.db import connect

    _umedu(monkeypatch)
    students._signups.clear()
    client.cookies.clear()
    with connect() as c:
        pid, err = family.signup(c, "Мама", "mama", "dlinnyi-parol", True)
        assert pid and not err, err
        kids = [("Петя", "petya4", _child(c, pid, "Петя", 4, "petya4")), ("Сева", "seva7", _child(c, pid, "Сева", 7, "seva7")),
                ("Олег", "oleg9", _child(c, pid, "Олег", 9, "oleg9"))]
    _parent_in(client, "mama")
    home = client.get("/family").text
    for name, login_name, sid in kids:
        page = client.get("/family/child/%d" % sid)
        assert page.status_code == 200 and name in page.text, (login_name, page.status_code)
        assert "perevod-card" not in page.text and "Переводной в 9 класс" not in page.text and "переводной" not in page.text
    assert "переводной" not in home
    # и сами ученики 4, 7 и 9 класса раздел переводного не открывают
    for name, login_name, sid in kids:
        client.cookies.clear()
        assert client.post("/login", data={"username": login_name, "password": "kot-luna-27"},
                           follow_redirects=False).status_code == 303, login_name
        assert client.get("/u2/perevod").status_code == 404, login_name
        assert client.get("/u2/perevod/mock").status_code == 404, login_name
        today = client.get("/u2/today", follow_redirects=False)
        assert "Переводной в 9 класс" not in today.text and "jr-perevod" not in today.text, login_name


def test_oge_student_keeps_oge_forecast_and_gets_no_perevod(client, monkeypatch):  # noqa: F811
    """Девятиклассник с ОГЭ: у родителя прогноз ОГЭ как раньше (test_parent_sees_u2_forecast), карточки переводного
    нет; раздел переводного школьному пути 9 класса закрыт."""
    _umedu(monkeypatch)
    csrf = login(client, "student")
    client.post("/u2/me/grade", data={"csrf": csrf, "grade": 9})
    client.post("/u2/start", data={"csrf": csrf, "exam_id": "oge-math-2026", "goal": 5})
    client.post("/u2/train/oge-math-2026/9", data={"csrf": csrf, "seed": 4242, "answer": "424242", "hint": 1})
    sid = sid_of()
    _parent(client, [sid], login_name="mama9")
    page = client.get("/family/child/%d" % sid).text
    assert "ОГЭ · Математика" in page and "цель «5»" in page and "Заданий за неделю: 1" in page
    assert "perevod-card" not in page and "Переводной в 9 класс" not in page and "переводной" not in page
    assert "переводной" not in client.get("/family").text
    csrf = _student_in(client)
    assert client.get("/u2/perevod").status_code == 404
    assert client.get("/u2/perevod/mock").status_code == 404
    assert client.post("/u2/perevod/goal", data={"csrf": csrf, "goal": 4}).status_code == 404
    assert client.post("/u2/perevod/mock", data={"csrf": csrf, "week": MONDAY.isoformat()}).status_code == 404
    assert "jr-perevod" not in client.get("/u2/today").text


def test_exam_path_grade8_enrolled_in_perevod_has_single_parent_card(client, monkeypatch):  # noqa: F811
    """Восьмиклассник на экзаменационном пути с выбранным переводным: у родителя одна карточка экзамена (как у любого
    экзамена), без второй — связки; /u2/perevod ведёт на страницу экзамена."""
    _umedu(monkeypatch)
    csrf = login(client, "student")
    client.post("/u2/me/grade", data={"csrf": csrf, "grade": 8})
    client.post("/u2/start", data={"csrf": csrf, "exam_id": EXAM, "goal": 5})
    sid = sid_of()
    _parent(client, [sid], login_name="mama8e")
    page = client.get("/family/child/%d" % sid).text
    assert "Переводной в 9 класс · Математика" in page, "карточка экзамена — как у любого выбранного экзамена"
    assert page.count("Переводной в 9 класс") == 1 and "perevod-card" not in page, "второй карточки (связки) нет"
    assert "переводной" not in client.get("/family").text
    _student_in(client)
    r = client.get("/u2/perevod", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/u2/subject/perevod-9-2027"
    assert client.get("/u2/perevod/mock").status_code == 404


def test_moving_to_exam_path_keeps_progress_and_single_parent_card(client, monkeypatch):  # noqa: F811
    """После первого пробника ученик переходит на экзаменационный путь: попытки и прогноз уже там, у родителя —
    по-прежнему ровно одна карточка переводного (теперь — обычная карточка экзамена)."""
    csrf = _junior8(client, monkeypatch)
    sid = sid_of()
    form, _ = _mock_form(client, csrf, right=5)
    client.post("/u2/perevod/mock", data=form)
    _parent(client, [sid])
    csrf = _student_in(client)
    r = client.post("/u2/me/path", data={"csrf": csrf, "path": "exams"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/u2/start"
    today = client.get("/u2/today").text
    assert "jr-perevod" not in today and "Переводной в 9 класс" in today, "экзамен уже в плане экзаменационного пути"
    r = client.get("/u2/perevod", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/u2/subject/perevod-9-2027"
    _parent_in(client)
    page = client.get("/family/child/%d" % sid).text
    assert page.count("Переводной в 9 класс") == 1 and "perevod-card" not in page
    assert "Заданий за неделю: 5" in page and "цель «4»" in page
    assert "переводной" not in client.get("/family").text


def test_mock_access_rules(client, monkeypatch):  # noqa: F811
    """Преподаватель смотрит пробник и страницу переводного в режиме просмотра, но не сдаёт и не меняет цель; любой
    POST без токена — 403; цель — только 3, 4 или 5."""
    csrf = _junior8(client, monkeypatch)
    sid = sid_of()
    for url in ("/u2/perevod/goal", "/u2/perevod/mock"):
        assert client.post(url, data={"goal": 4, "week": MONDAY.isoformat()}).status_code == 403, url
    for goal, code in ((5, 303), (3, 303), (2, 400), (6, 400), ("четыре", 422)):
        r = client.post("/u2/perevod/goal", data={"csrf": csrf, "goal": goal}, follow_redirects=False)
        assert r.status_code == code, (goal, r.status_code)
    assert _one("SELECT goal FROM exam_enroll WHERE student_id = ? AND exam_id = ?", sid, EXAM)[0] == 3
    assert '<button name="goal" value="3" aria-pressed="true"' in client.get("/u2/perevod").text

    t = login(client, "teacher")
    view = client.get("/u2/perevod/mock")
    assert view.status_code == 200 and "Режим просмотра: ответы преподавателя не записываются." in view.text
    assert "Сдать и посмотреть результат" not in view.text and "jr-dock" not in view.text
    assert _numbers(view.text) == sorted(n for n, _ in _week_set(sid))
    today = client.get("/u2/today").text
    assert "Переводной в 9 класс" in today and 'href="/u2/perevod/mock"' not in today
    assert 'aria-pressed="true" disabled' in client.get("/u2/perevod").text
    assert client.post("/u2/perevod/goal", data={"csrf": t, "goal": 4}).status_code == 403
    assert client.post("/u2/perevod/mock", data={"csrf": t, "week": MONDAY.isoformat()}).status_code == 403
    assert not _attempts(sid)
    client.cookies.clear()
    assert client.get("/u2/perevod", follow_redirects=False).status_code in (303, 307, 401)
