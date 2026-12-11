"""Генераторы информатики 8 класса (junior_inf_gen): ответ сходится с независимым пересчётом, подсказка — метод
без ответа, make_random/check и встраивание в план дня.

Оракулы не используют код генератора: перевод пересчитан функциями int()/format(), логическое выражение заново
разобрано из текста условия своей грамматикой (НЕ сильнее И, И сильнее ИЛИ)."""
import re

import pytest

from app import junior, learn_aid
from app.content.junior_gen import KINDS, KINDS_BY_SUBJECT, count_solved, has_kinds, make_random, task_by_id
from app.content.junior_inf8 import ADD_NUDGE, NUDGES
from test_app import client  # noqa: F401
from test_junior import junior8  # noqa: F401

INF = ("jbase", "jlog", "jtab")
TOPICS = {"jbase": "Перевод чисел и двоичное сложение", "jlog": "Высказывания и логические операции",
          "jtab": "Таблицы истинности"}
THEORY_KEY = {"jbase": 2, "jlog": 3, "jtab": 4}
SEEDS = list(range(120)) + [400, 1234, 3999, 4000, 12345]
MANY = SEEDS + list(range(120, 420))
STUB = "Посмотри на числа в условии и проверь действие."
# кириллические двойники латинских A, B, C, E — заглавные и строчные
CYRILLIC_TWINS = str.maketrans("ABCEabce", "".join(chr(c) for c in (0x410, 0x412, 0x421, 0x415, 0x430, 0x432, 0x441, 0x435)))


# ---------------------------------------------------------------------- оракулы

_B2, _O8, _H16 = r"([01]+)₂", r"([0-7]+)₈", r"([0-9A-F]+)₁₆"
_DEC = r"десятичное число (\d+)"
_RULES = (
    (r"^Переведи %s в десятичную систему\.$" % _B2, lambda m: str(int(m[0], 2))),
    (r"^Переведи %s в десятичную систему\.$" % _O8, lambda m: str(int(m[0], 8))),
    (r"^Переведи %s в десятичную систему\.$" % _H16, lambda m: str(int(m[0], 16))),
    (r"^Запиши %s в двоичной системе без начальных нулей\.$" % _DEC, lambda m: format(int(m[0]), "b")),
    (r"^Запиши %s в восьмеричной системе\.$" % _DEC, lambda m: format(int(m[0]), "o")),
    (r"^Запиши %s в шестнадцатеричной системе цифрами и латинскими буквами\.$" % _DEC,
     lambda m: format(int(m[0]), "X")),
    (r"^Переведи %s в восьмеричную систему\.$" % _B2, lambda m: format(int(m[0], 2), "o")),
    (r"^Переведи %s в шестнадцатеричную систему\.$" % _B2, lambda m: format(int(m[0], 2), "X")),
    (r"^Запиши число %s в двоичной системе без начальных нулей\.$" % _O8, lambda m: format(int(m[0], 8), "b")),
    (r"^Запиши число %s в двоичной системе без начальных нулей\.$" % _H16, lambda m: format(int(m[0], 16), "b")),
    (r"^Переведи %s в шестнадцатеричную систему\.$" % _O8, lambda m: format(int(m[0], 8), "X")),
    (r"^Переведи %s в восьмеричную систему\.$" % _H16, lambda m: format(int(m[0], 16), "o")),
    (r"^Сложи ([01]+)₂ и ([01]+)₂\. Ответ запиши в двоичной системе\.$",
     lambda m: format(int(m[0], 2) + int(m[1], 2), "b")),
)


def _converted(prompt):
    """Ответ на перевод — стандартными функциями Python по тексту условия."""
    for pattern, calc in _RULES:
        m = re.match(pattern, prompt)
        if m:
            return calc(m.groups())
    raise AssertionError("неизвестная формулировка: " + prompt)


def _split_top(text, sep):
    """Разрезать по сепаратору вне скобок: «(A И B) ИЛИ C» → [«(A И B)», «C»]."""
    parts, depth, cur = [], 0, ""
    i = 0
    while i < len(text):
        if text.startswith(sep, i) and not depth:
            parts.append(cur)
            cur, i = "", i + len(sep)
            continue
        depth += (text[i] == "(") - (text[i] == ")")
        cur += text[i]
        i += 1
    return parts + [cur]


