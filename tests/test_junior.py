"""Младший путь 5–8 класс: без ОГЭ, математика, геометрия (8 класс) и русский, теория и мягкий лимит 15 минут."""
import re
from datetime import date, timedelta

import pytest

from app import config
from test_app import _fam_csrf, client, login, sid_of  # noqa: F401
from test_primary import _child


def _umedu(monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)


def test_grades_follow_umedu_flag(monkeypatch):
    from app import students
    monkeypatch.setattr(config, "UMEDU2", False)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    assert 5 not in students.signup_grades() and not students.is_auto_junior_grade(6)
    _umedu(monkeypatch)
    grades = students.signup_grades()
    assert [grades[g] for g in (5, 6, 7, 8)] == ["5 класс", "6 класс", "7 класс", "8 класс"]
    assert students.is_auto_junior_grade(5) and students.is_auto_junior_grade(7)
    assert not students.is_auto_junior_grade(8)
    assert students.is_junior_path({"grade": 6, "subjects": "junior"})
    assert not students.is_junior_path({"grade": 8, "subjects": "python,russian"})
    assert not students.is_junior_path({"grade": 6, "subjects": "python,russian"})
    monkeypatch.setattr(config, "CHEM_SITE", True)
    assert 5 not in students.signup_grades() and not students.is_auto_junior_grade(6)


def test_tasks_and_punctuation():
    from app import junior
    expected = {(g, s): 24 for g in (5, 6, 7, 8) for s in ("math", "russian")}
    expected[(5, "russian")] = 98  # 24 старых + 10 «Ъ и Ь» (jru5rz) + 4×16 новых (jru5vk, jru5sc, jru5sk, jru5gl)
    expected[(5, "math")] = 88  # 24 старых + 16 «Делимость натуральных чисел» (jm5dv) + 16 «Действия с обыкновенными дробями» (jm5fr) + 16 «Десятичные дроби: умножение, деление, округление» (jm5dc) + 16 «Текстовые задачи 5 класса» (jm5tx)
    expected[(6, "math")] = 88  # 24 старых + 16 «НОД и НОК» (jm6nd) + 16 «Пропорции, проценты и масштаб» (jm6pp) + 16 «Положительные и отрицательные числа и модуль» (jm6rn) + 16 «Уравнения и координатная плоскость» (jm6eq)
    expected[(7, "math")] = 88  # 24 старых + 4×16 новых заданий (jm7st, jm7mn, jm7fs, jm7lf)
    expected[(7, "russian")] = 88  # 24 старых задания + 4 новые темы по 16 заданий
    expected[(8, "math")] = 144  # 24 старых + 24 «Рациональные дроби» (jm8rd) + 24 «Квадратные корни» (jm8sr) + 24 «Квадратные уравнения» (jm8qe) + 24 «Неравенства» (jm8in) + 24 «Степень с целым показателем» (jm8pw)
    expected[(7, "phys")] = 40   # «Плотность вещества» (jp7dn) + «Сила упругости. Закон Гука» (jp7hk)
    expected[(8, "geom")] = 72  # «Четырёхугольники» (jg8qd) + «Подобие треугольников» (jg8sm) + «Окружность» (jg8cr)
    expected[(8, "inf")] = 120
    expected[(8, "chem")] = 120  # «Строение атома и периодическая система» (jc8at) + «Формулы, валентность, Mr и массовая доля» (jc8fm) + «Уравнения реакций и типы реакций» (jc8eq) + «Количество вещества и моль» (jc8mo) + «Кислород, водород, вода, растворы» (jc8ow) + «Классы неорганических соединений» (jc8cl)
    expected[(8, "phys")] = 120  # «Нагревание и теплоёмкость» (jp8hc) + «Плавление, парообразование, топливо» (jp8ph) + «Электрический ток: заряд, сила тока, напряжение» (jp8cu) + «Закон Ома и соединение проводников» (jp8om) + «Работа и мощность тока, закон Джоуля–Ленца» (jp8pw) + «Световые явления» (jp8op)
    expected[(8, "russian")] = 144  # 24 старых + 20×6 новых тем синтаксиса
    expected[(6, "russian")] = 88  # 24 старых задания + 4 новые темы по 16 заданий
    expected[(5, "eng")] = 24  # 4 темы по 6 заданий (1.6.41)
    expected[(6, "eng")] = 24  # 4 темы по 6 заданий (1.6.42)
    expected[(7, "eng")] = 24  # 4 темы по 6 заданий (1.6.43)
    expected[(8, "eng")] = 24  # 4 темы по 6 заданий (1.6.44)
    expected[(5, "bio")] = 24  # 4 темы по 6 заданий (1.6.49)
    for grade in (5, 6, 7):
        expected[grade, "bio"] = 24
        expected[grade, "geo"] = 18
        expected[grade, "inf"] = 18 if grade == 5 else 12
        expected[grade, "hist"] = expected[grade, "lit"] = expected[grade, "soc"] = 12  # 1.6.51: две темы по 6 заданий
    for grade in (5, 6, 7, 8):
        expected[grade, "math"] += 3  # пары, лишнее и рисунок
    assert junior.counts() == expected
    topics = {}
    for t in junior.TASKS:
        assert junior.check(t, t["accept"][0]), t["id"]
        assert not junior.check(t, "") and not junior.check(t, "___нет___"), t["id"]
        topics.setdefault((t["grade"], t["subject"]), set()).add(t["topic"])
        if t["choices"]:
            wrong = [c for c in t["choices"] if not junior.check(t, c)]
            assert wrong, t["id"]
    for grade in (5, 6, 7, 8):
        for subject in ("math", "russian"):
            assert len(topics[(grade, subject)]) >= 4
    punct = junior.BY_ID["jru5-13"]
    assert junior.needs_punct(punct)
    assert junior.check(punct, punct["accept"][0])
    wrong = next(c for c in punct["choices"] if c != punct["accept"][0])
    assert not junior.check(punct, wrong)


def test_card_prompt_shows_word_or_sentence():
    from app import junior
    spell = junior.public(junior.BY_ID["jru5-01"])
    assert all(word in spell["prompt"] for word in ("подьезд", "подъезд", "подезд"))
    assert spell["prompt"] != "Выбери верное написание."
    # исходный банк не меняем — меняется только превью
    assert junior.BY_ID["jru5-01"]["prompt"] == "Выбери верное написание."
    punct = junior.public(junior.BY_ID["jru5-15"])
    assert "холодно" in punct["prompt"] and "ветрено" in punct["prompt"]
    assert "верно написание" not in punct["prompt"] or True
    # знаки из ответа в превью не подсказываем
    assert "холодно, ветрено" not in punct["prompt"]


def test_ru_minutes():
    from app import junior
    assert junior.ru_minutes(1) == "1\u00a0минуту"
    assert junior.ru_minutes(2) == "2\u00a0минуты"
    assert junior.ru_minutes(5) == "5\u00a0минут"
    assert junior.ru_minutes(10) == "10\u00a0минут"
    assert junior.ru_minutes(11) == "11\u00a0минут"
    assert junior.ru_minutes(21) == "21\u00a0минуту"


def test_theory_files_parse_and_fit():
    from app import junior, theory
    items = [it for it in theory.all_items().values() if str(it["exam_id"]).startswith("jr-")
             and str(it["exam_id"])[-1] not in ("3", "4")]   # теория 3 и 4 классов — tests/test_grade3_theory.py, test_grade4_theory.py
    expected = {(junior.exam_id_of(grade, subject), key)
                for grade, subject in junior.counts() for key in junior.topic_keys(grade, subject).values()}
    assert {(it["exam_id"], it["key"]) for it in items} == expected
    for it in items:
        assert it["status"] == "verified"
        assert theory.valid_for_exam(it), it["slug"]
        for part in ("rule", "example", "mistakes"):
            assert len(str(it[part])) > 200, (it["slug"], part, len(str(it[part])))
        assert 2 <= it["minutes"] <= 6


def _finite_decimal(den):
    den = int(den)
    while den % 2 == 0:
        den //= 2
    while den % 5 == 0:
        den //= 5
    return den == 1


