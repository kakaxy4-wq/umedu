"""Математика 6 класса, темы 5–8 (1.6.16): jm6nd, jm6pp, jm6rn, jm6eq — по 16 заданий сразу после jm6-24.

Ответ сверяется с expr без float: expr считается точными дробями (fractions.Fraction), и каждый вариант accept
должен ему равняться. Отрицательный ответ принимается и с дефисом, и с «−» — как в jm6-14…18; в разборе минус
типографский, как в учебнике. Ещё проверяются состав и порядок id, ключи теории и карточки «Разобраться»,
подсказки без ответа, входная проверка, план дня и страницы шестиклассника."""
import ast
import re
from fractions import Fraction

import pytest

from app import junior, learn_aid, theory
from app.db import connect
from test_app import client, sid_of  # noqa: F401
from test_junior import _join, _umedu

OLD6 = ["jm6-%02d" % n for n in range(1, 25)]
OLD_TOPICS = {1: "Отношения и пропорции", 2: "Проценты", 3: "Целые числа", 4: "Простейшие уравнения"}
MATH6_TOPICS = [
    (5, "jm6nd", "НОД и НОК"),
    (6, "jm6pp", "Пропорции, проценты и масштаб"),
    (7, "jm6rn", "Положительные и отрицательные числа и модуль"),
    (8, "jm6eq", "Уравнения и координатная плоскость"),
]
GCD_LCM, PROPORTIONS, SIGNED_NUMBERS, EQUATIONS = [topic for _n, _prefix, topic in MATH6_TOPICS]
PREFIXES = tuple(prefix + "-" for _n, prefix, _topic in MATH6_TOPICS)
NEW = [t for t in junior.tasks_for(6, "math") if t["id"].startswith(PREFIXES)]
STUBS = {
    "Посмотри на числа в условии и проверь действие.",
    "Найди правило по этой теме в «Разобраться» и сравни свой случай с примером.",
    "Перечитай «Разобраться»: проверь формулу, единицы и коэффициенты.",
    "Выпиши, что известно, вспомни правило и проверь каждый шаг. Если не выходит — открой «Разобраться».",
}