def _unbracket(text):
    """Снять скобки, если они парные и охватывают всю запись: «(A И B)» → «A И B», «(A) И (B)» — как было."""
    while text.startswith("(") and text.endswith(")"):
        depth = 0
        for i, ch in enumerate(text):
            depth += (ch == "(") - (ch == ")")
            if depth == 0 and i < len(text) - 1:
                return text
        text = text[1:-1]
    return text


def _property(text):
    for pattern, calc in (
            (r"число чётное", lambda n, k: n % 2 == 0), (r"число нечётное", lambda n, k: n % 2 == 1),
            (r"число кратно (\d+)", lambda n, k: n % k == 0),
            (r"последняя цифра числа равна (\d+)", lambda n, k: n % 10 == k),
            (r"число больше (\d+)", lambda n, k: n > k), (r"число меньше (\d+)", lambda n, k: n < k),
            (r"число двузначное", lambda n, k: 10 <= n <= 99)):
        m = re.fullmatch(pattern, text)
        if m:
            return (lambda env, k=int(m[1]) if m.groups() else 0: calc(env["number"], k))
    raise AssertionError("неизвестное свойство: " + text)


def _logic(text):
    """Текст учебной записи → функция от набора значений ({A, B, C} и/или number)."""
    text = _unbracket(text.strip())
    m = re.fullmatch(r"Если (.+), то (.+)", text)
    if m:
        cond, effect = _logic(m[1]), _logic(m[2])
        return lambda env: (not cond(env)) or effect(env)
    m = re.fullmatch(r"(.+?) и (.+?) (различны|совпадают)", text)
    if m:
        left, right = _logic(m[1]), _logic(m[2])
        return (lambda env: left(env) == right(env)) if m[3] == "совпадают" else (lambda env: left(env) != right(env))
    for sep, combine in ((" ИЛИ ", any), (" И ", all)):
        parts = _split_top(text, sep)
        if len(parts) > 1:
            fns = [_logic(p) for p in parts]
            return lambda env: combine(fn(env) for fn in fns)
    if text.startswith("НЕ "):
        inner = _logic(text[3:])
        return lambda env: not inner(env)
    return (lambda env: env[text]) if text in ("A", "B", "C") else _property(text)


def _given(prompt):
    """«A = 1, B = 0» и «Дано число 12» → набор значений."""
    env = {name: int(v) for name, v in re.findall(r"([ABC]) = (\d)", prompt)}
    m = re.search(r"Дано число (\d+)\.", prompt)
    if m:
        env["number"] = int(m[1])
    return env


def _expression(prompt):
    """Выражение в кавычках-ёлочках — из вопроса о значении или о столбце таблицы."""
    return re.search(r"«(.+?)»(?=\. Ответь| для всех четырёх|\. Запиши четыре бита)", prompt).group(1)


def _nudge(task):
    """Первая подсказка: у задания на сложение своя (про разряды), у остальных — общая по теме."""
    return task.get("nudge") or NUDGES[task["topic"]]


# ---------------------------------------------------------------------- виды и форма строки

def test_inf_kinds_are_registered_with_math_untouched():
    assert KINDS_BY_SUBJECT[(8, "inf")] == INF
    assert set(KINDS) == {"jpct", "jeq", "jord", "jint", "jqeq", "jinq", "jpow", *INF}
    assert KINDS_BY_SUBJECT[(5, "math")] == ("jord",) and KINDS_BY_SUBJECT[(7, "math")] == ("jeq",)
    assert KINDS_BY_SUBJECT[(8, "math")] == ("jqeq", "jinq", "jpow")          # как было до информатики
    assert has_kinds(8, "inf") and not has_kinds(7, "inf") and not has_kinds(8, "russian")
    assert task_by_id("gen-j-jbase-17") == KINDS["jbase"](17)
    assert junior.get_task("gen-j-jtab-1234")["id"] == "gen-j-jtab-1234"
    assert task_by_id("gen-j-jnope-1") is None and task_by_id("ji8base-01") is None
    for kind in INF:
        assert KINDS[kind](0)["id"] == "gen-j-%s-0" % kind


