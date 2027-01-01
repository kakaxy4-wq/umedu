"""Математика 7 класса, темы 5–8. Банк, карточки теории и путь семиклассника."""
import re
from fractions import Fraction

import pytest

from app import junior, learn_aid, theory
from app.db import connect
from test_app import client  # noqa: F401
from test_junior import _join, _umedu
from test_junior_math6 import STUBS, _answer, _csrf, _exact, _shown_hints

OLD_TOPICS = {
    1: "Алгебраические выражения",
    2: "Линейные уравнения",
    3: "Сумма углов треугольника",
    4: "Текстовые задачи на уравнения",
}
MATH7_TOPICS = [
    (5, "jm7st", "Степень и одночлены"),
    (6, "jm7mn", "Многочлены и разложение на множители"),
    (7, "jm7fs", "Формулы сокращённого умножения"),
    (8, "jm7lf", "Линейная функция и системы уравнений"),
]
# Ответы по условиям в порядке заданий каждой темы, независимо от expr и accept.
ANSWERS = {
    "jm7st": "625 10 4 15 1000 36 -32 1 3 64 6 8 -10 -8 0.25 18",
    "jm7mn": "6 -7 21 7 -3 15 10 11 2350 8.1 28 68 12 -5 24 64",
    "jm7fs": "10 49 29 9801 10201 2499 9996 -24 20 0.25 4600 109 -36 -2.5 41 120",
    "jm7lf": "-7 -4 -3 -2.5 6 2 -1.5 7 4.5 11 3 5 -12 9 27 47",
}