def _exact(expr):
    """Значение expr точными дробями: только целые числа и арифметика, без float и без вызовов."""
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return Fraction(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = ev(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        assert isinstance(node, ast.BinOp), expr
        left, right = ev(node.left), ev(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.FloorDiv):
            return Fraction(left // right)
        if isinstance(node.op, ast.Mod):
            return left % right
        if isinstance(node.op, ast.Pow):
            assert right.denominator == 1
            return left ** int(right)
        raise AssertionError("не арифметика: " + expr)
    return ev(ast.parse(expr, mode="eval"))


def _answer(variant):
    """Вариант ответа → Fraction: «11», «-3» / «−3», «1,5» / «1.5», «-9,8» / «−9.8»."""
    return Fraction(variant.replace(",", ".").replace("−", "-"))


def _unsigned(number):
    """«-9,8» → («9», «8»): целая и дробная часть без знака."""
    whole, frac = number.lstrip("-").split(",")
    return whole, frac


def _csrf(page):
    return re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)


def _shown_hints(page):
    """Тексты подсказок, показанных на странице задания."""
    return re.findall(r'<section class="aid-hint">.*?<p>(.*?)</p>', page.text, re.S)


@pytest.fixture
def junior6(client, monkeypatch):  # noqa: F811
    """Шестиклассник на младшем пути: класс 6 при регистрации сам ставит ученика на junior."""
    _umedu(monkeypatch)
    _join(client, 6, "tima6", "Тима")
    row = connect().execute("SELECT id, grade, subjects FROM users WHERE username = 'tima6'").fetchone()
    assert (row["grade"], row["subjects"]) == (6, "junior")
    return row["id"]


# ------------------------------------------------------------------ банк

def test_grade6_old_topics_untouched():
    """Первые 24 задания и их темы на месте: ключи теории 1–4 не сдвинулись, новые блоки — только в конце."""
    math6 = junior.tasks_for(6, "math")
    assert [t["id"] for t in math6[:24]] == OLD6
    assert [t["id"] for t in math6][24:88] == [t["id"] for t in NEW] and len(NEW) == 64
    assert list(junior.topic_keys(6, "math")) == [OLD_TOPICS[n] for n in (1, 2, 3, 4)] + [t for _n, _p, t in MATH6_TOPICS]
    assert [junior.BY_ID[tid]["topic"] for tid in OLD6] == [OLD_TOPICS[(n - 1) // 6 + 1] for n in range(1, 25)]
    assert [junior.theory_key_of(junior.BY_ID[tid]) for tid in OLD6] == [1] * 6 + [2] * 6 + [3] * 6 + [4] * 6
    counts = junior.counts()
    # В 7 классе с 1.6.17 — 24 старых + 4×16 новых заданий.
    assert (counts[(5, "math")], counts[(6, "math")], counts[(7, "math")], counts[(8, "math")]) == (91, 91, 91, 147)
    assert counts[(6, "russian")] == 88 and [s["id"] for s in junior.subjects_for(6)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    ids = [t["id"] for t in junior.TASKS]
    assert len(set(ids)) == len(ids) and ids.index("jm6-24") < ids.index("jm6nd-01") < ids.index("jm6eq-16")
    for n, _prefix, _topic in MATH6_TOPICS:
        assert junior.theory_key_exists("jr-math-6", n) and not junior.theory_key_exists("jr-math-6", 9)
        assert junior.theory_key_exists("jr-math-7", n)  # в 7 классе свои темы 5–8


@pytest.mark.parametrize("n,prefix,topic", MATH6_TOPICS)
def test_grade6_math_block(n, prefix, topic):
    """Блок из 16 без пропусков на своём месте, теория — номер n jr-math-6; ответ, разбор и подсказка согласованы."""
    math6 = junior.tasks_for(6, "math")
    block = [t for t in math6 if t["id"].startswith(prefix + "-")]
    assert [t["id"] for t in block] == ["%s-%02d" % (prefix, k) for k in range(1, 17)]
    assert math6[24 + (n - 5) * 16:24 + (n - 4) * 16] == block                    # на своём месте после jm6-24
    assert {t["topic"] for t in block} == {topic} and {(t["grade"], t["subject"]) for t in block} == {(6, "math")}
    assert junior.topic_keys(6, "math")[topic] == n
    assert junior.theory_key_exists("jr-math-6", n) and theory.get("jr-math-6", n)["topic"] == topic
    assert len({t["prompt"] for t in block}) == 16 and len({t["accept"][0] for t in block}) == 16   # без дублей
    for t in block:
        first = t["accept"][0]
        assert "expr" in t, t["id"]
        value = _exact(t["expr"])                                   # ответ пересчитан дробями, без float
        assert all(_answer(a) == value for a in t["accept"]), t["id"]
        shown = "−" + first[1:] if first.startswith("-") else first  # в разборе минус типографский, как в учебнике
        assert shown in t["explain"] and t["explain"].endswith("."), t["id"]                 # разбор — с ответом
        if first.startswith("-"):                                       # отрицательное принимается и с «−» …
            assert "−" + first[1:] in t["accept"], t["id"]
        if "," in first:                                                # … а десятичная дробь — и с точкой
            assert first.replace(",", ".") in t["accept"], t["id"]
        assert len(re.findall(r"[.!?…](?=\s|$)", t["explain"])) >= 2, t["id"]               # и по шагам
        assert t["hint"] and junior.hint_for(t) == t["hint"], t["id"]
        assert junior.hint_for(t) not in STUBS and junior.hint_for(t) != learn_aid.minimal_nudge(t), t["id"]
        nudge, full = learn_aid.school_hint_texts(junior, t)
        assert full == t["hint"], t["id"]                            # своя подсказка доходит до ученика
        secret = t["accept"] + sorted({a[1:] for a in t["accept"] if a[0] in "-−"})   # и модуль отрицательного ответа
        for text in (t["hint"], junior.hint_for(t), nudge):          # ни в одной подсказке нет ответа
            assert all(a not in text for a in secret) and not learn_aid.leaks(text, secret), (t["id"], text)
        assert " / " not in t["prompt"], t["id"]                         # « / » в условии — перенос строки
        assert re.search(r"(Напиши|запиши) ", t["prompt"]) and t["prompt"].endswith("."), t["id"]   # как записать ответ
        assert not t["choices"] and "figure" not in t, t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)
        assert not junior.check(t, "") and not junior.check(t, "___нет___")
        assert not junior.check(t, str(value + 1)), t["id"]                # соседнее значение — уже ошибка
        if value < 0:                                                      # минус обязателен: модуль ответа не подходит
            assert not junior.check(t, str(-value)), t["id"]
        if value.denominator > 1:                                          # десятичная дробь: целая часть — не ответ
            assert not junior.check(t, str(int(value))), t["id"]


def test_grade6_integer_answers():
    """Целое — цифрами: положительное в одном виде (цифровая клавиатура), отрицательное — с дефисом и с «−»,
    так же, как в прежних jm6-14…18; на цифровой клавиатуре минуса нет, поэтому она не предлагается."""
    positive = [t for t in NEW if t["accept"][0].isdigit()]
    negative = [t for t in NEW if t["accept"][0].startswith("-") and t["accept"][0][1:].isdigit()]
    assert (len(positive), len(negative)) == (37, 10)
    assert [junior.BY_ID[tid]["accept"] for tid in ("jm6-14", "jm6-15", "jm6-16", "jm6-18")] == [
        ["-7", "−7"], ["-10", "−10"], ["-21", "−21"], ["-4", "−4"]]      # образец записи — прежние задания 6 класса
    for t in positive:
        assert t["accept"] == [t["accept"][0]] and _exact(t["expr"]) == int(t["accept"][0]) > 0, t["id"]
        assert junior.public(t)["numeric"] and not junior.public(t)["letter"], t["id"]   # целое — цифровая клавиатура
    for t in negative:
        first = t["accept"][0]
        assert t["accept"] == [first, "−" + first[1:]] and _exact(t["expr"]) == int(first) < 0, t["id"]   # −6 и −6
        assert not junior.public(t)["numeric"] and not junior.public(t)["letter"], t["id"]   # минус нужен — полная клавиатура
    assert all(t["topic"] in (SIGNED_NUMBERS, EQUATIONS) for t in negative)   # минус — только в темах о нём


def test_grade6_decimal_answers():
    """Десятичная дробь — и с запятой, и с точкой; отрицательная — во всех четырёх записях (−9,8, −9.8 и с дефисом);
    запись короткая: без нуля в конце, а целое десятичной дробью не пишут."""
    rest = [t for t in NEW if not t["accept"][0].isdigit() and not t["accept"][0][1:].isdigit()]
    positive = [t for t in rest if not t["accept"][0].startswith("-")]
    negative = [t for t in rest if t["accept"][0].startswith("-")]
    assert (len(positive), len(negative)) == (13, 4) and len(positive) + len(negative) + 47 == 64   # 47 — целые
    for t in positive:
        comma = t["accept"][0]
        assert t["accept"] == [comma, comma.replace(",", ".")] and "," in comma, t["id"]
        assert not junior.public(t)["numeric"], t["id"]                  # запятая должна быть доступна на клавиатуре
    for t in negative:
        whole, frac = _unsigned(t["accept"][0])
        assert t["accept"] == ["-%s,%s" % (whole, frac), "−%s,%s" % (whole, frac),       # −9,8 и −9,8 …
                               "-%s.%s" % (whole, frac), "−%s.%s" % (whole, frac)], t["id"]   # … и с дефисом
        assert not junior.public(t)["numeric"], t["id"]                  # нужны и минус, и запятая — обычная клавиатура
    for t in positive + negative:
        first = t["accept"][0]
        whole, frac = _unsigned(first)
        assert whole.isdigit() and frac.isdigit() and frac[-1] != "0", t["id"]     # «0,5», а не «,5»; «1,5», а не «1,50»
        assert _exact(t["expr"]) == _answer(first) and _answer(first).denominator > 1, t["id"]   # целое — не «6,0»
        for given in (first.replace(",", " "), first + "0"):                        # запятую не заменяют пробелом,
            assert not junior.check(t, given), (t["id"], given)                    # и лишний ноль в конце — другая запись
    assert not [t for t in NEW if len(t["accept"]) == 3]                 # «740, 740,0 и 740.0» здесь нет: целое — цифрами


def test_grade6_hints_are_own():
    """64 разных подсказки-метода, ни одна не совпадает с подсказкой другого задания банка; условия и разборы
    новых заданий тоже не повторяются — ни внутри 6 класса, ни в остальном банке."""
    hints = [t["hint"] for t in NEW]
    assert len(set(hints)) == 64 and min(map(len, hints)) >= 45
    assert len({t["prompt"] for t in NEW}) == 64 and len({t["explain"] for t in NEW}) == 64
    others = [t for t in junior.TASKS if not t["id"].startswith(PREFIXES)]
    assert not set(hints) & {t.get("hint") for t in others}
    assert not {t["prompt"] for t in NEW} & {t["prompt"] for t in others}
    assert not {t["explain"] for t in NEW} & {t["explain"] for t in others}


@pytest.mark.parametrize("n,prefix,topic", MATH6_TOPICS)
def test_grade6_theory_card(n, prefix, topic):
    """Карточка jr-math6-0n: проверенная, по своей теме, с четырьмя шагами, ответом и разделом «Углубиться»."""
    path = theory.ROOT / ("jr-math6-%02d.md" % n)
    item = theory.parse(path)
    assert (item["slug"], item["exam_id"], item["key"], item["topic"], item["status"]) == (
        "jr-math6-%02d" % n, "jr-math-6", n, topic, "verified")
    source = path.read_text(encoding="utf-8")
    assert "subject: математика, 6 класс\n" in source and "kim_number: %d\n" % n in source   # карточка именно 6 класса
    shown = theory.get("jr-math-6", n)
    assert all(str(shown[part]) == str(item[part]) for part in ("rule", "example", "mistakes", "deep"))
    assert 2 <= item["minutes"] <= 6
    example = str(item["example"])
    assert re.findall(r'aria-label="Шаг (\d)"', example) == ["1", "2", "3", "4"]
    answer = re.findall(r'<p class="th-answer">(.*?)</p>', example)
    assert len(answer) == 1 and answer[0].startswith("Ответ:") and not answer[0].rstrip().endswith(".")
    plain = re.sub(r"<[^>]+>", "", str(item["mistakes"]))
    assert str(item["deep"]) and len(re.findall(r"[.!?](?=\s|$)", plain)) >= 3   # не меньше трёх ошибок
    text = re.sub(r"<[^>]+>", "", str(item["rule"]) + example + str(item["mistakes"]))
    assert "генератор" not in text.lower()


# ------------------------------------------------------------------ шестиклассник в приложении

def test_grade6_subject_page_lists_all_topics(client, junior6):  # noqa: F811
    """Страница математики: восемь тем, у каждой «Разобраться» и «Входная проверка», у новых — по 16 заданий.
    Пары, «лишнее» и картинка лежат в прежних темах и считаются вместе с ними."""
    page = client.get("/u2/p/math")
    assert page.status_code == 200 and "Верно 0 из 91" in page.text
    groups = page.context["view"]["groups"]
    assert [g["topic"] for g in groups] == [OLD_TOPICS[n] for n in (1, 2, 3, 4)] + [t for _n, _p, t in MATH6_TOPICS]
    assert [g["theory_key"] for g in groups] == list(range(1, 9))
    assert [g["total"] for g in groups] == [6, 8, 7, 6, 16, 16, 16, 16] and page.context["view"]["total"] == 91
    for g in groups[:4]:                                     # старые темы — по 6 прежних заданий, новые форматы — тем же счётом
        assert sum(1 for t in g["tasks"] if not t.get("format")) == 6 and g["state"] == "new"
        assert g["theory"]["href"] == "/u2/learn/jr-math-6/%d" % g["theory_key"]
    assert [(t["id"], g["topic"]) for g in groups[:4] for t in g["tasks"] if t.get("format")] == [
        ("match6-01", OLD_TOPICS[2]), ("picture6-01", OLD_TOPICS[2]), ("odd6-01", OLD_TOPICS[3])]
    for g in groups[4:]:
        assert g["state"] == "new" and g["next_id"] == g["tasks"][0]["id"]
        assert g["theory"]["href"] == "/u2/learn/jr-math-6/%d" % g["theory_key"] and not g["theory"]["seen"]
        assert f'href="{g["theory"]["href"]}"' in page.text and f'href="/u2/entry/math/{g["theory_key"]}"' in page.text
    assert page.text.count("<summary>Все задания (16)</summary>") == 4
    assert page.text.count("<summary>Все задания (8)</summary>") == 1
    assert page.text.count("<summary>Все задания (7)</summary>") == 1
    assert page.context["view"]["resume"]["href"] == "/u2/p/math/jm6-01"   # начало курса не сдвинулось


@pytest.mark.parametrize("n,prefix,topic", MATH6_TOPICS)
def test_grade6_theory_page_and_first_task(client, junior6, n, prefix, topic):  # noqa: F811
    """«Разобраться» новой темы открывается, помечается прочитанным и ведёт к первому заданию темы."""
    page = client.get("/u2/learn/jr-math-6/%d" % n)
    assert page.status_code == 200
    assert page.context["th"]["topic"] == topic and page.context["th"]["minutes"] == theory.get("jr-math-6", n)["minutes"]
    assert f'<h1 class="th-title">{topic}</h1>' in page.text
    for part in ("Правило", "Разобранный пример", "Типичные ошибки", "Углубиться", "Понятно — к заданию"):
        assert part in page.text, part
    assert f'class="u2-btn th-go" href="/u2/p/math/{prefix}-01"' in page.text
    assert client.get("/u2/learn/jr-math-6/9").status_code == 404          # девятой темы нет
    assert client.get("/u2/learn/jr-math-7/%d" % n).status_code == 404     # карточка другого класса недоступна
    assert client.get("/u2/learn/jr-math-5/%d" % n).status_code == 404     # карточка 5 класса с тем же номером — чужая
    assert theory.seen_keys(connect(), junior6, "jr-math-6") == {str(n)}    # прочитанной считается только своя


@pytest.mark.parametrize("tid", ["jm6nd-14", "jm6pp-02", "jm6rn-07", "jm6eq-04", "jm6eq-16"])
def test_grade6_task_page_accepts_every_answer_form(client, junior6, tid):  # noqa: F811
    """Страница нового задания: условие и «Проверить», без подсказки и разбора; каждый вариант accept
    засчитывается — в том числе отрицательное число с дефисом и с «−», десятичная дробь с запятой и с точкой."""
    task = junior.BY_ID[tid]
    url = "/u2/p/math/" + tid
    page = client.get(url)
    assert page.status_code == 200 and task["prompt"] in page.text
    assert page.text.count(">Проверить</button>") == 1
    assert task["hint"] not in page.text and task["explain"] not in page.text
    assert _shown_hints(page) == [] and page.text.count("Подсказка</button>") == 1
    token = _csrf(page)
    nxt = junior.next_open(6, "math", tid, {tid})
    for given in task["accept"]:
        r = client.post(url, data={"csrf": token, "answer": given})
        assert r.status_code == 200 and "Верно!" in r.text and task["explain"] in r.text, (tid, given)
        assert "Почти" not in r.text
        further = f'<a class="u2-btn" href="/u2/p/math/{nxt["id"]}">Дальше</a>' in r.text if nxt else False
        assert further == (nxt is not None)                             # у последнего задания темы «Дальше» есть


@pytest.mark.parametrize("tid,wrong,n", [("jm6nd-14", "18", 5), ("jm6pp-11", "204", 6), ("jm6rn-07", "9,8", 7),
                                         ("jm6eq-04", "6", 8)])
def test_grade6_hint_levels_and_reveal(client, junior6, tid, wrong, n):  # noqa: F811
    """После ошибки — «Почти» и ссылка на новую теорию своей темы; намёк без ответа, полная подсказка — метод
    из банка; после второй ошибки показываются ответ и разбор. Ошибочный ответ правдоподобный: потерян минус
    или взят промежуточный результат."""
    task = junior.BY_ID[tid]
    assert task["topic"] == MATH6_TOPICS[n - 5][2] and not junior.check(task, wrong), (tid, wrong)
    url = "/u2/p/math/" + tid
    token = _csrf(client.get(url))
    retry = client.post(url, data={"csrf": token, "answer": wrong})
    assert retry.status_code == 200 and "Почти" in retry.text and "Правильный ответ:" not in retry.text
    link = re.search(r'class="u2-btn ghost jr-try-theory" href="([^"]+)"', retry.text)
    assert link and link.group(1) == "/u2/learn/jr-math-6/%d" % n     # «Открыть теорию» — к карточке своей темы
    assert task["hint"] not in retry.text
    first = client.post(url + "/hint", data={"csrf": token})
    second = client.post(url + "/hint", data={"csrf": token})
    assert "Подсказка 1" in first.text and "Подсказка 2" not in first.text
    assert "Подсказка 2" in second.text
    assert task["hint"] not in first.text and task["hint"] in second.text
    for page in (first, second):
        for text in _shown_hints(page):
            assert all(a not in text for a in task["accept"]), text
    assert "Ещё подсказка" not in second.text                      # уровней всего два
    revealed = client.post(url, data={"csrf": token, "answer": wrong})
    assert "Правильный ответ:" in revealed.text and f"<b>{task['accept'][0]}</b>" in revealed.text
    assert task["explain"] in revealed.text and "Почти" not in revealed.text
    assert "Две ошибки подряд" in revealed.text                     # предложили вернуться к теории
    assert theory.offer(connect(), junior6, "jr-math-6", n)
    assert f'class="u2-btn" href="/u2/learn/jr-math-6/{n}">Разобраться</a>' in revealed.text


def test_grade6_entry_check_on_new_topic(client, junior6):  # noqa: F811
    """Входная проверка новой темы собирается из её заданий: пять-семь штук, без чужих тем."""
    for n, _prefix, topic in MATH6_TOPICS:
        assert learn_aid.entry_ready(junior, 6, "math", topic)
        assert f'aria-label="Входная проверка: {topic}"' in client.get("/u2/p/math").text
        items = learn_aid.pick_entry_tasks(junior, 6, "math", topic, rng=learn_aid.entry_rng(junior6, "jr-math-6", topic, 0))
        assert 5 <= len(items) <= 7 and {t["topic"] for t in items} == {topic}
        page = client.get("/u2/entry/math/%d" % n)
        assert page.status_code == 200 and "Входная проверка: %s" % topic in page.text
        shown = page.context["items"]
        assert 5 <= len(shown) <= 7 and {t["topic"] for t in shown} == {topic}
    assert client.get("/u2/entry/math/9").status_code == 404


def test_grade6_day_plan_unchanged_for_fresh_student(junior6):
    """План дня нового ученика начинается по-прежнему с теории к первой теме и jm6-01; «Дальше» идёт по банку."""
    with connect() as conn:
        plan = junior.today_plan(conn, junior6, 6)
    math = [it for it in plan["items"] if it["subject"] == "math"]
    assert [it["kind"] for it in math] == ["theory", "task"] and math[1]["id"] == "jm6-01"
    assert math[0]["href"] == "/u2/learn/jr-math-6/1" and math[0]["key"] == 1 and math[0]["topic"] == OLD_TOPICS[1]
    assert plan["used"]["math"] <= junior.SUBJECT_DAY_MINUTES
    assert junior.next_open(6, "math", "jm6-24", set())["id"] == "jm6nd-01"
    assert junior.next_open(6, "math", "jm6nd-16", set())["id"] == "jm6pp-01"
    assert junior.next_open(6, "math", "jm6pp-16", set())["id"] == "jm6rn-01"
    assert junior.next_open(6, "math", "jm6rn-16", set())["id"] == "jm6eq-01"
    assert junior.next_open(6, "math", "jm6eq-16", set()) is None
    order = [t["id"] for t in junior.tasks_for(6, "math")]               # «Дальше» всегда следующее задание банка …
    course = [t["id"] for t in junior.tasks_for(6, "math") if not t.get("format")]
    for current, following in zip(course, course[1:]):
        assert junior.next_open(6, "math", current, set())["id"] == following, current
    assert junior.next_open(6, "math", "jm6nd-01", set(course[:40]))["id"] == "jm6pp-01"   # … решённые перескакиваются


@pytest.mark.parametrize("n,prefix,topic", MATH6_TOPICS)
def test_grade6_gap_on_new_topic_goes_to_plan(client, junior6, n, prefix, topic):  # noqa: F811
    """Пробел по новой теме (входная проверка сдана плохо) ставит её задание в план дня вместе с её теорией."""
    scope = learn_aid.school_scope(6, "math", False)
    items = [t["id"] for t in junior.tasks_for(6, "math") if t["topic"] == topic][:5]
    with connect() as conn:
        result, _ = learn_aid.entry_submit(conn, junior6, scope, topic, items, [True, True, False, False, False],
                                           ["", "", "", "", ""], learn_aid.entry_count(conn, junior6, scope, topic))
        assert result and result["status"] == "gap"
        plan = junior.today_plan(conn, junior6, 6)
    math = [it for it in plan["items"] if it["subject"] == "math"]
    task = next(it for it in math if it["kind"] == "task")
    lesson = next(it for it in math if it["kind"] == "theory")
    assert (task["id"], task["topic"], task["why"]) == (prefix + "-01", topic, "пробел")
    assert (lesson["key"], lesson["href"], lesson["prompt"]) == (n, "/u2/learn/jr-math-6/%d" % n, "Разобраться: " + topic)
    page = client.get("/u2/today")
    assert "Разобраться: " + topic in page.text and 'href="/u2/p/math/%s-01"' % prefix in page.text