@pytest.mark.parametrize("kind", INF)
def test_rows_are_well_formed_and_checked(kind):
    for n in SEEDS:
        t = KINDS[kind](n)
        assert (t["id"], t["grade"], t["subject"], t["topic"]) == ("gen-j-%s-%d" % (kind, n), 8, "inf", TOPICS[kind])
        assert t["choices"] == [] and t["accept"] and t["prompt"] and t["explain"] and t["hint"], t["id"]
        assert " / " not in t["prompt"] and len(t["prompt"]) < 160, t["prompt"]
        # проверка ответа: каждый вариант принимается, пустой и чужой — нет
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)
        assert not junior.check(t, "") and not junior.check(t, "___нет___"), t["id"]
        assert not junior.check(t, "0" if t["accept"][0] != "0" else "1"), t["id"]
        # expr — только арифметика, и он сходится с ответом (запись в системе base — то же число)
        assert re.fullmatch(r"[\d()+\-*/%. ]*", t["expr"]), t["expr"]
        assert t["base"] in (2, 8, 10, 16), t["id"]
        assert int(t["accept"][0], t["base"]) == junior._arith(t["expr"]), (t["id"], t["expr"], t["accept"])
        # разбор — с ответом; подсказка — метод: без ответа и вообще без цифр (иначе «1» или «0» — спойлер)
        assert t["accept"][0] in t["explain"] and t["explain"].endswith("."), (t["id"], t["explain"])
        for a in t["accept"]:
            assert a.casefold() not in t["hint"].casefold(), (t["id"], a)
        assert not any(ch.isdigit() for ch in t["hint"]), (t["id"], t["hint"])
        # своя подсказка доходит до ученика полной подсказкой, намёк — по теме, теория — по теме задания
        assert junior.hint_for(t) == t["hint"], t["id"]
        assert learn_aid.school_hint_texts(junior, t) == [_nudge(t), t["hint"]], t["id"]
        assert junior.theory_key_of(t) == THEORY_KEY[kind], t["id"]
        assert junior.theory_key_exists(junior.exam_id_of(8, "inf"), THEORY_KEY[kind])


def test_public_flags():
    """Поле ответа: число и битовая строка — цифровая клавиатура, «1 или 0» — тоже; шестнадцатеричная запись
    с буквой — обычная клавиатура. Таблица показывается только у столбца, где ответ — четыре бита."""
    column = junior.public(KINDS["jtab"](3))
    assert column["truth_rows"] == ("00", "01", "10", "11") and column["numeric"] and not column["letter"]
    assert "truth_rows" not in junior.public(KINDS["jtab"](4))            # «сколько единиц» — таблицы нет
    assert "truth_rows" not in junior.public(KINDS["jtab"](5)) and "truth_rows" not in junior.public(KINDS["jlog"](3))
    assert junior.public(KINDS["jlog"](3))["numeric"] and not junior.public(KINDS["jlog"](3))["letter"]
    for n in range(60):                                          # латинская буква в ответе — не «буква» и не число
        t = KINDS["jbase"](n)
        assert junior.public(t)["numeric"] == t["accept"][0].isdigit()
        assert not junior.public(t)["letter"]
    hexlike = junior.public(next(KINDS["jbase"](n) for n in range(60) if not KINDS["jbase"](n)["accept"][0].isdigit()))
    assert not hexlike["numeric"] and not hexlike["letter"]


def test_hex_answer_takes_cyrillic_lookalikes():
    """Ответ с латинской буквой принимается в любом регистре и с кириллическими двойниками (А, В, С, Е):
    на русской раскладке их легко напечатать вместо латинских."""
    def with_twin(n):
        return set(KINDS["jbase"](n)["accept"][0]) & set("ABCE")

    task = next(KINDS["jbase"](n) for n in range(120) if with_twin(n))
    answer = task["accept"][0]
    assert len(task["accept"]) == 2 and task["accept"][1] == answer.translate(CYRILLIC_TWINS)
    # только F и цифры — кириллических двойников нет, один вариант
    assert all(len(KINDS["jbase"](n)["accept"]) == 1 for n in range(120) if not with_twin(n))
    for given in (answer, answer.lower(), task["accept"][1], task["accept"][1].lower()):
        assert junior.check(task, given), given
    assert not junior.check(task, answer + "0") and not junior.check(task, "0" + answer)