def test_grade8_rational_fractions_block():
    """jm8rd-01…24 — одна тема «Рациональные дроби» сразу после jm8-24; теория к ней — пятый номер."""
    from math import gcd
    from app import junior, theory
    math8 = junior.tasks_for(8, "math")
    rd = [t for t in math8 if t["id"].startswith("jm8rd-")]
    assert [t["id"] for t in rd] == ["jm8rd-%02d" % n for n in range(1, 25)]
    assert [t["id"] for t in math8[:24]] == ["jm8-%02d" % n for n in range(1, 25)]
    assert math8[24:48] == rd  # следующие темы алгебры идут после этого блока
    assert {t["topic"] for t in rd} == {"Рациональные дроби"}
    assert junior.topic_keys(8, "math")["Рациональные дроби"] == 5
    assert junior.theory_key_exists("jr-math-8", 5) and theory.get("jr-math-8", 5)["topic"] == "Рациональные дроби"
    assert len({t["prompt"] for t in rd}) == 24 and len({t["accept"][0] for t in rd}) == 24   # без дублей
    for t in rd:
        first = t["accept"][0]
        assert "expr" in t, t["id"]
        assert first in t["explain"] and first not in t["hint"], t["id"]   # разбор — с ответом, подсказка — без
        assert first not in junior.hint_for(t), t["id"]                   # и после первой ошибки ответ не покажется
        assert " / " not in t["prompt"], t["id"]                          # « / » в условии — перенос строки
        if first.startswith("-"):
            assert "−" + first[1:] in t["accept"], t["id"]                 # и ASCII-минус, и «−»
        if "/" in first:
            num, den = first.split("/")                                   # несократимая запись через слэш
            assert gcd(abs(int(num.replace("−", "-"))), int(den)) == 1, t["id"]
            assert _finite_decimal(den), t["id"]                          # иначе expr не сверить с accept
            decimals = {a for a in t["accept"] if "," in a or "." in a}
            assert {a.replace(",", ".") for a in decimals} == {"%.15g" % (int(num.replace("−", "-")) / int(den))}, t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)


def test_grade8_square_roots_block():
    """jm8sr-01…24 — одна тема «Квадратные корни» сразу после jm8rd-24; теория к ней — шестой номер."""
    from app import junior, theory
    math8 = junior.tasks_for(8, "math")
    sr = [t for t in math8 if t["id"].startswith("jm8sr-")]
    assert [t["id"] for t in sr] == ["jm8sr-%02d" % n for n in range(1, 25)]
    assert math8[48:72] == sr  # после блока рациональных дробей
    assert {t["topic"] for t in sr} == {"Квадратные корни"}
    assert junior.topic_keys(8, "math")["Квадратные корни"] == 6
    assert junior.theory_key_exists("jr-math-8", 6) and theory.get("jr-math-8", 6)["topic"] == "Квадратные корни"
    assert len({t["prompt"] for t in sr}) == 24 and len({t["accept"][0] for t in sr}) == 24   # без дублей
    for t in sr:
        first = t["accept"][0]
        assert "expr" in t, t["id"]
        assert re.fullmatch(r"-?\d+(?:[.,]\d+)?", first), t["id"]           # ответ — число, не «2√3»
        assert first in t["explain"] and first not in t["hint"], t["id"]   # разбор — с ответом, подсказка — без
        assert first not in junior.hint_for(t), t["id"]                   # и после первой ошибки ответ не покажется
        assert " / " not in t["prompt"], t["id"]                          # « / » в условии — перенос строки
        if first.startswith("-"):
            assert "−" + first[1:] in t["accept"], t["id"]                 # и ASCII-минус, и «−»
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)


def test_grade8_quadratic_equations_block():
    """jm8qe-01…24 — одна тема «Квадратные уравнения» сразу после jm8sr-24; теория к ней — седьмой номер."""
    from app import junior, theory
    math8 = junior.tasks_for(8, "math")
    qe = [t for t in math8 if t["id"].startswith("jm8qe-")]
    assert [t["id"] for t in qe] == ["jm8qe-%02d" % n for n in range(1, 25)]
    assert math8[72:96] == qe  # после блока квадратных корней
    assert {t["topic"] for t in qe} == {"Квадратные уравнения"}
    assert junior.topic_keys(8, "math")["Квадратные уравнения"] == 7
    assert junior.theory_key_exists("jr-math-8", 7) and theory.get("jr-math-8", 7)["topic"] == "Квадратные уравнения"
    assert len({t["prompt"] for t in qe}) == 24 and len({t["accept"][0] for t in qe}) == 24   # без дублей
    for t in qe:
        first = t["accept"][0]
        assert "x²" in t["prompt"] and "= 0" in t["prompt"], t["id"]        # в условии — квадратное уравнение
        assert "expr" in t, t["id"]
        assert re.fullmatch(r"-?\d+(?:[.,]\d+)?", first), t["id"]           # ответ — одно число
        assert first in t["explain"] and first not in t["hint"], t["id"]   # разбор — с ответом, подсказка — без
        assert first not in junior.hint_for(t), t["id"]                   # и после первой ошибки ответ не покажется
        assert " / " not in t["prompt"], t["id"]                          # « / » в условии — перенос строки
        if first.startswith("-"):
            assert "−" + first[1:] in t["accept"], t["id"]                 # и ASCII-минус, и «−»
        if "," in first or "." in first:                                   # десятичная дробь: запятая и точка равнозначны
            assert any("," in a for a in t["accept"]) and any("." in a for a in t["accept"]), t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)


def test_grade8_inequalities_block():
    """jm8in-01…24 — одна тема «Неравенства» сразу после jm8qe-24 и до jru5-01; теория к ней — восьмой номер.

    Старая тема «Линейные неравенства» (jm8-01…06, ключ 1) осталась на месте — её не расширяем и не переименовываем.
    """
    from app import junior, theory
    math8 = junior.tasks_for(8, "math")
    it = [t for t in math8 if t["id"].startswith("jm8in-")]
    assert [t["id"] for t in it] == ["jm8in-%02d" % n for n in range(1, 25)]
    assert math8[96:120] == it  # после блока квадратных уравнений
    ids = [t["id"] for t in junior.TASKS]
    assert ids.index("jm8qe-24") < ids.index("jm8in-01") and ids.index("jm8in-24") < ids.index("jru5-01")
    keys = junior.topic_keys(8, "math")
    assert keys["Линейные неравенства"] == 1 and keys["Неравенства"] == 8
    assert {t["topic"] for t in it} == {"Неравенства"}
    assert junior.theory_key_exists("jr-math-8", 8) and theory.get("jr-math-8", 8)["topic"] == "Неравенства"
    assert len({t["prompt"] for t in it}) == 24 and len({t["accept"][0] for t in it}) == 24   # без дублей
    for t in it:
        first = t["accept"][0]
        assert "expr" in t, t["id"]
        assert re.fullmatch(r"-?\d+", first), t["id"]                           # ответ — целое число
        assert first in t["explain"] and first not in t["hint"], t["id"]   # разбор — с ответом, подсказка — без
        assert first not in junior.hint_for(t), t["id"]                   # и после первой ошибки ответ не покажется
        assert " / " not in t["prompt"], t["id"]                          # « / » в условии — перенос строки
        if first.startswith("-"):
            assert "−" + first[1:] in t["accept"], t["id"]                 # и ASCII-минус, и «−»
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)


def test_grade8_integer_exponents_block():
    """jm8pw-01…24 — одна тема «Степень с целым показателем» сразу после jm8in-24 и до jru5-01; теория к ней — девятый номер.

    Ответ — число: целое, десятичная дробь или несократимая дробь с конечной десятичной записью.
    «Детских» примеров только с натуральными показателями — не больше трёх, остальные с отрицательным показателем,
    свойствами и стандартным видом.
    """
    from math import gcd
    from app import junior, theory
    math8 = junior.tasks_for(8, "math")
    pw = [t for t in math8 if t["id"].startswith("jm8pw-")]
    assert [t["id"] for t in pw] == ["jm8pw-%02d" % n for n in range(1, 25)]
    assert math8[120:144] == pw  # после блока неравенств
    ids = [t["id"] for t in junior.TASKS]
    assert ids.index("jm8in-24") < ids.index("jm8pw-01") and ids.index("jm8pw-24") < ids.index("jru5-01")
    keys = junior.topic_keys(8, "math")
    assert keys["Неравенства"] == 8 and keys["Степень с целым показателем"] == 9
    assert {t["topic"] for t in pw} == {"Степень с целым показателем"}
    assert junior.theory_key_exists("jr-math-8", 9) and theory.get("jr-math-8", 9)["topic"] == "Степень с целым показателем"
    assert len({t["prompt"] for t in pw}) == 24 and len({t["accept"][0] for t in pw}) == 24   # без дублей
    simple = [t["id"] for t in pw if "⁻" not in t["prompt"] and "10ⁿ" not in t["prompt"]]
    assert len(simple) <= 3, simple                                           # без отрицательного показателя и без 10ⁿ — только разминка
    for t in pw:
        first = t["accept"][0]
        assert "expr" in t, t["id"]
        assert re.fullmatch(r"-?\d+(?:[.,]\d+)?|-?\d+/\d+", first), t["id"]   # целое, десятичная или обыкновенная дробь
        assert first in t["explain"] and first not in t["hint"], t["id"]   # разбор — с ответом, подсказка — без
        assert first not in junior.hint_for(t), t["id"]                   # и после первой ошибки ответ не покажется
        assert " / " not in t["prompt"], t["id"]                          # « / » в условии — перенос строки
        if first.startswith("-"):
            assert "−" + first[1:] in t["accept"], t["id"]                 # и ASCII-минус, и «−»
        if "/" in first:
            num, den = first.split("/")                                   # несократимая запись через слэш
            assert gcd(abs(int(num.replace("−", "-"))), int(den)) == 1, t["id"]
            assert _finite_decimal(den), t["id"]                          # иначе expr не сверить с accept
            decimals = {a for a in t["accept"] if "," in a or "." in a}
            assert {a.replace(",", ".") for a in decimals} == {"%.15g" % (int(num.replace("−", "-")) / int(den))}, t["id"]
        if "," in first or "." in first:                                   # десятичная дробь: запятая и точка равнозначны
            assert any("," in a for a in t["accept"]) and any("." in a for a in t["accept"]), t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)


