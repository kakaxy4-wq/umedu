"""1.6.34: вторая попытка при повторе задания после двух прошлых ошибок (3–4 классы и младший путь 5–8).

Подход — ответы на задание с открытия страницы до верного ответа или второй ошибки. Задание, закрытое
двумя ошибками, при повторе (в тот же день или позже по расписанию) открывается как новое: первая ошибка
повтора — «Почти!» без ответа, форма и подсказки на месте, вторая — «Пока не так» с ответом и разбором.

До 1.6.34 trailing_misses брал две последние записи primary_attempt без границы подхода: после двух ошибок
первая же ошибка повтора давала 2 и сразу раскрывала ответ и закрывала подсказки — на генераторе, на статике
с числом и с кнопками, сколько бы дней ни прошло. Подход с одной ошибкой, не законченный, по-прежнему
открывается как «Почти!» и через несколько дней: это продолжение подхода, а не новый.
"""
import re
from datetime import datetime, timedelta

import pytest

from app import config, junior, primary
from test_app import client  # noqa: F401  (фикстура TestClient с временной базой)
from test_grade4 import _student, _umedu
from test_junior import _join
from test_junior import _umedu as _umedu_junior

ALMOST, WRONG, RIGHT, FORM = "Почти! Попробуй ещё раз", "Пока не так", "Верно!", "форма"
# предмет, задание, неверные ответы (первый и второй), верный ответ
CASES = [
    ("math", "gen-ord-30-5-4", ("1", "2"), "10"),     # генератор 3 класса
    ("math", "m3-01", ("41", "40"), "42"),            # статика: число
    ("russian", "r3-01", ("езд", "подъ"), "под"),     # статика: кнопки
]


@pytest.fixture()
def kid(client, monkeypatch):
    """Ученик 3 класса с прямым доступом к базе: история попыток — вручную."""
    from app import students
    from app.db import connect
    _umedu(monkeypatch)
    conn = connect()
    with conn:
        sid = students.create_student(conn, "retry-unit-3", "Тест Подход", "parol-6", grade=3)
        conn.execute("UPDATE users SET grade = 3, subjects = 'primary', minor = 1 WHERE id = ?", (sid,))
    return conn, sid


def _csrf(html):
    m = re.search(r'name="csrf" value="([^"]+)"', html) or re.search(r'name="csrf" content="([^"]+)"', html)
    return m.group(1)


def _state(html):
    """Что показывает страница задания: результат проверки или «форма» нового задания."""
    return next((marker for marker in (ALMOST, WRONG, RIGHT) if marker in html), FORM)


def _post(client, url, token, given):
    r = client.post(url, data={"csrf": token, "answer": given})
    assert r.status_code == 200, r.text
    return r.text


def _assert_almost(html):
    """«Почти!»: ответ не раскрыт, форма ответа на месте."""
    assert ALMOST in html and WRONG not in html and RIGHT not in html, _state(html)
    assert "Правильный ответ:" not in html and 'class="jr-form"' in html


def _assert_new_task(html):
    """Форма нового задания: ни результата прошлых подходов, ни ответа, ни разбора."""
    assert _state(html) == FORM and "Правильный ответ:" not in html, _state(html)
    assert 'class="jr-form"' in html


def _assert_revealed(html, task):
    """«Пока не так» с ответом и разбором, без формы ответа."""
    assert WRONG in html and ALMOST not in html and RIGHT not in html, _state(html)
    assert "Правильный ответ: <b>%s</b>" % task["accept"][0] in html and task["explain"] in html
    assert 'class="jr-form"' not in html


def _back_in_time(conn, sid, task_id, days):
    """Прошлый подход был days дней назад: попытки задания и срок его повтора — в прошлое (как в QA-проверке)."""
    for row in conn.execute("SELECT id, created_at FROM primary_attempt WHERE student_id = ? AND task_id = ?",
                            (sid, task_id)).fetchall():
        was = datetime.fromisoformat(row["created_at"]) - timedelta(days=days)
        conn.execute("UPDATE primary_attempt SET created_at = ? WHERE id = ?",
                     (was.isoformat(timespec="seconds"), row["id"]))
    conn.execute("UPDATE primary_review SET due = ? WHERE student_id = ? AND task_id = ?",
                 ((config.today() - timedelta(days=days)).isoformat(), sid, task_id))


# ------------------------------------------------------------------ счётчик: ошибки текущего подхода
def _history_id(v):
    """id случая: последовательность попыток («001» — две ошибки и верный) или ожидаемое число."""
    return ("".join(map(str, v)) or "none") if isinstance(v, list) else str(v)