# ---------------------------------------------------------------------- ответы: независимый пересчёт

def test_base_answers_by_python():
    """Перевод и сложение: int(s, base) и format(v, …) по тексту условия дают тот же ответ."""
    seen = set()
    for n in MANY:
        t = KINDS["jbase"](n)
        assert _converted(t["prompt"]) == t["accept"][0], (t["id"], t["prompt"], t["accept"])
        seen.add(re.sub(r"[0-9A-F]+", "#", t["prompt"]))
    assert len(seen) == 13                                                  # двенадцать направлений и сложение


def test_logic_answers_by_independent_parser():
    """Значение выражения: разбор текста условия своей грамматикой даёт тот же 0 или 1; единиц — около половины."""
    ones = 0
    for n in MANY:
        t = KINDS["jlog"](n)
        assert str(int(_logic(_expression(t["prompt"]))(_given(t["prompt"])))) == t["accept"][0], (t["id"], t["prompt"])
        ones += t["accept"][0] == "1"
    assert 0.4 < ones / len(MANY) < 0.6


def test_table_answers_by_independent_parser():
    """Столбец таблицы: по строкам 00, 01, 10, 11 — те же биты, единицы и нули."""
    kinds = set()
    for n in MANY:
        t = KINDS["jtab"](n)
        fn = _logic(_expression(t["prompt"]))
        column = "".join(str(int(fn({"A": int(a), "B": int(b)}))) for a, b in ("00", "01", "10", "11"))
        if t["prompt"].startswith("Заполни"):
            assert t["accept"] == [column] and t["truth_rows"] == ("00", "01", "10", "11"), (t["id"], column)
            assert t["explain"].endswith("получается %s." % column), t["id"]
            kinds.add("column")
        else:
            assert 1 <= column.count("1") <= 3 and "truth_rows" not in t      # не константа
            assert t["accept"] == [str(column.count("1" if "единиц" in t["prompt"] else "0"))], t["id"]
            kinds.add("ones" if "единиц" in t["prompt"] else "zeros")
    assert kinds == {"column", "ones", "zeros"}


def test_generators_are_varied_and_deterministic():
    """Разные seed — разные задания (у таблиц от двух переменных пространство меньше — десятки условий)."""
    for kind, prompts, answers in (("jbase", 100, 100), ("jlog", 100, 2), ("jtab", 40, 6)):
        rows = [KINDS[kind](n) for n in SEEDS]
        assert len({t["prompt"] for t in rows}) >= prompts and len({t["accept"][0] for t in rows}) >= answers, kind
        assert [KINDS[kind](n) for n in SEEDS] == rows                        # тот же seed — то же задание
    assert {t["base"] for t in (KINDS["jbase"](n) for n in range(36))} == {2, 8, 10, 16}
    assert {t["prompt"].split()[0] for t in (KINDS["jbase"](n) for n in range(36))} == {"Переведи", "Запиши", "Сложи"}
    assert any("Дано число" in KINDS["jlog"](n)["prompt"] for n in range(9))
    assert any("C = " in KINDS["jlog"](n)["prompt"] for n in range(9))
    assert any(KINDS["jlog"](n)["prompt"].count(" = ") == 2 for n in range(9))   # две переменные
    for kind in INF:                                                          # темы — только три темы генераторов
        assert {KINDS[kind](n)["topic"] for n in SEEDS} == {TOPICS[kind]}


# ---------------------------------------------------------------------- make_random и план дня

def test_make_random_takes_inf_kinds_only():
    seen, kinds = set(), set()
    for _ in range(120):
        t = make_random(8, "inf", exclude=seen)
        assert t is not None and t["id"] not in seen and (t["subject"], t["grade"]) == ("inf", 8), t["id"]
        assert t["id"].split("-")[2] in INF
        seen.add(t["id"])
        kinds.add(t["id"].split("-")[2])
    assert kinds == set(INF)
    assert count_solved(seen, 8, "inf") == len(seen) and count_solved(seen, 8, "math") == 0
    assert make_random(7, "inf") is None and make_random(8, "russian") is None
    assert junior.get_task(sorted(seen)[0])["subject"] == "inf"