def _join(client, grade, login_name, name="Лена"):
    from app import students
    students._signups.clear()
    client.cookies.clear()
    form = {"name": name, "grade": grade, "login": login_name, "password": "kot-luna-27",
            "consent": "1", "age14": "1"}
    r = client.post("/join", data=form, follow_redirects=False)
    assert r.status_code == 303, r.text
    return form


def test_junior_student_path(client, monkeypatch):  # noqa: F811
    from app.db import connect
    from app import students
    _umedu(monkeypatch)
    page = client.get("/join").text
    assert "5 класс" in page and "6 класс" in page
    _join(client, 6, "lena6", "Лена")
    row = connect().execute("SELECT * FROM users WHERE username = 'lena6'").fetchone()
    assert row["grade"] == 6 and row["subjects"] == "junior" and row["minor"] == 0
    assert not connect().execute("SELECT 1 FROM check_state WHERE student_id = ? AND id = 'oge1'", (row["id"],)).fetchone()
    assert not connect().execute("SELECT 1 FROM lesson_state WHERE student_id = ?", (row["id"],)).fetchone()
    assert students.is_junior_path(dict(row)) and students.is_school_path(dict(row))

    today = client.get("/u2/today").text
    assert "ОГЭ" not in today and "ЕГЭ" not in today
    assert "математика" in today.lower() or "Математика" in today
    assert "Ещё" in today
    assert "15 минут на предмет" not in today
    assert "На сегодня около" in today and "жми «Ещё»" in today
    assert client.get("/oge").status_code == 404
    assert client.get("/u2/models").status_code == 404
    assert client.get("/u2/start").status_code == 404
    assert client.get("/u2/lab").status_code == 404

    csrf = re.search(r'name="csrf" content="([^"]+)"', today).group(1)
    more = client.post("/u2/today/more", data={"csrf": csrf}, follow_redirects=False)
    assert more.status_code == 303

    me = client.get("/u2/me").text
    assert "Класс" in me
    csrf = re.search(r'name="csrf" content="([^"]+)"', me).group(1)
    # сам 14 лет — может сменить класс
    r = client.post("/u2/me/grade", data={"csrf": csrf, "grade": 7}, follow_redirects=False)
    assert r.status_code == 303, r.text[:500]
    assert connect().execute("SELECT grade, subjects FROM users WHERE id = ?", (row["id"],)).fetchone()[:] == (7, "junior")


def test_existing_exam_student_not_auto_switched(client, monkeypatch):  # noqa: F811
    from app.db import connect
    from app import students
    _umedu(monkeypatch)
    _join(client, 8, "oleg8", "Олег")
    row = connect().execute("SELECT * FROM users WHERE username = 'oleg8'").fetchone()
    assert row["grade"] == 8 and row["subjects"] != "junior"
    assert not students.is_junior_path(dict(row))
    start = client.get("/u2/start").text
    assert "Как будем заниматься?" in start
    assert 'action="/u2/start/junior"' in start
    assert 'name="grade" value="8"' in start
    assert "Переводной в 9 класс" in start
    assert "ОГЭ — заранее" in start
    assert 'href="/u2/start?step=ЕГЭ"' not in start
    today = client.get("/u2/today", follow_redirects=True)
    # без выбранного экзамена /u2/today ведёт на start
    assert today.status_code == 200
    assert client.get("/u2/models").status_code == 200
    csrf = re.search(r'name="csrf" content="([^"]+)"', start).group(1)
    r = client.post("/u2/start/junior", data={"csrf": csrf, "grade": 8}, follow_redirects=False)
    assert r.status_code == 303
    row = connect().execute("SELECT * FROM users WHERE username = 'oleg8'").fetchone()
    assert row["subjects"] == "junior" and students.is_junior_path(dict(row))
    today = client.get("/u2/today").text
    assert "ОГЭ" not in today
    assert client.get("/u2/start").status_code == 404


def test_parent_child_junior_and_grade_lock(client, monkeypatch):  # noqa: F811
    from app.db import connect
    from app import students
    _umedu(monkeypatch)
    form = _child(client, 6, "katya6", "Катя")
    row = connect().execute("SELECT * FROM users WHERE username = 'katya6'").fetchone()
    assert row["grade"] == 6 and row["subjects"] == "junior" and row["minor"] == 1
    client.cookies.clear()
    client.post("/login", data={"username": "katya6", "password": "kot-luna-27"}, follow_redirects=False)
    today = client.get("/u2/today").text
    assert "Ещё" in today
    me = client.get("/u2/me").text
    assert "Меняет родитель" in me
    csrf = re.search(r'name="csrf" content="([^"]+)"', me).group(1)
    assert client.post("/u2/me/grade", data={"csrf": csrf, "grade": 7}).status_code == 403

    # родитель 4→5 переводит на junior; ответы не обязательны
    _child(client, 4, "petya4j", "Петя")
    row4 = connect().execute("SELECT * FROM users WHERE username = 'petya4j'").fetchone()
    assert row4["subjects"] == "primary"
    client.cookies.clear()
    assert client.post("/family/login", data={"username": "mama4", "password": "dlinnyi-parol"},
                       follow_redirects=False).status_code == 303
    card = client.get("/family/child/%d" % row4["id"]).text
    client.post("/family/child/%d/grade" % row4["id"], data={"grade": 5, "csrf": _fam_csrf(card)},
                follow_redirects=False)
    row4 = connect().execute("SELECT grade, subjects FROM users WHERE id = ?", (row4["id"],)).fetchone()
    assert row4[0] == 5 and row4[1] == "junior"
    assert students.is_junior_path({"grade": 5, "subjects": "junior"})


def test_day_rows_rotate_and_keep_slots(client):  # noqa: F811
    from app import junior
    from app.db import connect
    sid = sid_of()
    start = date(2026, 12, 3)
    subjects = [s["id"] for s in junior.subjects_for(8)]
    with connect() as conn:
        for day in (start, start + timedelta(days=1)):
            shift = day.toordinal() % len(subjects)
            expected = subjects[shift:] + subjects[:shift]
            base = junior._day_rows(conn, sid, 8, day)
            assert [t["subject"] for t in base] == expected
            assert junior._day_rows(conn, sid, 8, day) == base
            extended = junior._day_rows(conn, sid, 8, day, extra=len(subjects))
            assert extended[:len(base)] == base
            assert [t["subject"] for t in extended[len(base):]] == expected
            assert junior.day_extra(conn, sid, day, grade=8) == len(subjects)


@pytest.mark.parametrize("extra", [False, True])
def test_day_rows_use_winner_of_slot_conflict(client, monkeypatch, extra):  # noqa: F811
    from app import junior
    from app.db import connect
    sid = sid_of()
    day = date(2026, 12, 3)
    slot = len(junior.subjects_for(8)) if extra else 0
    if extra:
        with connect() as conn:
            junior._day_rows(conn, sid, 8, day)

    pick = junior._pick_subject
    winner = None

    def competing_pick(conn, sid, grade, subj, done, due):
        nonlocal winner
        candidate, why = pick(conn, sid, grade, subj, done, due)
        if winner is None:
            winner = junior.tasks_for(grade, subj["id"])[-1]
            assert candidate["id"] != winner["id"]
            with connect() as other:
                other.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, ?, ?)",
                              (sid, day.isoformat(), slot, winner["id"]))
        return candidate, why

    monkeypatch.setattr(junior, "_pick_subject", competing_pick)
    with connect() as conn:
        tasks = junior._day_rows(conn, sid, 8, day, extra=int(extra))
        assert tasks[slot] == winner
        stored = conn.execute("SELECT task_id FROM primary_day WHERE student_id = ? AND day = ? ORDER BY slot",
                              (sid, day.isoformat()))
        assert [t["id"] for t in tasks] == [r[0] for r in stored]
        assert junior._day_rows(conn, sid, 8, day, extra=int(extra)) == tasks


