"""T1: восьмиклассник на младшем пути может явно переключаться на экзамены и обратно."""
import re

from app import config
from test_app import client  # noqa: F401


def _umedu(monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)


def _join(client, grade, login_name, name="Ученик"):
    from app import students
    students._signups.clear()
    client.cookies.clear()
    form = {"name": name, "grade": grade, "login": login_name, "password": "kot-luna-27",
            "consent": "1", "age14": "1"}
    r = client.post("/join", data=form, follow_redirects=False)
    assert r.status_code == 303, r.text
    return form


def _csrf(page_text):
    return re.search(r'name="csrf" content="([^"]+)"', page_text).group(1)


def test_grade8_switch_path_and_progress(client, monkeypatch):  # noqa: F811
    from app.db import connect
    from app import students

    _umedu(monkeypatch)
    _join(client, 8, "g8path", "Вася")
    row = connect().execute("SELECT * FROM users WHERE username = 'g8path'").fetchone()
    sid = row["id"]
    assert row["grade"] == 8 and row["subjects"] != "junior"

    start = client.get("/u2/start").text
    csrf = _csrf(start)
    r = client.post("/u2/start/junior", data={"csrf": csrf, "grade": 8}, follow_redirects=False)
    assert r.status_code == 303
    row = connect().execute("SELECT grade, subjects FROM users WHERE id = ?", (sid,)).fetchone()
    assert row["subjects"] == "junior"

    # имитируем решённое задание на младшем пути
    with connect() as c:
        c.execute(
            "INSERT INTO primary_attempt (student_id, task_id, ok, given, created_at) "
            "VALUES (?, ?, 1, ?, ?)",
            (sid, "jm5-01", "42", "2026-01-01T10:00:00"),
        )

    me = client.get("/u2/me").text
    csrf = _csrf(me)
    r = client.post("/u2/me/path", data={"csrf": csrf, "path": "exams"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/u2/start"
    row = connect().execute("SELECT subjects FROM users WHERE id = ?", (sid,)).fetchone()
    assert row["subjects"] == students.exam_subjects()
    assert connect().execute(
        "SELECT 1 FROM check_state WHERE student_id = ? AND id = 'oge1'", (sid,)).fetchone()

    start_page = client.get("/u2/start")
    assert start_page.status_code == 200

    csrf = _csrf(client.get("/u2/me").text)
    r = client.post("/u2/me/path", data={"csrf": csrf, "path": "school"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/u2/today"
    row = connect().execute("SELECT subjects FROM users WHERE id = ?", (sid,)).fetchone()
    assert row["subjects"] == "junior"

    # прогресс сохранился
    attempt = connect().execute(
        "SELECT task_id, ok FROM primary_attempt WHERE student_id = ? AND task_id = ?",
        (sid, "jm5-01")).fetchone()
    assert attempt and attempt["ok"] == 1


def test_grade8_path_wrong_grade_404(client, monkeypatch):  # noqa: F811
    from app.db import connect

    _umedu(monkeypatch)
    _join(client, 7, "g7path", "Семиклассник")
    csrf = _csrf(client.get("/u2/today").text)
    r = client.post("/u2/me/path", data={"csrf": csrf, "path": "exams"})
    assert r.status_code == 404

    _join(client, 9, "g9path", "Девятиклассник")
    row = connect().execute("SELECT id FROM users WHERE username = 'g9path'").fetchone()
    assert row
    csrf = _csrf(client.get("/u2/me").text)
    r = client.post("/u2/me/path", data={"csrf": csrf, "path": "exams"})
    assert r.status_code == 404


def test_grade8_path_csrf_and_bad_value(client, monkeypatch):  # noqa: F811
    from app.db import connect

    _umedu(monkeypatch)
    _join(client, 8, "g8csrf", "Коля")
    sid = connect().execute("SELECT id FROM users WHERE username = 'g8csrf'").fetchone()["id"]
    # перевести на junior, чтобы был доступ к /u2/me в junior-шаблоне
    start = client.get("/u2/start").text
    csrf = _csrf(start)
    client.post("/u2/start/junior", data={"csrf": csrf, "grade": 8}, follow_redirects=False)

    r = client.post("/u2/me/path", data={"path": "exams"})
    assert r.status_code == 403

    csrf = _csrf(client.get("/u2/me").text)
    r = client.post("/u2/me/path", data={"csrf": csrf, "path": "xxx"})
    assert r.status_code == 400
    row = connect().execute("SELECT subjects FROM users WHERE id = ?", (sid,)).fetchone()
    assert row["subjects"] == "junior"


def test_grade8_me_path_card_on_both_paths(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)

    # экзаменационный путь: активен «Экзамены»
    _join(client, 8, "g8card", "Маша")
    page = client.get("/u2/me").text
    assert 'action="/u2/me/path"' in page
    assert 'value="exams" aria-pressed="true"' in page
    assert 'value="school" aria-pressed="false"' in page
    assert "Прогресс не теряется — переключаться можно когда угодно." in page

    # младший путь: активен «Школьная программа»
    csrf = _csrf(page)
    r = client.post("/u2/start/junior", data={"csrf": csrf, "grade": 8}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/u2/me").text
    assert 'action="/u2/me/path"' in page
    assert 'value="school" aria-pressed="true"' in page
    assert 'value="exams" aria-pressed="false"' in page


def test_me_path_card_only_for_grade8(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)

    _join(client, 7, "g7card", "Сема")
    assert 'action="/u2/me/path"' not in client.get("/u2/me").text

    _join(client, 9, "g9card", "Аня")
    assert 'action="/u2/me/path"' not in client.get("/u2/me").text


def test_grade8_start_screen_choices(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _join(client, 8, "g8start", "Вася")
    page = client.get("/u2/start").text
    assert "Как будем заниматься?" in page
    assert "<title>Как будем заниматься?" in page
    assert 'name="grade" value="8"' in page
    assert "Школьная программа 8 класса" in page
    assert "Переводной в 9 класс" in page
    assert "ОГЭ — заранее" in page
    assert page.count("Выбрать предмет →") == 2
    assert 'href="/u2/start?step=ЕГЭ"' not in page
    assert "← Назад" not in page  # only on step view


def test_grade8_start_step_back_label(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _join(client, 8, "g8back", "Вася")
    page = client.get("/u2/start?step=ОГЭ").text
    assert "← Назад" in page
    assert "← ОГЭ или ЕГЭ" not in page
    assert "<title>Выбор экзамена" in page  # со step заголовок вкладки прежний


def test_grade9_start_screen_unchanged(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _join(client, 9, "g9start", "Аня")
    page = client.get("/u2/start").text
    assert "Какой экзамен сдаёшь?" in page
    assert "<title>Выбор экзамена" in page
    assert "Как будем заниматься?" not in page
    assert "Выбрать предмет →" not in page
    assert 'href="/u2/start?step=ЕГЭ"' in page