def test_inf_generator_after_a_solved_static_task(client, junior8):  # noqa: F811
    """Как у математики 8 класса: пока не решено ни одного ручного задания информатики — идут они; после
    первого решённого генератор чередуется с ручными заданиями."""
    from app.db import connect
    subj = junior.SUBJECT_BY_ID["inf"]
    with connect() as conn:
        first, why = junior._pick_subject(conn, junior8, 8, subj, set(), [])
        assert first["id"].startswith("ji8") and why == "новое"
        junior.answer(conn, junior8, first, first["accept"][0])
        solved = junior._solved(conn, junior8)
        second, why = junior._pick_subject(conn, junior8, 8, subj, solved, [])
        assert second["id"].startswith("gen-j-") and second["id"].split("-")[2] in INF, second["id"]
        assert why == "новое" and junior.theory_key_of(second) in (2, 3, 4)
        nxt = junior.next_open(8, "inf", second["id"], solved)             # «Дальше» — снова генератор
        assert nxt["id"].startswith("gen-j-") and nxt["id"] != second["id"]


@pytest.mark.parametrize("kind", INF)
def test_inf_generator_pages(client, junior8, kind):  # noqa: F811
    """Страница генератора: условие (и таблица у столбца), две подсказки, верный ответ, раскрытие после второй
    ошибки — как у ручных заданий; ответ до второй ошибки не показывается."""
    task = KINDS[kind](17)
    url = "/u2/p/inf/" + task["id"]
    page = client.get(url)
    assert page.status_code == 200 and task["prompt"] in page.text
    assert task["hint"] not in page.text and task["explain"] not in page.text
    assert ('class="u2-table jr-truth"' in page.text) == bool(task.get("truth_rows"))
    assert ('placeholder="Четыре бита"' in page.text) == bool(task.get("truth_rows"))
    token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    retry = client.post(url, data={"csrf": token, "answer": "неверный-ответ"})
    assert "Почти! Попробуй ещё раз" in retry.text and "Правильный ответ:" not in retry.text
    assert task["hint"] not in retry.text and task["explain"] not in retry.text
    nudge = client.post(url + "/hint", data={"csrf": token}).text
    assert "Подсказка 1 · намёк" in nudge and _nudge(task) in nudge and task["hint"] not in nudge
    full = client.post(url + "/hint", data={"csrf": token}).text
    assert "Подсказка 2 · полная" in full and task["hint"] in full and "Ещё подсказка" not in full
    reveal = client.post(url, data={"csrf": token, "answer": "неверный-ответ"})
    assert "Правильный ответ:" in reveal.text and "<b>%s</b>" % task["accept"][0] in reveal.text
    assert task["explain"] in reveal.text and "id=\"hints\"" not in reveal.text
    token = re.search(r'name="csrf" value="([^"]+)"', client.get(url).text).group(1)
    ok = client.post(url, data={"csrf": token, "answer": task["accept"][0]})
    assert "Верно!" in ok.text and task["explain"] in ok.text
    assert 'href="/u2/p/inf/gen-j-' in ok.text                                # «Дальше» — генератор
    assert client.get("/u2/p/math/" + task["id"]).status_code == 404            # предмет в адресе — информатика


def test_no_inf_task_gets_math_stub():
    """Ни одно задание информатики 8 (ручное и генератор) не получает математическую заглушку."""
    tasks = junior.tasks_for(8, "inf") + [KINDS[k](n) for k in INF for n in SEEDS]
    assert len(tasks) == 120 + 3 * len(SEEDS)
    for task in tasks:
        hint = junior.hint_for(task)
        assert hint != STUB and "числа в условии" not in hint.lower(), task["id"]
        assert hint and all(a.casefold() not in hint.casefold() for a in task["accept"]), task["id"]
        if task["id"].startswith("gen-j-"):
            assert hint == task["hint"], task["id"]


# ---------------------------------------------------------------------- формулировки и намёк по виду задания