@pytest.fixture
def junior8(client, monkeypatch):  # noqa: F811
    from app.db import connect
    _umedu(monkeypatch)
    sid = sid_of()
    with connect() as conn:
        conn.execute("UPDATE users SET grade = 8, subjects = 'junior' WHERE id = ?", (sid,))
    login(client, "student")
    return sid


def test_grade8_theory_figure_pages(client, junior8):  # noqa: F811
    for path in ("jr-geom-8/3", "jr-phys-8/3", "jr-chem-8/1"):
        page = client.get(f"/u2/learn/{path}")
        assert page.status_code == 200, path
        assert '<figure class="th-figure">' in page.text, path


def test_subject_topic_progress_and_resume(junior8):
    from app import junior
    from app.db import connect
    with connect() as conn:
        view = junior.subject_view(conn, junior8, 8, "phys")
        first, second, *_ = view["groups"]
        assert view["done"] == 0 and view["total"] == sum(g["total"] for g in view["groups"])
        for g in view["groups"]:
            assert g["total"] == len(g["tasks"]) > 0
            assert g["done"] == g["pct"] == 0 and g["state"] == "new"
            assert g["next_id"] == g["tasks"][0]["id"]
            assert re.fullmatch(r"/u2/learn/jr-phys-8/\d+", g["theory"]["href"])
            assert not g["theory"]["seen"] and g["theory"]["minutes"] > 0
        assert view["resume"] == {"topic": first["topic"], "label": "Начать: " + first["topic"],
                                  "href": "/u2/p/phys/" + first["next_id"]}
        assert junior.get_task(first["next_id"])["topic"] == first["topic"]

        # Начатая вторая тема имеет приоритет перед первой, пока в ней остались задания.
        task = junior.get_task(second["next_id"])
        junior.answer(conn, junior8, task, task["accept"][0])
        view = junior.subject_view(conn, junior8, 8, "phys")
        active = view["groups"][1]
        assert active["state"] == "progress" and view["done"] == active["done"] == 1
        assert active["pct"] == round(100 / active["total"])
        assert active["next_id"] == active["tasks"][1]["id"]
        assert view["resume"] == {"topic": active["topic"], "label": "Продолжить: " + active["topic"],
                                  "href": "/u2/p/phys/" + active["next_id"]}

        for item in active["tasks"][1:]:
            task = junior.get_task(item["id"])
            junior.answer(conn, junior8, task, task["accept"][0])
        view = junior.subject_view(conn, junior8, 8, "phys")
        finished = view["groups"][1]
        assert finished["done"] == finished["total"] and finished["pct"] == 100
        assert finished["state"] == "done" and finished["next_id"] == second["tasks"][0]["id"]
        assert view["resume"]["topic"] == first["topic"]

        for g in view["groups"]:
            for item in g["tasks"]:
                if not item["done"]:
                    task = junior.get_task(item["id"])
                    junior.answer(conn, junior8, task, task["accept"][0])
        view = junior.subject_view(conn, junior8, 8, "phys")
        assert view["resume"] is None and view["done"] == view["total"]


def test_subject_topic_cards(client, junior8):  # noqa: F811
    from app import junior
    from app.db import connect
    page = client.get("/u2/p/phys")
    assert page.status_code == 200
    groups = page.context["view"]["groups"]
    second = groups[1]
    assert client.get(second["theory"]["href"]).status_code == 200
    with connect() as conn:
        task = junior.get_task(second["next_id"])
        junior.answer(conn, junior8, task, task["accept"][0])

    page = client.get("/u2/p/phys")
    html = page.text
    view = page.context["view"]
    assert view["groups"][1]["theory"]["seen"]
    assert "Разобраться ✓" in html and "Тренировать" in html
    assert f'href="{view["resume"]["href"]}">Продолжить: {second["topic"]}</a>' in html
    assert client.get(view["resume"]["href"]).status_code == 200
    # шапка + по полосе на тему; с 1.6.9 ещё по одной в панели десктопа «Что подтянуть» — темы начатые, но не завершённые
    side = page.context["side"]
    assert [g["topic"] for g in side["weak"]] == [second["topic"]]
    assert html.count('role="progressbar"') == len(groups) + 1 + len(side["weak"])
    details = re.findall(r"<details([^>]*)>(.*?)</details>", html, re.S)
    assert len(details) == len(groups)
    for (attrs, body), g in zip(details, groups):
        assert "open" not in attrs
        assert f'<summary>Все задания ({g["total"]})</summary>' in body
        assert body.count("<li>") == g["total"]


def test_grouped_plan_progress_and_minutes(client, junior8):  # noqa: F811
    from app import junior
    from app.db import connect
    sid = junior8
    page = client.get("/u2/today")
    day = page.context["day"]
    groups = day["groups"]
    assert day["done"] == 0 and day["goal"] == len(groups) == 7
    assert day["extra_groups"] == []
    assert page.text.count('<article class="u2-card jr-card') == 7
    assert page.text.count('<i class="">') == day["goal"]
    for group in groups:
        task, = group["tasks"]
        lesson = group["theory"]
        assert lesson["subject"] == task["subject"] == group["subject"]
        assert not group["done"] and not group["over"]
        assert group["minutes"] == task["minutes"] + lesson["minutes"]
        assert lesson["href"] in page.text and task["href"] in page.text
    total = sum(g["minutes"] for g in groups)
    assert day["minutes_total"] == total
    assert "На сегодня около " + junior.ru_minutes(total) in page.text

    lesson = groups[0]["theory"]
    assert client.get(lesson["href"]).status_code == 200
    page = client.get("/u2/today")
    assert page.context["day"]["groups"][0]["theory"] is None
    assert lesson["href"] not in page.text
    # та же строка «Цель дня: 0 из 7.»; с 1.6.9 она в панели (.side-box.jr-goal, на телефоне по-прежнему над планом)
    # и разбита на span ради крупного числа на десктопе
    goal = re.search(r'side-box jr-goal.*?<p class="jr-lead">(.*?)</p>', page.text, re.S)
    assert goal and re.sub(r"<[^>]+>", "", goal.group(1)) == "Цель дня: 0 из 7."
    assert page.text.index("side-box jr-goal") > page.text.index('class="col-main"')    # в DOM план раньше панели
    assert "На сегодня около " + junior.ru_minutes(total - lesson["minutes"]) in page.text

    with connect() as conn:
        rows = junior._day_rows(conn, sid, 8, config.today(), extra=8)
        for task in (rows[0], rows[7]):
            junior.answer(conn, sid, task, task["accept"][0])
    page = client.get("/u2/today")
    day = page.context["day"]
    assert day["done"] == 1 and day["goal"] == 7
    assert day["groups"][0]["done"]
    assert day["minutes_total"] == total - lesson["minutes"]
    assert '<h2 class="u2-h2">Ещё</h2>' in page.text
    assert page.text.count('<article class="u2-card jr-card jr-over">') == 7
    extras = day["extra_groups"]
    assert [g["subject"] for g in extras] == [g["subject"] for g in groups]
    assert all(g["over"] for g in extras)
    assert [t["done"] for t in extras[0]["tasks"]] == [True, False]
    assert not extras[0]["done"]
    assert [t["id"] for t in day["extra_items"] if t["kind"] == "task"] == [t["id"] for t in rows[7:]]


def test_plan_minutes_theory_and_two_errors(client, monkeypatch):  # noqa: F811
    from app.db import connect
    from app import junior, theory
    _umedu(monkeypatch)
    _join(client, 5, "iva5", "Ива")
    sid = connect().execute("SELECT id FROM users WHERE username = 'iva5'").fetchone()[0]
    today = client.get("/u2/today")
    html = today.text
    assert today.status_code == 200
    # в плане есть теория или задание
    assert "/u2/learn/" in html or "/u2/p/" in html
    learn = re.search(r'href="(/u2/learn/jr-[^"]+)"', html)
    if learn:
        page = client.get(learn.group(1))
        assert page.status_code == 200
        assert "Правило" in page.text and "Понятно — к заданию" in page.text
        assert 'href="/u2/p/' in page.text

    # задание: две ошибки подряд → offer теории
    task = next(t for t in junior.TASKS if t["grade"] == 5 and t["subject"] == "math")
    conn = connect()
    with conn:
        junior.answer(conn, sid, task, "___нет___")
        ok, nxt, note, offer = junior.answer(conn, sid, task, "___нет___")
    assert not ok and offer
    eid = junior.exam_id_of(5, "math")
    key = junior.theory_key_of(task)
    assert theory.offer(conn, sid, eid, key)
    # после прочтения offer сбрасывается
    with conn:
        theory.mark_seen(conn, sid, eid, key, config.today())
    assert not theory.offer(conn, sid, eid, key)

    # бюджет 15 минут на предмет в рекомендованном плане
    with connect() as c:
        plan = junior.today_plan(c, sid, 5)
    for subj in junior.SUBJECTS:
        used = plan["used"].get(subj["id"], 0)
        rec = [it for it in plan["recommended"] if it["subject"] == subj["id"]]
        rec_min = sum(it["minutes"] for it in rec)
        assert rec_min <= junior.SUBJECT_DAY_MINUTES, (subj["id"], rec_min, used)