@pytest.fixture
def junior7(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _join(client, 7, "tima7", "Тима")
    with connect() as conn:
        row = conn.execute("SELECT id, grade, subjects FROM users WHERE username = 'tima7'").fetchone()
    assert (row["grade"], row["subjects"]) == (7, "junior")
    return row["id"]


def test_grade7_old_topics_untouched():
    tasks = junior.tasks_for(7, "math")
    assert len(tasks) == 91  # 24 базовых + 4×16 + 3 задания новых форматов
    assert [t["id"] for t in tasks[:24]] == [f"jm7-{n:02d}" for n in range(1, 25)]
    for i, t in enumerate(tasks[:24]):
        key = i // 6 + 1
        assert t["topic"] == OLD_TOPICS[key]
        assert junior.theory_key_of(t) == key
    assert list(junior.topic_keys(7, "math").items()) == [
        (topic, key) for key, topic in OLD_TOPICS.items()
    ] + [(topic, key) for key, _, topic in MATH7_TOPICS]
    assert not junior.theory_key_exists("jr-math-7", 9)


@pytest.mark.parametrize("n,prefix,topic", MATH7_TOPICS)
def test_grade7_math_block(n, prefix, topic):
    start = 24 + (n - 5) * 16
    block = junior.tasks_for(7, "math")[start:start + 16]
    assert [t["id"] for t in block] == [f"{prefix}-{k:02d}" for k in range(1, 17)]
    assert junior.theory_key_exists("jr-math-7", n)
    assert theory.get("jr-math-7", n)["topic"] == topic
    for t, answer in zip(block, ANSWERS[prefix].split(), strict=True):
        tid = t["id"]
        assert (t["grade"], t["subject"], t["topic"], junior.theory_key_of(t)) == (7, "math", topic, n)
        value = Fraction(answer)
        assert _exact(t["expr"]) == value, tid
        expected = {answer, answer.replace(".", ",")}
        if value < 0:
            expected |= {a.replace("-", "−") for a in expected}
        assert set(t["accept"]) == expected, tid
        for variant in t["accept"]:
            assert _answer(variant) == value and junior.check(t, variant), (tid, variant)
        for wrong in ("", "___нет___", str(int(value) + 1)):
            assert not junior.check(t, wrong), (tid, wrong)
        if value < 0:
            assert not junior.check(t, answer[1:]), tid
        shown = answer.replace("-", "−").replace(".", ",")
        assert re.search(r"(?<![\d−-])" + re.escape(shown) + r"(?!\d)", t["explain"]), tid
        assert len(re.findall(r"[.!?…](?=\s|$)", t["explain"])) >= 2, tid
        assert not t["choices"] and "figure" not in t, tid

        hint = t["hint"]
        assert hint and junior.hint_for(t) == hint and hint not in STUBS, tid
        nudge, full = learn_aid.school_hint_texts(junior, t)
        assert nudge != hint and full == hint, tid
        hidden = expected | {a.lstrip("-−") for a in expected}
        for text in (hint, nudge):
            assert all(a not in text for a in hidden) and not learn_aid.leaks(text, hidden), tid


@pytest.mark.parametrize("field", ["prompt", "hint", "explain"])
def test_grade7_unique_texts(field):
    tasks = junior.tasks_for(7, "math")[24:88]
    texts = {t[field] for t in tasks}
    assert len(texts) == 64
    ids = {t["id"] for t in tasks}
    assert texts.isdisjoint(t.get(field) for t in junior.TASKS if t["id"] not in ids)


@pytest.mark.parametrize("n,prefix,topic", MATH7_TOPICS)
def test_grade7_theory_card(n, prefix, topic):
    """Карточка jr-math7-0n: проверенная, по своей теме, с четырьмя шагами, ответом и разделом «Углубиться»."""
    path = theory.ROOT / ("jr-math7-%02d.md" % n)
    item = theory.parse(path)
    assert (item["slug"], item["exam_id"], item["key"], item["topic"], item["status"]) == (
        "jr-math7-%02d" % n, "jr-math-7", n, topic, "verified")
    source = path.read_text(encoding="utf-8")
    assert "subject: математика, 7 класс\n" in source and "kim_number: %d\n" % n in source   # карточка именно 7 класса
    shown = theory.get("jr-math-7", n)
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


# ------------------------------------------------------------------ семиклассник в приложении

def test_grade7_subject_page_lists_all_topics(client, junior7):  # noqa: F811
    """Страница математики: восемь тем, у каждой «Разобраться» и «Входная проверка», у новых — по 16 заданий.
    Пары, «лишнее» и картинка лежат в прежних темах и считаются вместе с ними."""
    page = client.get("/u2/p/math")
    assert page.status_code == 200 and "Верно 0 из 91" in page.text
    groups = page.context["view"]["groups"]
    assert [g["topic"] for g in groups] == [OLD_TOPICS[n] for n in (1, 2, 3, 4)] + [t for _n, _p, t in MATH7_TOPICS]
    assert [g["theory_key"] for g in groups] == list(range(1, 9))
    assert [g["total"] for g in groups] == [7, 7, 7, 6, 16, 16, 16, 16] and page.context["view"]["total"] == 91
    for g in groups[:4]:                                     # старые темы — по 6 прежних заданий, новые форматы — тем же счётом
        assert sum(1 for t in g["tasks"] if not t.get("format")) == 6 and g["state"] == "new"
        assert g["theory"]["href"] == "/u2/learn/jr-math-7/%d" % g["theory_key"]
    assert [(t["id"], g["topic"]) for g in groups[:4] for t in g["tasks"] if t.get("format")] == [
        ("odd7-01", OLD_TOPICS[1]), ("match7-01", OLD_TOPICS[2]), ("picture7-01", OLD_TOPICS[3])]
    for g in groups[4:]:
        assert g["state"] == "new" and g["next_id"] == g["tasks"][0]["id"]
        assert g["theory"]["href"] == "/u2/learn/jr-math-7/%d" % g["theory_key"] and not g["theory"]["seen"]
        assert f'href="{g["theory"]["href"]}"' in page.text and f'href="/u2/entry/math/{g["theory_key"]}"' in page.text
    assert page.text.count("<summary>Все задания (16)</summary>") == 4
    assert page.text.count("<summary>Все задания (7)</summary>") == 3
    assert page.context["view"]["resume"]["href"] == "/u2/p/math/jm7-01"   # начало курса не сдвинулось


@pytest.mark.parametrize("n,prefix,topic", MATH7_TOPICS)
def test_grade7_theory_page_and_first_task(client, junior7, n, prefix, topic):  # noqa: F811
    """«Разобраться» новой темы открывается, помечается прочитанным и ведёт к первому заданию темы."""
    page = client.get("/u2/learn/jr-math-7/%d" % n)
    assert page.status_code == 200
    assert page.context["th"]["topic"] == topic and page.context["th"]["minutes"] == theory.get("jr-math-7", n)["minutes"]
    assert f'<h1 class="th-title">{topic}</h1>' in page.text
    for part in ("Правило", "Разобранный пример", "Типичные ошибки", "Углубиться", "Понятно — к заданию"):
        assert part in page.text, part
    assert f'class="u2-btn th-go" href="/u2/p/math/{prefix}-01"' in page.text
    assert client.get("/u2/learn/jr-math-7/9").status_code == 404          # девятой темы нет
    assert client.get("/u2/learn/jr-math-6/%d" % n).status_code == 404     # карточка другого класса недоступна
    assert client.get("/u2/learn/jr-math-5/%d" % n).status_code == 404     # карточка 5 класса с тем же номером — чужая
    assert theory.seen_keys(connect(), junior7, "jr-math-7") == {str(n)}    # прочитанной считается только своя


@pytest.mark.parametrize("tid", ["jm7st-07", "jm7mn-10", "jm7fs-14", "jm7lf-04", "jm7lf-16"])
def test_grade7_task_page_accepts_every_answer_form(client, junior7, tid):  # noqa: F811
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
    nxt = junior.next_open(7, "math", tid, {tid})
    for given in task["accept"]:
        r = client.post(url, data={"csrf": token, "answer": given})
        assert r.status_code == 200 and "Верно!" in r.text and task["explain"] in r.text, (tid, given)
        assert "Почти" not in r.text
        links = re.findall(r'<a class="u2-btn" href="([^"]+)">Дальше</a>', r.text)
        assert links == (["/u2/p/math/" + nxt["id"]] if nxt else [])


@pytest.mark.parametrize("tid,wrong,n", [("jm7st-07", "32", 5), ("jm7mn-14", "4", 6), ("jm7fs-08", "24", 7),
                                         ("jm7lf-04", "2,5", 8)])
def test_grade7_hint_levels_and_reveal(client, junior7, tid, wrong, n):  # noqa: F811
    """После ошибки — «Почти» и ссылка на новую теорию своей темы; намёк без ответа, полная подсказка — метод
    из банка; после второй ошибки показываются ответ и разбор. Ошибочный ответ правдоподобный: потерян минус
    или взят промежуточный результат."""
    task = junior.BY_ID[tid]
    assert task["topic"] == MATH7_TOPICS[n - 5][2] and not junior.check(task, wrong), (tid, wrong)
    url = "/u2/p/math/" + tid
    token = _csrf(client.get(url))
    retry = client.post(url, data={"csrf": token, "answer": wrong})
    assert retry.status_code == 200 and "Почти" in retry.text and "Правильный ответ:" not in retry.text
    link = re.search(r'class="u2-btn ghost jr-try-theory" href="([^"]+)"', retry.text)
    assert link and link.group(1) == "/u2/learn/jr-math-7/%d" % n     # «Открыть теорию» — к карточке своей темы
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
    assert theory.offer(connect(), junior7, "jr-math-7", n)
    assert f'class="u2-btn" href="/u2/learn/jr-math-7/{n}">Разобраться</a>' in revealed.text


def test_grade7_entry_check_on_new_topic(client, junior7):  # noqa: F811
    """Входная проверка новой темы собирается из её заданий: пять-семь штук, без чужих тем."""
    for n, _prefix, topic in MATH7_TOPICS:
        assert learn_aid.entry_ready(junior, 7, "math", topic)
        assert f'aria-label="Входная проверка: {topic}"' in client.get("/u2/p/math").text
        items = learn_aid.pick_entry_tasks(junior, 7, "math", topic, rng=learn_aid.entry_rng(junior7, "jr-math-7", topic, 0))
        assert 5 <= len(items) <= 7 and {t["topic"] for t in items} == {topic}
        page = client.get("/u2/entry/math/%d" % n)
        assert page.status_code == 200 and "Входная проверка: %s" % topic in page.text
        shown = page.context["items"]
        assert 5 <= len(shown) <= 7 and {t["topic"] for t in shown} == {topic}
    assert client.get("/u2/entry/math/9").status_code == 404


def test_grade7_day_plan_unchanged_for_fresh_student(junior7):
    """План дня нового ученика начинается по-прежнему с теории к первой теме и jm7-01; «Дальше» идёт по банку."""
    with connect() as conn:
        plan = junior.today_plan(conn, junior7, 7)
    math = [it for it in plan["items"] if it["subject"] == "math"]
    assert [it["kind"] for it in math] == ["theory", "task"] and math[1]["id"] == "jm7-01"
    assert math[0]["href"] == "/u2/learn/jr-math-7/1" and math[0]["key"] == 1 and math[0]["topic"] == OLD_TOPICS[1]
    assert plan["used"]["math"] <= junior.SUBJECT_DAY_MINUTES
    assert junior.next_open(7, "math", "jm7-24", set())["id"] == "jm7st-01"
    assert junior.next_open(7, "math", "jm7st-16", set())["id"] == "jm7mn-01"
    assert junior.next_open(7, "math", "jm7mn-16", set())["id"] == "jm7fs-01"
    assert junior.next_open(7, "math", "jm7fs-16", set())["id"] == "jm7lf-01"
    assert junior.next_open(7, "math", "jm7lf-16", set()) is None
    order = [t["id"] for t in junior.tasks_for(7, "math")]               # «Дальше» всегда следующее задание банка …
    course = [t["id"] for t in junior.tasks_for(7, "math") if not t.get("format")]
    for current, following in zip(course, course[1:]):
        assert junior.next_open(7, "math", current, set())["id"] == following, current
    assert junior.next_open(7, "math", "jm7st-01", set(course[:40]))["id"] == "jm7mn-01"   # … решённые перескакиваются


@pytest.mark.parametrize("n,prefix,topic", MATH7_TOPICS)
def test_grade7_gap_on_new_topic_goes_to_plan(client, junior7, n, prefix, topic):  # noqa: F811
    """Пробел по новой теме (входная проверка сдана плохо) ставит её задание в план дня вместе с её теорией."""
    scope = learn_aid.school_scope(7, "math", False)
    items = [t["id"] for t in junior.tasks_for(7, "math") if t["topic"] == topic][:5]
    with connect() as conn:
        result, _ = learn_aid.entry_submit(conn, junior7, scope, topic, items, [True, True, False, False, False],
                                           ["", "", "", "", ""], learn_aid.entry_count(conn, junior7, scope, topic))
        assert result and result["status"] == "gap"
        plan = junior.today_plan(conn, junior7, 7)
    math = [it for it in plan["items"] if it["subject"] == "math"]
    task = next(it for it in math if it["kind"] == "task")
    lesson = next(it for it in math if it["kind"] == "theory")
    assert (task["id"], task["topic"], task["why"]) == (prefix + "-01", topic, "пробел")
    assert (lesson["key"], lesson["href"], lesson["prompt"]) == (n, "/u2/learn/jr-math-7/%d" % n, "Разобраться: " + topic)
    page = client.get("/u2/today")
    assert "Разобраться: " + topic in page.text and 'href="/u2/p/math/%s-01"' % prefix in page.text
