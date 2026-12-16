"""Русский язык 7 класса. Банк, карточки теории и путь семиклассника."""
import re

import pytest

from app import junior, theory
from app.db import connect
from test_app import client  # noqa: F401
from test_junior_math6 import _csrf, _shown_hints
from test_junior_math7 import junior7  # noqa: F401

OLD_TOPICS = (
    "Причастные и деепричастные обороты",
    "Не с глаголами и прилагательными",
    "Наречия",
    "Запятая в сложном предложении",
)
NEW_TOPICS = [
    (5, "jru7pr", "Причастие: суффиксы и Н/НН"),
    (6, "jru7dp", "Деепричастие: образование, вид и НЕ с деепричастиями"),
    (7, "jru7ni", "НЕ и НИ в разных частях речи"),
    (8, "jru7ps", "Предлоги, союзы и частицы: слитно и раздельно"),
]
EXAM = "jr-rus-7"


def test_grade7_topic_order_and_old_tasks():
    tasks = junior.tasks_for(7, "russian")
    assert len(tasks) == 88
    assert [t["id"] for t in tasks[:24]] == [f"jru7-{n:02d}" for n in range(1, 25)]
    for i, task in enumerate(tasks[:24]):
        assert task["topic"] == OLD_TOPICS[i // 6], task["id"]
        assert junior.theory_key_of(task) == i // 6 + 1, task["id"]
    expected = [(topic, key) for key, topic in enumerate(OLD_TOPICS, 1)]
    expected.extend((topic, key) for key, _, topic in NEW_TOPICS)
    assert list(junior.topic_keys(7, "russian").items()) == expected


@pytest.mark.parametrize("key,prefix,topic", NEW_TOPICS)
def test_grade7_russian_block(key, prefix, topic):
    start = 24 + (key - 5) * 16
    block = junior.tasks_for(7, "russian")[start:start + 16]
    assert [t["id"] for t in block] == [f"{prefix}-{n:02d}" for n in range(1, 17)]
    assert sum(not t["choices"] for t in block) >= 5
    positions = set()
    for task in block:
        tid = task["id"]
        assert (task["topic"], junior.theory_key_of(task)) == (topic, key), tid
        assert " / " not in task["prompt"] and task["prompt"].strip(), tid
        answer = task["accept"][0]
        assert len(answer.strip()) > 1 and answer in task["explain"], tid
        hint = task["hint"]
        assert hint.strip() and junior.hint_for(task) == hint, tid
        assert not any(w in hint.casefold() for w in ("числа", "число")), tid
        for variant in task["accept"]:
            assert junior.check(task, variant), (tid, variant)
            assert variant.casefold() not in hint.casefold(), (tid, variant)
            assert variant.replace("ё", "е").replace("Ё", "Е") in task["accept"], tid
        assert not junior.check(task, "") and not junior.check(task, "___нет___"), tid
        choices = task["choices"]
        if choices:
            assert 3 <= len(choices) <= 4 and len(set(choices)) == len(choices), tid
            assert [v for v in choices if junior.check(task, v)] == [answer], tid
            positions.add(choices.index(answer))
    assert len(positions) >= 3, prefix


@pytest.mark.parametrize("field", ["prompt", "hint"])
def test_grade7_unique_texts(field):
    tasks = junior.tasks_for(7, "russian")
    texts = [t[field].strip().casefold() for t in tasks[24:]]
    assert len(set(texts)) == 64
    assert set(texts).isdisjoint(t.get(field, "").strip().casefold() for t in tasks[:24])


@pytest.mark.parametrize("tid", ["jru7ni-13", "jru7ps-16"])
def test_grade7_comma_choices(tid):
    task = junior.get_task(tid)
    assert len({junior.norm(v) for v in task["choices"]}) == 1
    assert len({junior.norm(v, keep_punct=True) for v in task["choices"]}) == len(task["choices"])
    assert junior.needs_punct(task)
    assert not junior.check(task, task["accept"][0].replace(",", ""))


@pytest.mark.parametrize("tid,right,wrong", [
    ("jru7pr-12", "освещённая", "освещёная"),
    ("jru7dp-16", "не проверив", "непроверив"),
    ("jru7ni-08", "ни у кого", "ниукого"),
    ("jru7ni-09", "не с кем", "ни с кем"),
    ("jru7ni-15", "не кто иной", "никто иной"),
    ("jru7ps-11", "что бы", "чтобы"),
    ("jru7ps-13", "причём", "при чём"),
])
def test_grade7_spelling_in_context(tid, right, wrong):
    task = junior.get_task(tid)
    assert right in task["accept"] and junior.check(task, right)
    assert not junior.check(task, wrong)


EXAMPLE_ANSWERS = {
    5: "Ответ: высушенные, высушены",
    6: "Ответ: Так и не сверив цитату с оригиналом",
    7: "Ни у кого из нас не оказалось ни карты, ни компаса",
    8: "Что бы ещё спросить у рассказчицы?",
}


@pytest.mark.parametrize("key,prefix,topic", NEW_TOPICS)
def test_grade7_russian_theory_card(key, prefix, topic):
    slug = f"jr-rus7-{key:02d}"
    path = theory.ROOT / f"{slug}.md"
    card = theory.parse(path)
    assert theory.get(EXAM, key) == card
    assert (card["slug"], card["exam_id"], card["key"], card["topic"]) == (slug, EXAM, key, topic)
    assert (card["status"], card["checked"], card["source"]) == ("verified", "2026-12-15", "ФГОС ООО / ФОП ООО")
    assert theory.valid_for_exam(card)
    header = path.read_text(encoding="utf-8").split("---", 2)[1].splitlines()
    assert "exam: младший путь" in header and "subject: русский язык, 7 класс" in header
    assert 2 <= card["minutes"] <= 6 and card["deep"]
    for part in ("rule", "example", "mistakes"):
        assert len(card[part]) > 200, (slug, part)
    steps = re.findall(r'aria-label="Шаг (\d+)"', card["example"])
    assert len(steps) >= 2 and list(map(int, steps)) == list(range(1, len(steps) + 1))
    answers = re.findall(r'<p class="th-answer">(Ответ: .+?)</p>', card["example"])
    assert len(answers) == 1 and EXAMPLE_ANSWERS[key] in answers[0]


def test_grade7_russian_subject_page(client, junior7):  # noqa: F811
    page = client.get("/u2/p/russian")
    assert page.status_code == 200 and "Верно 0 из 88" in page.text
    view = page.context["view"]
    assert view["resume"]["href"] == "/u2/p/russian/jru7-01"
    groups = view["groups"]
    assert [g["topic"] for g in groups] == list(OLD_TOPICS) + [topic for _, _, topic in NEW_TOPICS]
    assert [g["total"] for g in groups] == [6] * 4 + [16] * 4
    for key, group in enumerate(groups, 1):
        assert group["theory_key"] == key and group["state"] == "new"
        assert group["theory"]["href"] == f"/u2/learn/{EXAM}/{key}"
        assert f'href="{group["theory"]["href"]}"' in page.text
        assert f'href="/u2/entry/russian/{key}"' in page.text
    assert client.get(f"/u2/learn/{EXAM}/9").status_code == 404
    assert client.get("/u2/entry/russian/9").status_code == 404
    assert client.get("/u2/learn/jr-rus-8/5").status_code == 404


@pytest.mark.parametrize("key,prefix,topic", NEW_TOPICS)
def test_grade7_theory_page_and_first_task(client, junior7, key, prefix, topic):  # noqa: F811
    page = client.get(f"/u2/learn/{EXAM}/{key}")
    assert page.status_code == 200 and f'<h1 class="th-title">{topic}</h1>' in page.text
    for section in ("Правило", "Разобранный пример", "Типичные ошибки", "Углубиться"):
        assert section in page.text
    first = f"/u2/p/russian/{prefix}-01"
    assert f'class="u2-btn th-go" href="{first}"' in page.text
    task_page = client.get(first)
    assert task_page.status_code == 200 and junior.get_task(prefix + "-01")["prompt"] in task_page.text
    with connect() as conn:
        assert theory.seen_keys(conn, junior7, EXAM) == {str(key)}


@pytest.mark.parametrize("tid,next_id", [
    ("jru7pr-12", "jru7pr-13"),  # ввод с ё и е
    ("jru7dp-16", "jru7ni-01"),  # ввод словосочетания, переход к следующей теме
    ("jru7ni-13", "jru7ni-14"),  # кнопки с разной расстановкой запятых
    ("jru7ps-13", "jru7ps-14"),
    ("jru7ps-16", None),         # последнее задание курса
])
def test_grade7_task_form_and_answers(client, junior7, tid, next_id):  # noqa: F811
    task = junior.get_task(tid)
    url = f"/u2/p/russian/{tid}"
    page = client.get(url)
    assert page.status_code == 200 and task["prompt"] in page.text
    assert _shown_hints(page) == [] and task["explain"] not in page.text and task["hint"] not in page.text
    if task["choices"]:
        buttons = re.findall(r'<button [^>]*name="answer" value="([^"]+)"', page.text)
        assert buttons == list(task["choices"])
    else:
        assert 'name="answer"' in page.text and ">Проверить</button>" in page.text
    for given in task["accept"]:
        result = client.post(url, data={"csrf": _csrf(page), "answer": given})
        assert result.status_code == 200 and "Верно!" in result.text and task["explain"] in result.text
        links = re.findall(r'<a class="u2-btn" href="([^"]+)">Дальше</a>', result.text)
        assert links == ([f"/u2/p/russian/{next_id}"] if next_id else [])


@pytest.mark.parametrize("key,tid,wrong", [
    (5, "jru7pr-12", "освещёная"),
    (6, "jru7dp-16", "непроверив"),
    (7, "jru7ni-13", "К вечеру не было ни дождя ни ветра."),
    (8, "jru7ps-11", "чтобы"),
])
def test_grade7_mistakes_hints_and_theory(client, junior7, key, tid, wrong):  # noqa: F811
    task = junior.get_task(tid)
    url = f"/u2/p/russian/{tid}"
    token = _csrf(client.get(url))
    retry = client.post(url, data={"csrf": token, "answer": wrong})
    assert retry.status_code == 200 and "Почти!" in retry.text and "Правильный ответ:" not in retry.text
    assert f'href="/u2/learn/{EXAM}/{key}">Открыть теорию</a>' in retry.text
    for level in (1, 2):
        page = client.post(url + "/hint", data={"csrf": token})
        hints = _shown_hints(page)
        assert page.status_code == 200 and len(hints) == level
        assert all(a.casefold() not in h.casefold() for a in task["accept"] for h in hints)
        assert (task["hint"] in hints) == (level == 2)
    reveal = client.post(url, data={"csrf": token, "answer": wrong})
    assert reveal.status_code == 200 and f'Правильный ответ: <b>{task["accept"][0]}</b>' in reveal.text
    assert task["explain"] in reveal.text and f'href="/u2/learn/{EXAM}/{key}">Разобраться</a>' in reveal.text


def test_grade7_initial_day_plan_and_task_order(junior7):
    with connect() as conn:
        plan = junior.today_plan(conn, junior7, 7)
    lesson, task = [item for item in plan["items"] if item["subject"] == "russian"]
    assert (lesson["kind"], lesson["topic"], lesson["href"]) == ("theory", OLD_TOPICS[0], f"/u2/learn/{EXAM}/1")
    assert (task["kind"], task["id"]) == ("task", "jru7-01")
    order = [t["id"] for t in junior.tasks_for(7, "russian")]
    for current, following in zip(order, order[1:]):
        assert junior.next_open(7, "russian", current, set())["id"] == following, current
    assert junior.next_open(7, "russian", "jru7-24", set(order[24:40]))["id"] == "jru7dp-01"
    assert junior.next_open(7, "russian", order[-1], set()) is None


@pytest.mark.parametrize("key,prefix,topic", NEW_TOPICS)
def test_grade7_entry_check_updates_day_plan(client, junior7, key, prefix, topic):  # noqa: F811
    url = f"/u2/entry/russian/{key}"
    page = client.get(url)
    assert page.status_code == 200 and f"Входная проверка: {topic}" in page.text
    questions = page.context["items"]
    assert 5 <= len(questions) <= 7
    assert len({q["id"] for q in questions}) == len(questions)
    form = {"csrf": _csrf(page), "items": page.context["entry_items"], "attempt": page.context["attempt"]}
    for i, question in enumerate(questions):
        assert question["topic"] == topic and question["id"].startswith(prefix + "-")
        assert question["prompt"] in page.text
        task = junior.get_task(question["id"])
        if i < 2:
            form[f"a{i}"] = task["accept"][0]
        else:
            form[f"a{i}"] = next((v for v in task["choices"] if v not in task["accept"]), "не знаю")
    result = client.post(url, data=form)
    assert result.status_code == 200 and f"Верно 2 из {len(questions)}" in result.text
    assert result.context["res"]["status"] == "gap"
    assert f'href="/u2/learn/{EXAM}/{key}">Разобраться</a>' in result.text
    today = client.get("/u2/today")
    assert today.status_code == 200 and f"Разобраться: {topic}" in today.text
    assert f'href="/u2/p/russian/{prefix}-01"' in today.text