@pytest.mark.parametrize("history,expected", [
    ([], 0),               # задание не начинали
    ([1], 0),              # решено верно
    ([0], 1),              # первая ошибка — вторая попытка на месте
    ([0, 0], 2),           # вторая ошибка — ответ раскрыт, подход закрыт
    ([0, 0, 0], 1),        # повтор после двух ошибок: первая ошибка нового подхода
    ([0, 0, 0, 0], 2),     # вторая ошибка повтора
    ([0, 0, 0, 0, 0], 1),  # снова повтор — снова новый подход
    ([0, 1], 0),           # верный ответ после ошибки сбрасывает счёт
    ([0, 1, 0], 1),
    ([0, 0, 1], 0),        # верный ответ на повторе после двух ошибок
    ([0, 0, 1, 0], 1),     # после него снова две попытки
    ([0, 1, 0, 0], 2),
    ([1, 0, 0, 0], 1),
], ids=_history_id)
def test_trailing_misses_counts_errors_of_current_attempt_only(kid, history, expected):
    conn, sid = kid
    with conn:
        conn.execute("DELETE FROM primary_attempt WHERE student_id = ?", (sid,))
        for ok in history:
            conn.execute("INSERT INTO primary_attempt (student_id, task_id, ok, given, created_at) VALUES (?, 'm3-01', ?, '', ?)",
                         (sid, ok, "2026-12-01T12:00:00"))
        assert primary.trailing_misses(conn, sid, "m3-01") == expected
        assert junior.trailing_misses(conn, sid, "m3-01") == expected     # младший путь считает так же


# ------------------------------------------------------------------ повтор после двух ошибок: снова две попытки
@pytest.mark.parametrize("days", [0, 1, 10], ids=["same-day", "next-day", "in-10-days"])
@pytest.mark.parametrize("subject,tid,wrong,right", CASES, ids=["generator", "static-number", "static-buttons"])
def test_retry_after_two_misses_keeps_second_attempt(client, monkeypatch, subject, tid, wrong, right, days):  # noqa: F811
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "retry-%s-%d" % (tid, days), grade=3)
    task = primary.get_task(tid)
    assert not any(primary.check(task, w) for w in wrong) and primary.check(task, right)
    url = "/u2/p/%s/%s" % (subject, tid)
    token = _csrf(client.get(url).text)

    # прошлый подход: две ошибки — ответ раскрыт
    _assert_almost(_post(client, url, token, wrong[0]))
    _assert_revealed(_post(client, url, token, wrong[1]), task)
    if days:
        # повтор по расписанию: прошлый подход давно, срок повтора пришёл — задание в плане дня
        with connect() as conn:
            _back_in_time(conn, sid, tid, days)
            plan = primary.today_plan(conn, sid, 3)
        assert [(it["id"], it["why"]) for it in plan["items"] if it["subject"] == subject] == [(tid, "повтори")]

    # повтор открывается как новое задание, и на нём снова две попытки
    _assert_new_task(client.get(url).text)
    _assert_almost(_post(client, url, token, wrong[0]))
    again = client.get(url).text
    assert _state(again) == ALMOST and 'class="jr-form"' in again          # перезагрузил — вторая попытка на месте
    _assert_revealed(_post(client, url, token, wrong[1]), task)

    # следующий повтор — то же: новое задание, а верный ответ на повторе — «Верно!»
    _assert_new_task(client.get(url).text)
    page = _post(client, url, token, right)
    assert _state(page) == RIGHT and task["explain"] in page and "Правильный ответ:" not in page
    _assert_new_task(client.get(url).text)


def test_one_open_miss_is_still_almost_after_days(client, monkeypatch):  # noqa: F811
    """Одна ошибка, подход брошен, через три дня открыл снова: «Почти!», следующий неверный ответ раскрывает итог."""
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "retry-one-miss", grade=3)
    task = primary.get_task("w3-01")
    url = "/u2/p/world/w3-01"
    token = _csrf(client.get(url).text)
    _assert_almost(_post(client, url, token, "Санкт-Петербург"))
    with connect() as conn:
        _back_in_time(conn, sid, "w3-01", 3)
    page = client.get(url).text
    assert _state(page) == ALMOST and 'class="jr-form"' in page and "Правильный ответ:" not in page
    _assert_revealed(_post(client, url, token, "Казань"), task)


