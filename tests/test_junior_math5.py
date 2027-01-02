"""Математика 5 класса, темы 5–8 (1.6.15): jm5dv, jm5fr, jm5dc, jm5tx — по 16 заданий сразу после jm5-24.

Ответ сверяется с expr без float: expr считается точными дробями (fractions.Fraction), и каждый вариант accept
должен ему равняться. Ещё проверяются состав и порядок id, ключи теории и карточки «Разобраться», подсказки
без ответа, входная проверка, план дня и страницы пятиклассника."""
import ast
import re
from fractions import Fraction
from math import gcd

import pytest

from app import junior, learn_aid, theory
from app.db import connect
from test_app import client, sid_of  # noqa: F401
from test_junior import _join, _umedu

OLD5 = ["jm5-%02d" % n for n in range(1, 25)]
OLD_TOPICS = {1: "Натуральные числа и порядок действий", 2: "Обыкновенные дроби", 3: "Десятичные дроби",
              4: "Площадь и объём"}
MATH5_TOPICS = [
    (5, "jm5dv", "Делимость натуральных чисел"),
    (6, "jm5fr", "Действия с обыкновенными дробями"),
    (7, "jm5dc", "Десятичные дроби: умножение, деление, округление"),
    (8, "jm5tx", "Текстовые задачи 5 класса"),
]
DIVISIBILITY, FRACTIONS, DECIMALS, WORD_PROBLEMS = [topic for _n, _prefix, topic in MATH5_TOPICS]
PREFIXES = tuple(prefix + "-" for _n, prefix, _topic in MATH5_TOPICS)
NEW = [t for t in junior.tasks_for(5, "math") if t["id"].startswith(PREFIXES)]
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
    """Вариант ответа → Fraction: «3/4», смешанное «2 3/4», «32,7» / «32.7», «11» / «11,0»."""
    text = variant.replace(",", ".")
    parts = re.fullmatch(r"(\d+) (\d+)/(\d+)", text)
    if parts:
        return Fraction(int(parts[1])) + Fraction(int(parts[2]), int(parts[3]))
    if "/" in text:
        num, den = text.split("/")
        return Fraction(int(num), int(den))
    return Fraction(text)


def _finite_decimal(den):
    den = int(den)
    while den % 2 == 0:
        den //= 2
    while den % 5 == 0:
        den //= 5
    return den == 1


def _csrf(page):
    return re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)


def _shown_hints(page):
    """Тексты подсказок, показанных на странице задания."""
    return re.findall(r'<section class="aid-hint">.*?<p>(.*?)</p>', page.text, re.S)


@pytest.fixture
def junior5(client, monkeypatch):  # noqa: F811
    """Пятиклассник на младшем пути: класс 5 при регистрации сам ставит ученика на junior."""
    _umedu(monkeypatch)
    _join(client, 5, "tema5", "Тёма")
    row = connect().execute("SELECT id, grade, subjects FROM users WHERE username = 'tema5'").fetchone()
    assert (row["grade"], row["subjects"]) == (5, "junior")
    return row["id"]


# ------------------------------------------------------------------ банк