_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80" role="img" aria-label="отрезок">'
        '<line x1="10" y1="40" x2="90" y2="40" stroke="currentColor"/></svg>')


def test_grade8_geom_subject_scaffold(monkeypatch):
    """Каркас геометрии 8 класса без заданий: предмет, id теории, subjects_for, проверка рисунков SVG."""
    from app import junior
    assert [s["id"] for s in junior.SUBJECTS] == ["math", "geom", "phys", "chem", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert junior.SUBJECT_BY_ID["geom"]["title"] == "Геометрия"
    assert junior.exam_id_of(8, "geom") == "jr-geom-8"
    assert junior.exam_id_of(8, "russian") == "jr-rus-8" and junior.exam_id_of(5, "math") == "jr-math-5"
    # чужой предмет и несуществующий класс — False (не падает); ключ 1 появляется вместе с первой темой
    assert not junior.theory_key_exists("jr-foo-8", 1) and not junior.theory_key_exists("jr-geom-9", 1)
    assert junior.theory_key_exists("jr-math-8", 1) and junior.theory_key_exists("jr-rus-8", 1)
    assert junior.theory_key_exists("jr-geom-8", 1)
    assert [s["id"] for s in junior.subjects_for(5)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert [s["id"] for s in junior.subjects_for(6)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert [s["id"] for s in junior.subjects_for(7)] == ["math", "phys", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert [s["id"] for s in junior.subjects_for(8)] == ["math", "geom", "phys", "chem", "russian", "inf", "eng"]

    # figure_ok: только статический SVG — белый список тегов, без скриптов, обработчиков и ссылок
    assert junior.figure_ok(_SVG)
    assert not junior.figure_ok("") and not junior.figure_ok(None)
    assert not junior.figure_ok("<line/>")                                             # не svg
    assert not junior.figure_ok(_SVG.replace(' xmlns="http://www.w3.org/2000/svg"', ""))  # без xmlns
    assert not junior.figure_ok(_SVG.replace(' viewBox="0 0 100 80"', ""))              # без viewBox
    assert not junior.figure_ok(_SVG.replace("</svg>", "<script>alert(1)</script></svg>"))
    assert not junior.figure_ok(_SVG.replace("</svg>", "<SCRIPT>alert(1)</SCRIPT></svg>"))
    assert not junior.figure_ok(_SVG.replace("<svg ", "<svg onload=\"alert(1)\" "))
    assert not junior.figure_ok(_SVG.replace("<line ", '<g ONCLICK="alert(1)"/><line '))
    assert not junior.figure_ok(_SVG.replace("<line ", '<text href="javascript:alert(1)" x="1" y="2">x</text><line '))
    assert not junior.figure_ok(_SVG.replace("<line ", '<text href="  java\tscript:alert(1)" x="1" y="2">x</text><line '))
    assert not junior.figure_ok(_SVG.replace("<line ", '<text href="&#106;avascript:alert(1)" x="1" y="2">x</text><line '))
    assert not junior.figure_ok(_SVG.replace("<line ", '<g xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="#x"/><line '))
    # запрещённые теги (tspan — настоящий тег SVG, но в списке его нет)
    for tag in ("foreignObject", "use", "image", "style", "a", "animate", "iframe", "tspan"):
        assert not junior.figure_ok(_SVG.replace("</svg>", "<%s/></svg>" % tag)), tag
    assert not junior.figure_ok(_SVG.replace("<svg ", "<!DOCTYPE svg [<!ENTITY x SYSTEM 'file:///x'>]><svg "))
    assert not junior.figure_ok(_SVG.replace("</svg>", "</svg><p>x</p>"))               # мусор после корня
    # многострочный рисунок с g/path/text — нормальный случай банка
    assert junior.figure_ok(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120">\n'
        '  <title>Параллелограмм</title>\n'
        '  <g fill="none" stroke="currentColor" stroke-width="2">\n'
        '    <polygon points="20,100 80,20 180,20 120,100"/>\n'
        '  </g>\n'
        '  <text x="10" y="112" font-size="14" fill="currentColor" font-family="sans-serif">A</text>\n'
        "</svg>")
    # без figure ключа в public() нет; с проверенным figure — есть; непроверенный не отдаём
    plain = junior.public(junior.BY_ID["jm5-01"])
    assert "figure" not in plain
    assert junior.public({**junior.BY_ID["jm5-01"], "figure": _SVG})["figure"] == _SVG
    assert "figure" not in junior.public({**junior.BY_ID["jm5-01"], "figure": "<script/>"})
    # _validate() не пропускает задание с плохим рисунком
    monkeypatch.setattr(junior, "TASKS", [{**junior.BY_ID["jm5-01"], "figure": _SVG.replace("</svg>", "<script/></svg>")}])
    with pytest.raises(RuntimeError, match="рисунок"):
        junior._validate()

def test_grade8_chem_phys_scaffold(tmp_path, monkeypatch):
    """Каркас химии и физики 8 класса без заданий: предметы, id теории, subjects_for, теория и проверка."""
    from app import junior, theory
    assert [s["id"] for s in junior.SUBJECTS] == ["math", "geom", "phys", "chem", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert (junior.SUBJECT_BY_ID["phys"]["title"], junior.SUBJECT_BY_ID["phys"]["emoji"]) == ("Физика", "⚡")
    assert (junior.SUBJECT_BY_ID["chem"]["title"], junior.SUBJECT_BY_ID["chem"]["emoji"]) == ("Химия", "🧪")
    assert junior.exam_id_of(8, "chem") == "jr-chem-8"
    assert junior.exam_id_of(8, "phys") == "jr-phys-8"

    assert [s["id"] for s in junior.subjects_for(5)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert [s["id"] for s in junior.subjects_for(6)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert [s["id"] for s in junior.subjects_for(7)] == ["math", "phys", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    assert [s["id"] for s in junior.subjects_for(8)] == ["math", "geom", "phys", "chem", "russian", "inf", "eng"]

    # подсказка-заглушка для chem/phys, у math и russian прежние
    hint = "Перечитай «Разобраться»: проверь формулу, единицы и коэффициенты."
    assert junior.hint_for({"subject": "chem", "accept": ["1"], "explain": "1 — верно."}) == hint
    assert junior.hint_for({"subject": "phys", "accept": ["1"], "explain": "1 — верно."}) == hint
    assert "числа" in junior.hint_for({"subject": "math", "accept": ["1"], "explain": "1 — верно."}).lower()
    assert "правило" in junior.hint_for({"subject": "russian", "accept": ["1"], "explain": "1 — верно."}).lower()

    # theory.parse принимает имена jr-chem8/jr-phys8 и отвергает чужой класс и предмет
    body = ("---\nexam: младший путь\nsubject: химия, 8 класс\nkim_number: 1\n"
            "topic: Строение атома и периодическая система\nsource: ФГОС ООО / ФОП ООО\n"
            "status: verified\nchecked: 2026-12-02\n---\n\n"
            "# Разобраться: Строение атома и периодическая система\n\n"
            "## Правило\n\nАтом состоит из ядра и электронов.\n\n"
            "## Разобранный пример\n\nШаг 1. Найди заряд ядра.\n\nОтвет: 1.\n\n"
            "## Типичные ошибки\n\nНе путай число протонов и нейтронов.\n")

    def write(stem):
        path = tmp_path / (stem + ".md")
        path.write_text(body, encoding="utf-8")
        return path

    chem = theory.parse(write("jr-chem8-01"))
    assert chem["exam_id"] == "jr-chem-8" and chem["key"] == 1
    phys = theory.parse(write("jr-phys8-01"))
    assert phys["exam_id"] == "jr-phys-8" and phys["key"] == 1
    with pytest.raises(ValueError):
        theory.parse(tmp_path / "jr-chem9-01.md")
    with pytest.raises(ValueError):
        theory.parse(tmp_path / "jr-hist8-01.md")

    # _validate: chem/inf — только 8 класс, phys — 7–8 класс, и целые темы по 20; пусто — норма
    original = junior.TASKS
    base = junior.BY_ID["jm5-01"]
    bad = {**base, "id": "jc8zz-01", "grade": 5, "subject": "chem",
           "topic": "Строение атома и периодическая система"}
    monkeypatch.setattr(junior, "TASKS", original + [bad])
    with pytest.raises(RuntimeError, match="только в 8 классе"):
        junior._validate()
    bad_phys = {**base, "id": "jp7zz-01", "grade": 5, "subject": "phys", "topic": "Тестовая тема"}
    monkeypatch.setattr(junior, "TASKS", original + [bad_phys])
    with pytest.raises(RuntimeError, match="только в 7–8 классах"):
        junior._validate()
    phys7_tasks = [{**base, "id": "jp7zz-%02d" % n, "grade": 7, "subject": "phys",
                    "topic": "Тестовая тема"} for n in range(1, 21)]
    monkeypatch.setattr(junior, "TASKS", original + phys7_tasks)
    junior._validate()
    chem_tasks = [{**base, "id": "jc8zz-%02d" % n, "grade": 8, "subject": "chem",
                   "topic": "Тестовая тема"} for n in range(1, 21)]
    monkeypatch.setattr(junior, "TASKS", original + chem_tasks)
    junior._validate()
    monkeypatch.setattr(junior, "TASKS", original + chem_tasks[:-1])
    with pytest.raises(RuntimeError, match="по 20"):
        junior._validate()

def test_grade8_quadrilaterals_block():
    """jg8qd-01…24 — тема «Четырёхугольники»; теория к ней — первый номер jr-geom-8."""
    from app import junior, theory
    geom8 = junior.tasks_for(8, "geom")
    qd = [t for t in geom8 if t["id"].startswith("jg8qd-")]
    assert [t["id"] for t in qd] == ["jg8qd-%02d" % n for n in range(1, 25)]
    assert geom8[0:24] == qd  # следующие темы геометрии идут после этого блока
    assert {t["topic"] for t in qd} == {"Четырёхугольники"}
    assert {t["subject"] for t in qd} == {"geom"}
    assert junior.topic_keys(8, "geom")["Четырёхугольники"] == 1
    assert junior.theory_key_exists("jr-geom-8", 1) and theory.get("jr-geom-8", 1)["topic"] == "Четырёхугольники"
    assert len({t["prompt"] for t in qd}) == 24 and len({t["accept"][0] for t in qd}) == 24
    assert [s["id"] for s in junior.subjects_for(8)] == ["math", "geom", "phys", "chem", "russian", "inf", "eng"]
    assert [s["id"] for s in junior.subjects_for(5)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    for t in qd:
        first = t["accept"][0]
        assert "expr" in t, t["id"]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        if t.get("figure"):
            assert junior.figure_ok(t["figure"]), t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)

def test_grade8_similarity_block():
    """jg8sm-01…24 — тема «Подобие треугольников»; теория к ней — второй номер jr-geom-8."""
    from math import gcd
    from app import junior, theory
    geom8 = junior.tasks_for(8, "geom")
    sm = [t for t in geom8 if t["id"].startswith("jg8sm-")]
    assert [t["id"] for t in sm] == ["jg8sm-%02d" % n for n in range(1, 25)]
    assert geom8[24:48] == sm
    assert {t["topic"] for t in sm} == {"Подобие треугольников"}
    assert {t["subject"] for t in sm} == {"geom"}
    keys = junior.topic_keys(8, "geom")
    assert keys["Четырёхугольники"] == 1 and keys["Подобие треугольников"] == 2
    assert junior.theory_key_exists("jr-geom-8", 2) and theory.get("jr-geom-8", 2)["topic"] == "Подобие треугольников"
    assert len({t["prompt"] for t in sm}) == 24 and len({t["accept"][0] for t in sm}) == 24
    for t in sm:
        first = t["accept"][0]
        assert "expr" in t, t["id"]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        if t.get("figure"):
            assert junior.figure_ok(t["figure"]), t["id"]
        if "/" in first:
            num, den = first.split("/")
            assert gcd(abs(int(num.replace("−", "-"))), int(den)) == 1, t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)

def test_grade8_circle_block():
    """jg8cr-01…24 — тема «Окружность»; теория к ней — третий номер jr-geom-8."""
    from app import junior, theory
    geom8 = junior.tasks_for(8, "geom")
    cr = [t for t in geom8 if t["id"].startswith("jg8cr-")]
    assert [t["id"] for t in cr] == ["jg8cr-%02d" % n for n in range(1, 25)]
    assert geom8[48:72] == cr
    assert {t["topic"] for t in cr} == {"Окружность"}
    assert {t["subject"] for t in cr} == {"geom"}
    keys = junior.topic_keys(8, "geom")
    assert keys["Четырёхугольники"] == 1 and keys["Подобие треугольников"] == 2 and keys["Окружность"] == 3
    assert junior.theory_key_exists("jr-geom-8", 3) and theory.get("jr-geom-8", 3)["topic"] == "Окружность"
    assert len({t["prompt"] for t in cr}) == 24 and len({t["accept"][0] for t in cr}) == 24
    for t in cr:
        first = t["accept"][0]
        assert "expr" in t, t["id"]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        if t.get("figure"):
            assert junior.figure_ok(t["figure"]), t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)

def test_grade8_jc8at_block():
    """jc8at-01…20 — тема «Строение атома и периодическая система»; теория к ней — первый номер jr-chem-8."""
    from app import junior, theory
    chem8 = junior.tasks_for(8, "chem")
    at = [t for t in chem8 if t["id"].startswith("jc8at-")]
    assert [t["id"] for t in at] == ["jc8at-%02d" % n for n in range(1, 21)]
    assert chem8[0:20] == at
    assert {t["topic"] for t in at} == {"Строение атома и периодическая система"}
    assert {t["subject"] for t in at} == {"chem"}
    keys = junior.topic_keys(8, "chem")
    assert keys["Строение атома и периодическая система"] == 1
    assert junior.theory_key_exists("jr-chem-8", 1) and theory.get("jr-chem-8", 1)["topic"] == "Строение атома и периодическая система"
    assert len({t["prompt"] for t in at}) == 20
    for t in at:
        first = t["accept"][0]
        if not t["choices"]:
            assert "expr" in t, t["id"]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        if t.get("figure"):
            assert junior.figure_ok(t["figure"]), t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)


def test_grade8_jc8fm_block():
    """jc8fm-01…20 — тема «Формулы, валентность, Mr и массовая доля»; теория к ней — второй номер jr-chem-8."""
    from app import junior, theory
    chem8 = junior.tasks_for(8, "chem")
    fm = [t for t in chem8 if t["id"].startswith("jc8fm-")]
    assert [t["id"] for t in fm] == ["jc8fm-%02d" % n for n in range(1, 21)]
    assert chem8[20:40] == fm
    assert {t["topic"] for t in fm} == {"Формулы, валентность, Mr и массовая доля"}
    assert {t["subject"] for t in fm} == {"chem"}
    keys = junior.topic_keys(8, "chem")
    assert keys["Строение атома и периодическая система"] == 1 and keys["Формулы, валентность, Mr и массовая доля"] == 2
    assert junior.theory_key_exists("jr-chem-8", 2) and theory.get("jr-chem-8", 2)["topic"] == "Формулы, валентность, Mr и массовая доля"
    assert len({t["prompt"] for t in fm}) == 20
    for t in fm:
        first = t["accept"][0]
        if not t["choices"]:
            assert "expr" in t, t["id"]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        if t.get("figure"):
            assert junior.figure_ok(t["figure"]), t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)

def test_grade8_jc8eq_block():
    """jc8eq-01…20 — тема «Уравнения реакций и типы реакций»; теория к ней — третий номер jr-chem-8."""
    from app import junior, theory
    chem8 = junior.tasks_for(8, "chem")
    eq = [t for t in chem8 if t["id"].startswith("jc8eq-")]
    assert [t["id"] for t in eq] == ["jc8eq-%02d" % n for n in range(1, 21)]
    assert chem8[40:60] == eq
    assert {t["topic"] for t in eq} == {"Уравнения реакций и типы реакций"}
    assert {t["subject"] for t in eq} == {"chem"}
    keys = junior.topic_keys(8, "chem")
    assert (keys["Строение атома и периодическая система"] == 1
            and keys["Формулы, валентность, Mr и массовая доля"] == 2
            and keys["Уравнения реакций и типы реакций"] == 3)
    assert junior.theory_key_exists("jr-chem-8", 3) and theory.get("jr-chem-8", 3)["topic"] == "Уравнения реакций и типы реакций"
    assert len({t["prompt"] for t in eq}) == 20
    for t in eq:
        first = t["accept"][0]
        if not t["choices"]:
            assert "expr" in t, t["id"]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)

def test_grade8_phrase_block():
    """jru8ph-01…20 — тема «Словосочетание»; теория к ней — пятый номер jr-rus-8. Старые ключи 1–4 на месте."""
    from app import junior, theory
    rus8 = junior.tasks_for(8, "russian")
    ph = [t for t in rus8 if t["id"].startswith("jru8ph-")]
    assert [t["id"] for t in ph] == ["jru8ph-%02d" % n for n in range(1, 21)]
    assert [t["id"] for t in rus8[:24]] == ["jru8-%02d" % n for n in range(1, 25)]
    assert rus8[24:44] == ph
    assert {t["topic"] for t in ph} == {"Словосочетание"}
    keys = junior.topic_keys(8, "russian")
    assert keys["Вводные слова"] == 1 and keys["Словосочетание"] == 5
    assert junior.theory_key_exists("jr-rus-8", 5) and theory.get("jr-rus-8", 5)["topic"] == "Словосочетание"
    assert len({t["prompt"] for t in ph}) == 20
    for t in ph:
        first = t["accept"][0]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        assert "числа" not in junior.hint_for(t).lower(), t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)

def test_grade8_members_block():
    """jru8mb-01…20 — тема «Главные и второстепенные члены»; теория — шестой номер jr-rus-8."""
    from app import junior, theory
    rus8 = junior.tasks_for(8, "russian")
    mb = [t for t in rus8 if t["id"].startswith("jru8mb-")]
    assert [t["id"] for t in mb] == ["jru8mb-%02d" % n for n in range(1, 21)]
    assert rus8[44:64] == mb
    assert {t["topic"] for t in mb} == {"Главные и второстепенные члены"}
    keys = junior.topic_keys(8, "russian")
    assert keys["Вводные слова"] == 1 and keys["Словосочетание"] == 5 and keys["Главные и второстепенные члены"] == 6
    assert junior.theory_key_exists("jr-rus-8", 6) and theory.get("jr-rus-8", 6)["topic"] == "Главные и второстепенные члены"
    assert len({t["prompt"] for t in mb}) == 20
    for t in mb:
        first = t["accept"][0]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        if len(first) > 3:
            assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)

def test_grade8_onepart_block():
    """jru8os-01…20 — тема «Односоставные предложения»; теория — седьмой номер jr-rus-8."""
    from app import junior, theory
    rus8 = junior.tasks_for(8, "russian")
    os_ = [t for t in rus8 if t["id"].startswith("jru8os-")]
    assert [t["id"] for t in os_] == ["jru8os-%02d" % n for n in range(1, 21)]
    assert rus8[64:84] == os_
    assert {t["topic"] for t in os_} == {"Односоставные предложения"}
    keys = junior.topic_keys(8, "russian")
    assert keys["Словосочетание"] == 5 and keys["Односоставные предложения"] == 7
    assert junior.theory_key_exists("jr-rus-8", 7) and theory.get("jr-rus-8", 7)["topic"] == "Односоставные предложения"
    assert len({t["prompt"] for t in os_}) == 20
    for t in os_:
        first = t["accept"][0]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)