def test_correct_answer_resets_the_count(client, monkeypatch):  # noqa: F811
    """Верный ответ между ошибками сбрасывает счёт: после него снова две попытки, и на повторе тоже."""
    _umedu(monkeypatch)
    _student(client, "retry-reset", grade=3)
    task = primary.get_task("m3-02")
    url = "/u2/p/math/m3-02"
    token = _csrf(client.get(url).text)
    for given in ("70", "71", "72"):                                  # ошибка, ошибка, верно
        page = _post(client, url, token, given)
        if given == "72":
            assert _state(page) == RIGHT and "Правильный ответ:" not in page
        elif given == "71":
            _assert_revealed(page, task)
        else:
            _assert_almost(page)
    _assert_new_task(client.get(url).text)
    _assert_almost(_post(client, url, token, "70"))                   # после верного — снова «Почти!»
    assert _state(_post(client, url, token, "72")) == RIGHT           # верным ответом подход закончен
    _assert_new_task(client.get(url).text)
    _assert_almost(_post(client, url, token, "70"))
    _assert_revealed(_post(client, url, token, "71"), task)           # вторая ошибка этого подхода
    assert _state(_post(client, url, token, "72")) == RIGHT           # верный ответ на повторе после двух ошибок


def test_hints_taken_on_retry_stay_after_first_retry_miss(client, monkeypatch):  # noqa: F811
    """Подсказки, взятые на повторе, после первой ошибки повтора остаются на странице; закрывает их вторая ошибка."""
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "retry-hints", grade=3)
    task = primary.get_task("m3-05")
    url = "/u2/p/math/m3-05"
    token = _csrf(client.get(url).text)
    _assert_almost(_post(client, url, token, "1"))
    _assert_revealed(_post(client, url, token, "2"), task)

    # повтор: две подсказки взяты на новой форме
    page = client.get(url).text
    _assert_new_task(page)
    assert "Подсказка 1" not in page
    client.post(url + "/hint", data={"csrf": token})
    page = client.post(url + "/hint", data={"csrf": token}).text
    assert "Подсказка 1" in page and "Подсказка 2" in page

    # первая ошибка повтора: «Почти!», подсказки не закрыты
    page = _post(client, url, token, "1")
    _assert_almost(page)
    assert "Подсказка 1" in page and "Подсказка 2" in page
    page = client.get(url).text
    assert _state(page) == ALMOST and "Подсказка 2" in page
    with connect() as conn:
        assert [tuple(r) for r in conn.execute(
            "SELECT level, closed_at IS NULL FROM hint_log WHERE student_id = ? AND task_id = 'm3-05' ORDER BY id",
            (sid,))] == [(1, 1), (2, 1)]

    # вторая ошибка повтора: ответ раскрыт, подсказки закрыты этим ответом
    page = _post(client, url, token, "2")
    _assert_revealed(page, task)
    assert "Подсказка 1" not in page and "Подсказка 2" not in page
    with connect() as conn:
        assert [tuple(r) for r in conn.execute(
            "SELECT level, closed_at IS NULL, ok FROM hint_log WHERE student_id = ? AND task_id = 'm3-05' ORDER BY id",
            (sid,))] == [(1, 0, 0), (2, 0, 0)]


# ------------------------------------------------------------------ младший путь 5–8 классов: тот же счётчик
def test_junior_path_retry_after_two_misses_keeps_second_attempt(client, monkeypatch):  # noqa: F811
    """5 класс: маршрут и счётчик общие с 3–4 классами — на повторе снова две попытки (генератор и статика)."""
    from app.db import connect
    _umedu_junior(monkeypatch)
    _join(client, 5, "retry5", "Тёма")
    sid = connect().execute("SELECT id FROM users WHERE username = 'retry5'").fetchone()[0]
    for tid, wrong, right in (("gen-j-jord-1", ("8", "34"), "25"), ("jm5dv-14", ("998", "997"), "996")):
        task = junior.get_task(tid)
        assert not any(junior.check(task, w) for w in wrong) and junior.check(task, right)
        url = "/u2/p/math/" + tid
        token = _csrf(client.get(url).text)
        _assert_almost(_post(client, url, token, wrong[0]))
        _assert_revealed(_post(client, url, token, wrong[1]), task)
        with connect() as conn:                                      # повтор на следующий день
            _back_in_time(conn, sid, tid, 1)
        _assert_new_task(client.get(url).text)
        _assert_almost(_post(client, url, token, wrong[0]))
        assert _state(client.get(url).text) == ALMOST
        _assert_revealed(_post(client, url, token, wrong[1]), task)
        assert _state(_post(client, url, token, right)) == RIGHT
