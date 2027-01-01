"""4 класс: выбор темы программы учеником и родителем, «Ещё», практика и безопасность входа."""
import random
from datetime import date
import re
from pathlib import Path

from app import config
from test_app import _fam_csrf, client, login  # noqa: F401
from test_primary import _child, _freeze_second_quarter


def _umedu(monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    # тесты 4 класса завязаны на конец 2-й четверти, иначе с 1 января дефолтная тема сменится
    monkeypatch.setattr(config, "today", lambda: date(2026, 11, 30))


def _student(client, name, grade=4):
    """Создать ребёнка в семейном кабинете и войти в его кабинет."""
    _child(client, grade, name, "Яромир")
    from app.db import connect
    sid = connect().execute("SELECT id FROM users WHERE username = ?", (name,)).fetchone()[0]
    client.cookies.clear()
    r = client.post("/login", data={"username": name, "password": "kot-luna-27"}, follow_redirects=False)
    assert r.status_code == 303
    return sid


def _csrf(html):
    return re.search(r'name="csrf" content="([^"]+)"', html).group(1)


def _kind(task_id):
    return task_id.split("-")[1] if task_id.startswith("gen-") else ""


def test_grade4_focus_plan_practice_more_and_hint(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir4")

    today = client.get("/u2/today").text
    assert "Что сейчас проходим в школе?" in today
    assert "Умножение и деление" in today and "Падежи существительных" in today
    assert "Другие четверти" in today and "Школа России" in today
    assert "Четыре задания на сегодня" in today and "Хочешь больше — жми Ещё" in today
    assert "Выбрано: Умножение и деление" in today

    csrf = _csrf(today)
    assert client.post("/u2/today/focus", data={"csrf": csrf, "subject": "math",
                                                "topic": "m4muldiv"}, follow_redirects=False).status_code == 303
    assert primary.get_pref(connect(), sid, "topic_math") == "m4muldiv"
    with connect() as conn:
        plan = primary.today_plan(conn, sid, 4)
    assert len(plan["items"]) == plan["goal"] == 4        # 4 класс: математика, русский, литературное чтение, окружающий мир
    math = next(it for it in plan["items"] if it["subject"] == "math")
    assert _kind(math["id"]) in {"mul2", "mul22", "div2", "rem"}
    assert primary.check(primary.get_task(math["id"]), primary.get_task(math["id"])["accept"][0])

    # план и кнопка «Тренировать эту тему» дают задания четырёх видов выбранной темы
    random.seed(180530)
    kinds = set()
    tasks = []
    with connect() as conn:
        for _ in range(160):
            task = primary.practice_task(conn, sid, 4, "math")
            assert task is not None and task["grade"] == 4 and task["subject"] == "math"
            assert primary.check(task, task["accept"][0]), task["id"]
            kinds.add(_kind(task["id"]))
            tasks.append(task)
    assert {"mul2", "mul22", "div2", "rem"} == kinds

    practice = client.get("/u2/p/math/practice", follow_redirects=False)
    assert practice.status_code == 303
    href = practice.headers["location"]
    assert re.fullmatch(r"/u2/p/math/gen-(mul2|mul22|div2|rem)-.+", href), href
    card = client.get(href)
    assert card.status_code == 200

    more = client.post("/u2/today/more", data={"csrf": csrf}, follow_redirects=False)
    assert more.status_code == 303
    with connect() as conn:
        assert primary.day_extra(conn, sid, grade=4) == 1
        assert len(primary.today_plan(conn, sid, 4, extra=1)["items"]) == 5
    assert "/u2/p/math/gen-" in client.get("/u2/today").text

    # подсказка не раскрывает ответ статического задания на 68 683
    hint = primary.hint_for(primary.BY_ID["m4-07"])
    assert "68683" not in hint and "68 683" not in hint

    # ответ с сайта принимается генератором темы
    task = next(t for t in tasks if _kind(t["id"]) in kinds)
    answer = client.post("/u2/p/math/" + task["id"],
                         data={"csrf": csrf, "answer": task["accept"][0]})
    assert answer.status_code == 200 and "Верно" in answer.text


def test_grade4_parent_switches_topic_to_fractions(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    _child(client, 4, "yaromir4p", "Яромир")
    sid = connect().execute("SELECT id FROM users WHERE username = 'yaromir4p'").fetchone()[0]
    card = client.get("/family/child/%d" % sid).text
    assert "Что сейчас проходим в школе?" in card and "Доли" in card
    assert "Выбрано:" in card

    r = client.post("/family/child/%d/topic" % sid,
                    data={"csrf": _fam_csrf(card), "subject": "math", "topic": "m4frac"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/family/child/%d" % sid
    assert primary.get_pref(connect(), sid, "topic_math") == "m4frac"

    client.cookies.clear()
    client.post("/login", data={"username": "yaromir4p", "password": "kot-luna-27"}, follow_redirects=False)
    redirect = client.get("/u2/p/math/practice", follow_redirects=False)
    assert redirect.status_code == 303 and "/gen-frac-" in redirect.headers["location"]
    task = primary.get_task(redirect.headers["location"].rsplit("/", 1)[-1])
    assert primary.check(task, task["accept"][0])

    subject = client.get("/u2/p/math").text
    assert "Тренировать эту тему" in subject and "сейчас проходим" in subject
    assert "Доли" in subject


def test_grade4_foreign_topic_csrf_and_no_raw_input(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    _freeze_second_quarter(monkeypatch)
    sid = _student(client, "yaromir4x")
    csrf = _csrf(client.get("/u2/today").text)
    raw = '"><script>alert(1)</script>'
    cases = [
        {"csrf": csrf, "subject": "math", "topic": "m4ncase"},     # тема другого предмета
        {"csrf": csrf, "subject": "russian", "topic": "m4frac"},   # тема другого предмета
        {"csrf": csrf, "subject": "math", "topic": "m4frac-1"},    # неизвестный id
        {"csrf": csrf, "subject": "math", "topic": "world"},       # не из реестра
        {"csrf": csrf, "subject": "math", "topic": raw},
        {"csrf": csrf, "subject": "world", "topic": "m4frac"},
        {"subject": "math", "topic": "m4frac"},                    # без CSRF
    ]
    for data in cases:
        r = client.post("/u2/today/focus", data=data, follow_redirects=False)
        assert r.status_code in (400, 403), (data, r.status_code)
        assert raw not in r.text
    conn = connect()
    assert conn.execute("SELECT COUNT(*) FROM primary_pref WHERE student_id = ?", (sid,)).fetchone()[0] == 0
    assert primary.get_focus_topic(conn, sid, 4, "math")["id"] == "m4muldiv"

    # валидная страница тоже не отражает сырой ввод
    page = client.get("/u2/today").text
    assert raw not in page and "&lt;script&gt;" not in page
    assert client.post("/u2/today/more", data={"topic": "m4frac"}).status_code == 403
    assert client.get("/u2/p/no-such-subject/practice").status_code == 404


def test_grade3_has_program_block_and_rejects_grade4_topics(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir3", grade=3)
    today = client.get("/u2/today").text
    assert "Сегодня, 3 класс" in today
    assert "Что сейчас проходим в школе?" in today                 # 3 класс идёт по программе, как 4 класс
    assert "Школа России</p>" in today                             # без четверти: у 3 класса их нет
    assert "четверть" not in today and "Другие четверти" not in today
    with connect() as conn:
        school = primary.school_view(conn, sid, 3)
        plan = primary.today_plan(conn, sid, 3)
    assert [s["id"] for s in school["subjects"]] == ["math", "russian", "world"]
    assert school["quarter"] is None and school["quarter_title"] == ""
    assert len(plan["items"]) == 3 and plan["goal"] == 3
    assert [it["subject"] for it in plan["items"]] == ["math", "russian", "world"]
    csrf = _csrf(today)
    assert client.post("/u2/today/focus", data={"csrf": csrf, "subject": "math",
                                                "topic": "m4muldiv"}).status_code in (400, 404)
    # тема 4 класса ученику 3 класса не записывается; практика даёт задание 3 класса (статика или генератор)
    redirect = client.get("/u2/p/math/practice", follow_redirects=False)
    assert redirect.status_code == 303
    loc = redirect.headers["location"]
    assert loc.startswith("/u2/p/math/")
    task = primary.get_task(loc.rsplit("/", 1)[-1])
    assert task and task["grade"] == 3 and task["subject"] == "math"
    assert connect().execute("SELECT COUNT(*) FROM primary_pref WHERE student_id = ?", (sid,)).fetchone()[0] == 0
    assert client.get("/u2/p/reading").status_code == 404


def test_chips_styles_are_large_and_contrasty():
    root = Path(__file__).resolve().parent.parent
    css = (root / "app/static/css/u2.css").read_text(encoding="utf-8")
    assert "html.u2.junior .jr-chip {" in css
    assert "html.u2.junior .jr-chip.on {" in css
    assert "@media (max-width: 420px)" in css
    parent_css = (root / "app/static/css/app.css").read_text(encoding="utf-8")
    assert ".jr-chip.on {" in parent_css
    assert "#C6FF1A" in parent_css and "#14112A" in parent_css
    assert "background: var(--card)" in css  # пустые точки прогресса не светятся в тёмной теме


def test_grade4_set_pref_and_switch_program(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir4sw")
    with connect() as conn:
        assert primary.set_pref(conn, sid, "topic_math", "m4muldiv", grade=3) is False
        assert primary.get_pref(conn, sid, "topic_math") is None
        assert primary.set_pref(conn, sid, "topic_math", "m4muldiv", grade=4, program="nope") is False
        assert primary.set_pref(conn, sid, "topic_math", "m4muldiv", grade=4, program="school_russia") is True
        assert primary.switch_program(conn, sid, 4, "no-such") is False
        assert primary.get_pref(conn, sid, "topic_math") == "m4muldiv"
        # первая запись программы сбрасывает темы из прошлого выбора
        assert primary.switch_program(conn, sid, 4, "school_russia") is True
        assert primary.get_pref(conn, sid, "program") == "school_russia"
        assert primary.get_pref(conn, sid, "topic_math") is None
        primary.set_pref(conn, sid, "topic_math", "m4frac", grade=4, program="school_russia")
        assert primary.switch_program(conn, sid, 4, "school_russia") is True
        assert primary.get_pref(conn, sid, "topic_math") == "m4frac"
        assert primary.switch_program(conn, sid, 2, "school_russia") is False    # класс без программы