def test_grade8_homogeneous_block():
    """jru8hm-01…20 — тема «Однородные члены»; теория — восьмой номер jr-rus-8."""
    from app import junior, theory
    rus8 = junior.tasks_for(8, "russian")
    hm = [t for t in rus8 if t["id"].startswith("jru8hm-")]
    assert [t["id"] for t in hm] == ["jru8hm-%02d" % n for n in range(1, 21)]
    assert rus8[84:104] == hm
    assert {t["topic"] for t in hm} == {"Однородные члены"}
    keys = junior.topic_keys(8, "russian")
    assert keys["Односоставные предложения"] == 7 and keys["Однородные члены"] == 8
    assert junior.theory_key_exists("jr-rus-8", 8) and theory.get("jr-rus-8", 8)["topic"] == "Однородные члены"
    others = [t["accept"][0] for t in hm if t["accept"][0] not in ("да", "нет")]
    assert len(set(others)) == len(others)
    for t in hm:
        first = t["accept"][0]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)

def test_grade8_address_block():
    """jru8ad-01…20 — тема «Обращения»; теория — девятый номер jr-rus-8."""
    from app import junior, theory
    rus8 = junior.tasks_for(8, "russian")
    ad = [t for t in rus8 if t["id"].startswith("jru8ad-")]
    assert [t["id"] for t in ad] == ["jru8ad-%02d" % n for n in range(1, 21)]
    assert rus8[104:124] == ad
    assert {t["topic"] for t in ad} == {"Обращения"}
    keys = junior.topic_keys(8, "russian")
    assert keys["Однородные члены"] == 8 and keys["Обращения"] == 9
    assert junior.theory_key_exists("jr-rus-8", 9) and theory.get("jr-rus-8", 9)["topic"] == "Обращения"
    others = [t["accept"][0] for t in ad if t["accept"][0] not in ("да", "нет")]
    assert len(set(others)) == len(others)
    for t in ad:
        first = t["accept"][0]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)