def test_first_hint_matches_kind_of_task():
    """Намёк (подсказка 1) подходит виду задания: у двоичного сложения — про разряды, у перевода — про основания.
    В 1.6.13 один намёк уходил всем заданиям темы, и заданиям на перевод попадала фраза про сложение."""
    topic = TOPICS["jbase"]
    assert NUDGES[topic] == "Отметь исходное основание и основание ответа."
    assert "основан" not in ADD_NUDGE and "разряд" in ADD_NUDGE and not any(ch.isdigit() for ch in ADD_NUDGE)
    kinds = set()
    for n in range(36):
        t = KINDS["jbase"](n)
        addition = n % 12 == 11                                   # двенадцатый подтип — двоичное сложение
        assert t["prompt"].startswith("Сложи") == addition, t["id"]
        assert t.get("nudge") == (ADD_NUDGE if addition else None), t["id"]
        assert learn_aid.school_hint_texts(junior, t)[0] == (ADD_NUDGE if addition else NUDGES[topic]), t["id"]
        kinds.add(addition)
    assert kinds == {True, False}
    manual = [t for t in junior.tasks_for(8, "inf") if t["topic"] == topic]
    assert len(manual) == 20
    addition = ["ji8base-13", "ji8base-14", "ji8base-15", "ji8base-16"]      # четыре задания на сложение
    for t in manual:
        own = ADD_NUDGE if t["id"] in addition else None
        assert t.get("nudge") == own, t["id"]
        assert learn_aid.school_hint_texts(junior, t)[0] == (own or NUDGES[topic]), t["id"]


def test_addition_page_gets_addition_nudge(client, junior8):  # noqa: F811
    """На странице задания на сложение первый намёк — про сложение, а не общий по теме перевода."""
    task = KINDS["jbase"](11)
    assert task["prompt"].startswith("Сложи")
    url = "/u2/p/inf/" + task["id"]
    token = re.search(r'name="csrf" value="([^"]+)"', client.get(url).text).group(1)
    nudge = client.post(url + "/hint", data={"csrf": token}).text
    assert "Подсказка 1 · намёк" in nudge and ADD_NUDGE in nudge
    assert NUDGES[task["topic"]] not in nudge and task["hint"] not in nudge


def test_comparison_is_worded_the_same_way():
    """Сравнение значений во всех трёх вопросах (значение выражения, столбец таблицы, сколько единиц или нулей)
    записано одинаково: «A и B совпадают / различны»; отрицание — в скобках у второй части."""
    seen = {"jlog": set(), "column": set(), "count": set()}
    for n in MANY:
        for kind in ("jlog", "jtab"):
            t = KINDS[kind](n)
            text = _expression(t["prompt"])
            if text.endswith((" совпадают", " различны")):
                assert re.fullmatch(r"A и (?:B|\(НЕ B\)) (?:совпадают|различны)", text), text
                context = "jlog" if kind == "jlog" else ("column" if t["prompt"].startswith("Заполни") else "count")
                seen[context].add(text)
    forms = {"A и B совпадают", "A и B различны", "A и (НЕ B) совпадают", "A и (НЕ B) различны"}
    assert all(forms == v for v in seen.values())
    assert junior.BY_ID["ji8table-07"]["prompt"].startswith("Заполни столбец «A и B совпадают».")


def test_inf_wording_has_no_retired_phrases():
    """Устаревшие обороты 1.6.13 не возвращаются в условия и подсказки; перед записью числа с индексом
    основания стоит слово «число» («Запиши число C2₁₆ в двоичной системе»)."""
    retired = ("имеют одинаковое значение", "имеют разное значение", "Как отрицается", "Ответ дай в",
               "Каково новое", "Каково конечное", "Каково последнее", "Найди итог", "При сложении совмести")
    tasks = junior.tasks_for(8, "inf") + [KINDS[k](n) for k in INF for n in SEEDS]
    assert len(tasks) == 120 + 3 * len(SEEDS)
    for t in tasks:
        text = " ".join((t["prompt"], t["hint"], str(t.get("nudge")), NUDGES[t["topic"]]))
        assert " / " not in t["prompt"] and "  " not in t["prompt"], t["id"]
        assert not re.search(r"^Запиши [0-9A-F]+[₀-₉]", t["prompt"]), t["prompt"]        # без слова «число»
        for phrase in retired:
            assert phrase not in text, (t["id"], phrase)