def test_grade5_old_topics_untouched():
    """Первые 24 задания и их темы на месте: ключи теории 1–4 не сдвинулись, новые блоки — только в конце."""
    math5 = junior.tasks_for(5, "math")
    assert [t["id"] for t in math5[:24]] == OLD5
    assert [t["id"] for t in math5][24:88] == [t["id"] for t in NEW] and len(NEW) == 64
    assert list(junior.topic_keys(5, "math")) == [OLD_TOPICS[n] for n in (1, 2, 3, 4)] + [t for _n, _p, t in MATH5_TOPICS]
    assert [junior.theory_key_of(junior.BY_ID[tid]) for tid in OLD5] == [1] * 6 + [2] * 6 + [3] * 6 + [4] * 6
    counts = junior.counts()
    # (6, "math") с 1.6.16 — 88: 24 старых + 4×16 новых тем математики 6 класса (jm6nd, jm6pp, jm6rn, jm6eq)
    # В 7 классе с 1.6.17 — 24 старых + 4×16 новых заданий.
    assert (counts[(5, "math")], counts[(6, "math")], counts[(7, "math")], counts[(8, "math")]) == (91, 91, 91, 147)
    assert counts[(5, "russian")] == 98 and [s["id"] for s in junior.subjects_for(5)] == ["math", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    ids = [t["id"] for t in junior.TASKS]
    assert len(set(ids)) == len(ids) and ids.index("jm5-24") < ids.index("jm5dv-01") < ids.index("jm5tx-16")
    for n, _prefix, _topic in MATH5_TOPICS:
        assert junior.theory_key_exists("jr-math-5", n) and not junior.theory_key_exists("jr-math-5", 9)
        # с 1.6.16 у 6 класса свои темы 5–8 (карточки jr-math6-05…08, другие темы), с 1.6.17 у 7 класса тоже есть свои темы 5–8
        assert junior.theory_key_exists("jr-math-6", n) and junior.theory_key_exists("jr-math-7", n)


@pytest.mark.parametrize("n,prefix,topic", MATH5_TOPICS)
def test_grade5_math_block(n, prefix, topic):
    """Блок из 16 без пропусков на своём месте, теория — номер n jr-math-5; ответ, разбор и подсказка согласованы."""
    math5 = junior.tasks_for(5, "math")
    block = [t for t in math5 if t["id"].startswith(prefix + "-")]
    assert [t["id"] for t in block] == ["%s-%02d" % (prefix, k) for k in range(1, 17)]
    assert math5[24 + (n - 5) * 16:24 + (n - 4) * 16] == block                    # после jm5-24 и прежних новых тем
    assert {t["topic"] for t in block} == {topic} and {(t["grade"], t["subject"]) for t in block} == {(5, "math")}
    assert junior.topic_keys(5, "math")[topic] == n
    assert junior.theory_key_exists("jr-math-5", n) and theory.get("jr-math-5", n)["topic"] == topic
    assert len({t["prompt"] for t in block}) == 16 and len({t["accept"][0] for t in block}) == 16   # без дублей
    for t in block:
        first = t["accept"][0]
        assert "expr" in t, t["id"]
        value = _exact(t["expr"])                                   # ответ пересчитан дробями, без float
        assert value > 0 and all(_answer(a) == value for a in t["accept"]), t["id"]
        assert first in t["explain"] and t["explain"].endswith("."), t["id"]                 # разбор — с ответом
        assert len(re.findall(r"[.!?…](?=\s|$)", t["explain"])) >= 2, t["id"]               # и по шагам
        assert t["hint"] and junior.hint_for(t) == t["hint"], t["id"]
        assert junior.hint_for(t) not in STUBS and junior.hint_for(t) != learn_aid.minimal_nudge(t), t["id"]
        nudge, full = learn_aid.school_hint_texts(junior, t)
        assert full == t["hint"], t["id"]                            # своя подсказка доходит до ученика
        for text in (t["hint"], junior.hint_for(t), nudge):          # ни в одной подсказке нет ответа
            assert all(a not in text for a in t["accept"]) and not learn_aid.leaks(text, t["accept"]), (t["id"], text)
        assert " / " not in t["prompt"], t["id"]                         # « / » в условии — перенос строки
        assert re.search(r"(Напиши|запиши) ", t["prompt"]) and t["prompt"].endswith("."), t["id"]   # как записать ответ
        assert not t["choices"] and "figure" not in t, t["id"]
        for a in t["accept"]:
            assert junior.check(t, a), (t["id"], a)
        assert not junior.check(t, "") and not junior.check(t, "___нет___")
        assert not junior.check(t, str(value + 1)), t["id"]                # соседнее значение — уже ошибка
        if value.denominator > 1:                                   # ответ просят несократимым
            assert not junior.check(t, "%d/%d" % (2 * value.numerator, 2 * value.denominator)), t["id"]


def test_grade5_fraction_answers():
    """Дробный ответ — несократимая дробь через слэш; ещё принимаются смешанное число и конечная десятичная запись."""
    seen = 0
    for t in NEW:
        first = t["accept"][0]
        if "/" not in first:
            continue
        seen += 1
        num, den = map(int, first.split("/"))
        assert num > 0 and den > 1 and gcd(num, den) == 1 and _finite_decimal(den), t["id"]
        decimals = {a for a in t["accept"] if "," in a or "." in a}
        assert {a.replace(",", ".") for a in decimals} == {"%.15g" % (num / den)}, t["id"]
        assert any("," in a for a in decimals) and any("." in a for a in decimals), t["id"]
        mixed = "%d %d/%d" % (num // den, num % den, den)
        assert (mixed in t["accept"]) == (num > den), t["id"]        # больше единицы — принимается и смешанным числом
        assert not any(" " in a for a in t["accept"] if a != mixed), t["id"]
        view = junior.public(t)
        assert not view["numeric"] and not view["letter"], t["id"]       # обычная клавиатура: слэш можно ввести
    assert seen == 12


def test_grade5_decimal_answers():
    """Десятичный ответ — и с запятой, и с точкой; целый результат в теме десятичных дробей — ещё и с «,0»."""
    decimal = [t for t in NEW if t["topic"] in (DECIMALS, WORD_PROBLEMS) and _answer(t["accept"][0]).denominator > 1]
    tenths = [t for t in NEW if t["topic"] in (DECIMALS, WORD_PROBLEMS) and len(t["accept"]) == 3]
    plain = [t for t in NEW if t["topic"] in (DECIMALS, WORD_PROBLEMS) and len(t["accept"]) == 1]
    assert (len(decimal), len(tenths), len(plain)) == (14, 4, 14)
    for t in decimal:
        comma = t["accept"][0]
        assert t["accept"] == [comma, comma.replace(",", ".")] and "," in comma, t["id"]
        assert not junior.public(t)["numeric"], t["id"]                  # запятая должна быть доступна на клавиатуре
    for t in tenths:                                                    # 740, 740,0 и 740.0 — одно число
        number = t["accept"][0]
        assert t["accept"] == [number, number + ",0", number + ".0"] and number.isdigit(), t["id"]
        assert not junior.public(t)["numeric"], t["id"]
    for t in plain:
        assert t["accept"][0].isdigit() and junior.public(t)["numeric"], t["id"]   # целое — цифровая клавиатура


def test_grade5_hints_are_own():
    """64 разных подсказки-метода, ни одна не совпадает с подсказкой другого задания банка."""
    hints = [t["hint"] for t in NEW]
    assert len(set(hints)) == 64 and min(map(len, hints)) >= 45
    others = [t for t in junior.TASKS if not t["id"].startswith(PREFIXES)]
    assert not set(hints) & {t.get("hint") for t in others}
    assert not {t["prompt"] for t in NEW} & {t["prompt"] for t in others}
    assert not {t["explain"] for t in NEW} & {t["explain"] for t in others}


@pytest.mark.parametrize("n,prefix,topic", MATH5_TOPICS)
def test_grade5_theory_card(n, prefix, topic):
    """Карточка jr-math5-0n: проверенная, по своей теме, с четырьмя шагами, ответом и разделом «Углубиться»."""
    item = theory.parse(theory.ROOT / ("jr-math5-%02d.md" % n))
    assert (item["exam_id"], item["key"], item["topic"], item["status"]) == ("jr-math-5", n, topic, "verified")
    shown = theory.get("jr-math-5", n)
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


# ------------------------------------------------------------------ пятиклассник в приложении

def test_grade5_subject_page_lists_all_topics(client, junior5):  # noqa: F811
    """Страница математики: восемь тем, у каждой «Разобраться» и «Входная проверка», у новых — по 16 заданий.
    Пары, «лишнее» и картинка лежат в прежних темах и считаются вместе с ними — решение такого задания двигает счёт."""
    page = client.get("/u2/p/math")
    assert page.status_code == 200 and "Верно 0 из 91" in page.text
    groups = page.context["view"]["groups"]
    assert [g["topic"] for g in groups] == [OLD_TOPICS[n] for n in (1, 2, 3, 4)] + [t for _n, _p, t in MATH5_TOPICS]
    assert [g["theory_key"] for g in groups] == list(range(1, 9))
    assert [g["total"] for g in groups] == [6, 7, 7, 7, 16, 16, 16, 16] and page.context["view"]["total"] == 91
    for g in groups[:4]:                                     # старые темы — по 6 прежних заданий, новые форматы — тем же счётом
        assert sum(1 for t in g["tasks"] if not t.get("format")) == 6 and g["state"] == "new"
        assert g["theory"]["href"] == "/u2/learn/jr-math-5/%d" % g["theory_key"]
    assert [(t["id"], g["topic"]) for g in groups[:4] for t in g["tasks"] if t.get("format")] == [
        ("match5-01", OLD_TOPICS[2]), ("odd5-01", OLD_TOPICS[3]), ("picture5-01", OLD_TOPICS[4])]
    for g in groups[4:]:
        assert g["state"] == "new" and g["next_id"] == g["tasks"][0]["id"]
        assert g["theory"]["href"] == "/u2/learn/jr-math-5/%d" % g["theory_key"] and not g["theory"]["seen"]
        assert f'href="{g["theory"]["href"]}"' in page.text and f'href="/u2/entry/math/{g["theory_key"]}"' in page.text
    assert page.text.count("<summary>Все задания (16)</summary>") == 4
    assert page.text.count("<summary>Все задания (7)</summary>") == 3
    assert page.context["view"]["resume"]["href"] == "/u2/p/math/jm5-01"   # начало курса не сдвинулось
    # решённое задание нового формата считается в теме, в предмете и на «Уроках»
    odd = junior.BY_ID["odd5-01"]
    token = _csrf(client.get("/u2/p/math/" + odd["id"]))
    result = client.post("/u2/p/math/" + odd["id"], data={"csrf": token, "answer": odd["accept"][0]})
    assert result.status_code == 200 and result.context["res"]["ok"]
    page = client.get("/u2/p/math")
    assert "Верно 1 из 91" in page.text
    decimals = next(g for g in page.context["view"]["groups"] if g["topic"] == odd["topic"])
    assert (decimals["done"], decimals["total"], decimals["state"]) == (1, 7, "progress")
    assert page.context["view"]["resume"]["label"] == "Продолжить: " + odd["topic"]
    assert "Верно 1 из 91" in client.get("/u2/subjects").text


@pytest.mark.parametrize("n,prefix,topic", MATH5_TOPICS)
def test_grade5_theory_page_and_first_task(client, junior5, n, prefix, topic):  # noqa: F811
    """«Разобраться» новой темы открывается, помечается прочитанным и ведёт к первому заданию темы."""
    page = client.get("/u2/learn/jr-math-5/%d" % n)
    assert page.status_code == 200
    assert page.context["th"]["topic"] == topic and page.context["th"]["minutes"] == theory.get("jr-math-5", n)["minutes"]
    assert f'<h1 class="th-title">{topic}</h1>' in page.text
    for part in ("Правило", "Разобранный пример", "Типичные ошибки", "Углубиться", "Понятно — к заданию"):
        assert part in page.text, part
    assert f'class="u2-btn th-go" href="/u2/p/math/{prefix}-01"' in page.text
    assert str(n) in theory.seen_keys(connect(), junior5, "jr-math-5")
    assert client.get("/u2/learn/jr-math-5/9").status_code == 404          # девятой темы нет
    assert client.get("/u2/learn/jr-math-6/%d" % n).status_code == 404     # карточка другого класса недоступна


@pytest.mark.parametrize("tid", ["jm5dv-08", "jm5fr-05", "jm5dc-13", "jm5tx-16"])
def test_grade5_task_page_accepts_every_answer_form(client, junior5, tid):  # noqa: F811
    """Страница нового задания: условие и «Проверить», без подсказки и разбора; каждый вариант accept
    засчитывается — в том числе смешанное число и десятичная дробь с точкой."""
    task = junior.BY_ID[tid]
    url = "/u2/p/math/" + tid
    page = client.get(url)
    assert page.status_code == 200 and task["prompt"] in page.text
    assert page.text.count(">Проверить</button>") == 1
    assert task["hint"] not in page.text and task["explain"] not in page.text
    assert _shown_hints(page) == [] and page.text.count("Подсказка</button>") == 1
    token = _csrf(page)
    nxt = junior.next_open(5, "math", tid, {tid})
    for given in task["accept"]:
        r = client.post(url, data={"csrf": token, "answer": given})
        assert r.status_code == 200 and "Верно!" in r.text and task["explain"] in r.text, (tid, given)
        assert "Почти" not in r.text
        further = f'<a class="u2-btn" href="/u2/p/math/{nxt["id"]}">Дальше</a>' in r.text if nxt else False
        assert further == (nxt is not None)                             # у последнего задания темы «Дальше» есть



def test_grade5_hint_levels_and_reveal(client, junior5):  # noqa: F811
    """После ошибки — «Почти» и ссылка на новую теорию; намёк без ответа, полная подсказка — метод из банка;
    после второй ошибки показываются ответ и разбор."""
    task = junior.BY_ID["jm5dv-14"]
    url = "/u2/p/math/jm5dv-14"
    token = _csrf(client.get(url))
    wrong = {"csrf": token, "answer": "998"}
    retry = client.post(url, data=wrong)
    assert retry.status_code == 200 and "Почти" in retry.text and "Правильный ответ:" not in retry.text
    link = re.search(r'class="u2-btn ghost jr-try-theory" href="([^"]+)"', retry.text)
    assert link and link.group(1) == "/u2/learn/jr-math-5/5"        # «Открыть теорию» — к карточке новой темы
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
    revealed = client.post(url, data=wrong)
    assert "Правильный ответ:" in revealed.text and f"<b>{task['accept'][0]}</b>" in revealed.text
    assert task["explain"] in revealed.text and "Почти" not in revealed.text
    assert "Две ошибки подряд" in revealed.text                     # предложили вернуться к теории
    assert theory.offer(connect(), junior5, "jr-math-5", 5)
    assert f'class="u2-btn" href="/u2/learn/jr-math-5/5">Разобраться</a>' in revealed.text


def test_grade5_entry_check_on_new_topic(client, junior5):  # noqa: F811
    """Входная проверка новой темы собирается из её заданий: пять-семь штук, без чужих тем."""
    for n, _prefix, topic in MATH5_TOPICS:
        assert learn_aid.entry_ready(junior, 5, "math", topic)
        assert f'aria-label="Входная проверка: {topic}"' in client.get("/u2/p/math").text
        items = learn_aid.pick_entry_tasks(junior, 5, "math", topic, rng=learn_aid.entry_rng(junior5, "jr-math-5", topic, 0))
        assert 5 <= len(items) <= 7 and {t["topic"] for t in items} == {topic}
        page = client.get("/u2/entry/math/%d" % n)
        assert page.status_code == 200 and "Входная проверка: %s" % topic in page.text
        shown = page.context["items"]
        assert 5 <= len(shown) <= 7 and {t["topic"] for t in shown} == {topic}
    assert client.get("/u2/entry/math/9").status_code == 404


def test_grade5_day_plan_unchanged_for_fresh_student(junior5):
    """План дня нового ученика начинается по-прежнему с теории к первой теме и jm5-01; «Дальше» идёт по банку."""
    with connect() as conn:
        plan = junior.today_plan(conn, junior5, 5)
    math = [it for it in plan["items"] if it["subject"] == "math"]
    assert [it["kind"] for it in math] == ["theory", "task"] and math[1]["id"] == "jm5-01"
    assert math[0]["href"] == "/u2/learn/jr-math-5/1" and math[0]["key"] == 1 and math[0]["topic"] == OLD_TOPICS[1]
    assert plan["used"]["math"] <= junior.SUBJECT_DAY_MINUTES
    assert junior.next_open(5, "math", "jm5-24", set())["id"] == "jm5dv-01"
    assert junior.next_open(5, "math", "jm5dv-16", set())["id"] == "jm5fr-01"
    assert junior.next_open(5, "math", "jm5fr-16", set())["id"] == "jm5dc-01"
    assert junior.next_open(5, "math", "jm5dc-16", set())["id"] == "jm5tx-01"
    assert junior.next_open(5, "math", "jm5tx-16", set()) is None


def test_grade5_gap_on_new_topic_goes_to_plan(client, junior5):  # noqa: F811
    """Пробел по новой теме (входная проверка сдана плохо) ставит её задание в план дня вместе с её теорией."""
    topic = FRACTIONS
    scope = learn_aid.school_scope(5, "math", False)
    items = [t["id"] for t in junior.tasks_for(5, "math") if t["topic"] == topic][:5]
    with connect() as conn:
        result, _ = learn_aid.entry_submit(conn, junior5, scope, topic, items, [True, True, False, False, False],
                                           ["", "", "", "", ""], learn_aid.entry_count(conn, junior5, scope, topic))
        assert result and result["status"] == "gap"
        plan = junior.today_plan(conn, junior5, 5)
    math = [it for it in plan["items"] if it["subject"] == "math"]
    task = next(it for it in math if it["kind"] == "task")
    lesson = next(it for it in math if it["kind"] == "theory")
    assert (task["id"], task["topic"], task["why"]) == ("jm5fr-01", topic, "пробел")
    assert (lesson["key"], lesson["href"], lesson["prompt"]) == (6, "/u2/learn/jr-math-5/6", "Разобраться: " + topic)
    page = client.get("/u2/today")
    assert "Разобраться: " + topic in page.text and 'href="/u2/p/math/jm5fr-01"' in page.text