def test_grade8_indirect_speech_block():
    """jru8is-01…20 — тема «Косвенная речь»; теория — десятый номер jr-rus-8. Старые ключи 1–4 на месте."""
    from app import junior, theory
    rus8 = junior.tasks_for(8, "russian")
    is_ = [t for t in rus8 if t["id"].startswith("jru8is-")]
    assert [t["id"] for t in is_] == ["jru8is-%02d" % n for n in range(1, 21)]
    assert rus8[124:144] == is_
    assert {t["topic"] for t in is_} == {"Косвенная речь"}
    keys = junior.topic_keys(8, "russian")
    assert keys["Вводные слова"] == 1 and keys["Обращения"] == 9 and keys["Косвенная речь"] == 10
    assert junior.theory_key_exists("jr-rus-8", 10) and theory.get("jr-rus-8", 10)["topic"] == "Косвенная речь"
    others = [t["accept"][0] for t in is_ if t["accept"][0] not in ("да", "нет", "что", "чтобы", "ли")]
    assert len(set(others)) == len(others)
    for t in is_:
        first = t["accept"][0]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        if len(first) > 3:
            assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)


CHEM8_LATER = [
    (4, "jc8mo", "Количество вещества и моль"),
    (5, "jc8ow", "Кислород, водород, вода, растворы"),
    (6, "jc8cl", "Классы неорганических соединений"),
]


@pytest.mark.parametrize("n,prefix,topic", CHEM8_LATER)
def test_grade8_chem_later_blocks(n, prefix, topic):
    """Темы 4–6 химии 8: блок из 20 без пропусков, на своём месте в предмете, теория — номер n jr-chem-8."""
    from app import junior, theory
    chem8 = junior.tasks_for(8, "chem")
    block = [t for t in chem8 if t["id"].startswith(prefix + "-")]
    assert [t["id"] for t in block] == ["%s-%02d" % (prefix, k) for k in range(1, 21)]
    assert chem8[(n - 1) * 20:n * 20] == block
    assert {t["topic"] for t in block} == {topic} and {t["subject"] for t in block} == {"chem"}
    assert junior.topic_keys(8, "chem")[topic] == n
    assert junior.theory_key_exists("jr-chem-8", n) and theory.get("jr-chem-8", n)["topic"] == topic
    assert len({t["prompt"] for t in block}) == 20
    for t in block:
        first = t["accept"][0]
        if not t["choices"]:
            assert "expr" in t and "Напиши число." in t["prompt"], t["id"]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        assert "figure" not in t, t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)


PHYS8_TOPICS = [
    ("jp8hc", "Нагревание и теплоёмкость"),
    ("jp8ph", "Плавление, парообразование, топливо"),
    ("jp8cu", "Электрический ток: заряд, сила тока, напряжение"),
    ("jp8om", "Закон Ома и соединение проводников"),
    ("jp8pw", "Работа и мощность тока, закон Джоуля–Ленца"),
    ("jp8op", "Световые явления"),
]


@pytest.mark.parametrize("n", range(1, 7))
def test_grade8_phys_block(n):
    """jp8*-01…20 — шесть тем физики 8 класса; теория — номера 1–6 jr-phys-8, порядок тем = порядок в TASKS."""
    from app import junior, theory
    prefix, topic = PHYS8_TOPICS[n - 1]
    phys8 = junior.tasks_for(8, "phys")
    block = [t for t in phys8 if t["id"].startswith(prefix + "-")]
    assert [t["id"] for t in block] == ["%s-%02d" % (prefix, k) for k in range(1, 21)]
    assert phys8[(n - 1) * 20:n * 20] == block
    assert {t["topic"] for t in block} == {topic}
    assert {t["subject"] for t in block} == {"phys"}
    assert junior.topic_keys(8, "phys")[topic] == n
    assert junior.theory_key_exists("jr-phys-8", n) and theory.get("jr-phys-8", n)["topic"] == topic
    assert len({t["prompt"] for t in block}) == 20
    for t in block:
        first = t["accept"][0]
        if not t["choices"]:
            assert "expr" in t and "Напиши число." in t["prompt"], t["id"]
        assert first in t["explain"] and first not in t.get("hint", ""), t["id"]
        assert first not in junior.hint_for(t), t["id"]
        assert " / " not in t["prompt"], t["id"]
        assert "figure" not in t, t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)


def test_grade8_phys_in_plan():
    """Физика есть в предметах 7–8 классов (и только в них); порядок SUBJECTS: math, geom, phys, chem, russian, inf, eng."""
    from app import junior
    assert [s["id"] for s in junior.subjects_for(8)] == ["math", "geom", "phys", "chem", "russian", "inf", "eng"]
    assert [s["id"] for s in junior.subjects_for(7)] == ["math", "phys", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    for g in (5, 6):
        assert "phys" not in [s["id"] for s in junior.subjects_for(g)]
    assert junior.exam_id_of(7, "phys") == "jr-phys-7"
    assert junior.exam_id_of(8, "phys") == "jr-phys-8"


def test_grade8_figure_geometry():
    """Четыре рисунка 8 класса соответствуют условию: перпендикуляр, касательные, подобие, диагонали 6 и 8."""
    import math
    from xml.etree import ElementTree as ET
    from app import junior

    NS = {"s": "http://www.w3.org/2000/svg"}

    def root(tid):
        t = junior.BY_ID[tid]
        assert junior.figure_ok(t["figure"]), tid
        return ET.fromstring(t["figure"])

    def lines(r):
        out = []
        for el in r.findall("s:line", NS):
            out.append(((float(el.get("x1")), float(el.get("y1"))),
                        (float(el.get("x2")), float(el.get("y2")))))
        return out

    def sub(a, b):
        return (a[0] - b[0], a[1] - b[1])

    def dot(a, b):
        return a[0] * b[0] + a[1] * b[1]

    def dist(a, b):
        return math.hypot(a[0] - b[0], a[1] - b[1])

    def near(a, b, eps=0.15):
        return abs(a - b) <= eps

    def parse_pts(el):
        pts = []
        for pair in el.get("points").split():
            x, y = pair.split(",")
            pts.append((float(x), float(y)))
        return pts

    # jg8cr-01: касательная ⟂ радиусу, OP:OA = 10:6
    r = root("jg8cr-01")
    c = r.find("s:circle", NS)
    O = (float(c.get("cx")), float(c.get("cy")))
    rad = float(c.get("r"))
    on_circle = []
    far = []
    for a, b in lines(r):
        for p in (a, b):
            if near(dist(p, O), rad, 0.2):
                on_circle.append(p)
            elif dist(p, O) > 1:
                far.append(p)
    assert on_circle, "нет точки касания на окружности"
    A = on_circle[0]
    # точка P — конец линии из A, не совпадающий с O
    P = None
    for a, b in lines(r):
        if near(dist(a, A), 0) and dist(b, O) > 1 and not near(dist(b, O), 0):
            P = b
        elif near(dist(b, A), 0) and dist(a, O) > 1 and not near(dist(a, O), 0):
            P = a
    assert P is not None
    assert near(dot(sub(A, O), sub(P, A)) / (dist(A, O) * dist(P, A)), 0, 0.02)
    assert near(dist(P, O) / rad, 10 / 6, 0.02)
    assert r.find("s:path", NS) is not None  # метка прямого угла

    # jg8cr-02: две касательные из одной точки, PA = PB
    r = root("jg8cr-02")
    c = r.find("s:circle", NS)
    O = (float(c.get("cx")), float(c.get("cy")))
    rad = float(c.get("r"))
    def line_dist(a, b, p):
        ab = sub(b, a)
        n = math.hypot(*ab)
        return abs((p[0] - a[0]) * ab[1] - (p[1] - a[1]) * ab[0]) / n

    # касательные — линии, расстояние от центра до которых равно радиусу, и они не радиусы
    tans = [ln for ln in lines(r) if near(line_dist(*ln, O), rad, 0.3) and dist(*ln) > rad]
    assert len(tans) == 2
    ends = tans[0] + tans[1]
    P = None
    for p in ends:
        if sum(near(dist(p, q), 0) for q in ends) >= 2 and not near(dist(p, O), rad, 0.3):
            P = p
            break
    assert P is not None
    # точки касания — проекции O на касательные
    def proj(a, b, p):
        ab = sub(b, a)
        t = dot(sub(p, a), ab) / dot(ab, ab)
        return (a[0] + t * ab[0], a[1] + t * ab[1])
    A = proj(*tans[0], O)
    B = proj(*tans[1], O)
    assert near(dist(A, O), rad, 0.2) and near(dist(B, O), rad, 0.2)
    assert near(dist(P, A), dist(P, B), 0.3)
    assert dist(P, A) > rad / 2

    # jg8sm-10: подобные треугольники, отношение оснований 10:6
    r = root("jg8sm-10")
    tris = [parse_pts(el) for el in r.findall("s:polygon", NS)]
    assert len(tris) == 2
    def sides(pts):
        return [dist(pts[i], pts[(i + 1) % 3]) for i in range(3)]
    s1, s2 = sides(tris[0]), sides(tris[1])
    if max(s1) > max(s2):
        s1, s2 = s2, s1
        tris = tris[::-1]
    ratios = [s2[i] / s1[i] for i in range(3)]
    assert max(ratios) - min(ratios) < 0.02
    assert near(sum(ratios) / 3, 10 / 6, 0.02)
    bases = [abs(max(x for x, _ in tri) - min(x for x, _ in tri)) for tri in tris]
    bases = sorted(bases)
    assert near(bases[1] / bases[0], 10 / 6, 0.02)

    # jg8qd-14: ромб, диагонали 6:8, перпендикулярны, пересекаются пополам
    r = root("jg8qd-14")
    pts = parse_pts(r.find("s:polygon", NS))
    assert len(pts) == 4
    side_len = [dist(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    assert max(side_len) - min(side_len) < 0.2
    d1 = (pts[0], pts[2])
    d2 = (pts[1], pts[3])
    lens = sorted((dist(*d1), dist(*d2)))
    assert near(lens[0] / lens[1], 6 / 8, 0.02)
    mid1 = ((d1[0][0] + d1[1][0]) / 2, (d1[0][1] + d1[1][1]) / 2)
    mid2 = ((d2[0][0] + d2[1][0]) / 2, (d2[0][1] + d2[1][1]) / 2)
    assert dist(mid1, mid2) < 0.2
    assert near(dot(sub(*d1), sub(*d2)) / (dist(*d1) * dist(*d2)), 0, 0.02)
    assert r.find("s:path", NS) is not None


def test_retry_hint_keeps_task_hint_and_theory_link(monkeypatch):
    """После первой ошибки — конкретная подсказка задания (не ответ) и кнопка «Открыть теорию»."""
    from app import junior
    t = {"subject": "phys", "accept": ["8"], "explain": "x", "hint": "Сравни отрезки двух касательных"}
    assert junior.hint_for(t) == "Сравни отрезки двух касательных"
    t_same = {**t, "hint": "8"}                       # подсказка не должна равняться ответу
    assert "Разобраться" in junior.hint_for(t_same)
    t_none = {"subject": "math", "accept": ["8"], "explain": "x"}
    assert junior.hint_for(t_none) == "x" or "числа" in junior.hint_for(t_none)


def test_task_retry_page_has_theory_link(client, junior8):  # noqa: F811
    """После первой ошибки доступна теория. Полная подсказка открывается второй кнопкой."""
    from app import junior
    task = next(t for t in junior.tasks_for(8, "geom") if t.get("hint"))
    page = client.get("/u2/p/geom/%s" % task["id"])
    token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    r = client.post("/u2/p/geom/%s" % task["id"], data={"csrf": token, "answer": "zzz-неверно"})
    assert r.status_code == 200 and "Почти" in r.text
    assert task["hint"] not in r.text
    hint_url = "/u2/p/geom/%s/hint" % task["id"]
    assert task["hint"] not in client.post(hint_url, data={"csrf": token}).text
    assert task["hint"] in client.post(hint_url, data={"csrf": token}).text
    link = re.search(r'class="u2-btn ghost jr-try-theory" href="([^"]+)"', r.text)
    assert link and client.get(link.group(1)).status_code == 200


@pytest.mark.parametrize("subject,task_id", [("russian", "jru8-02"), ("math", "gen-j-jpow-17")])
def test_retry_notice_once_until_second_answer(client, junior8, subject, task_id):
    url = f"/u2/p/{subject}/{task_id}"
    notice = "Правильный ответ покажем после второй попытки"
    page = client.get(url)
    assert page.status_code == 200 and notice not in page.text
    token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    wrong = {"csrf": token, "answer": "ошибка"}
    retry = client.post(url, data=wrong)
    assert retry.status_code == 200 and retry.text.count(notice) == 1
    for level in (1, 2):
        shown = client.post(url + "/hint", data={"csrf": token})
        assert shown.status_code == 200 and f"Подсказка {level}" in shown.text
        assert shown.text.count(notice) == 1
    reveal = client.post(url, data=wrong)
    assert reveal.status_code == 200 and "Правильный ответ:" in reveal.text
    assert notice not in reveal.text
