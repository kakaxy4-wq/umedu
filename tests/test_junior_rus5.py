"""Русский язык 5 класса. Состав банка, карточки теории и путь пятиклассника."""
import re

import pytest

from app import junior, theory
from app.db import connect
from test_app import client  # noqa: F401
from test_junior_math5 import _csrf, _shown_hints, junior5  # noqa: F401

EXAM = "jr-rus-5"
TOPICS = (
    "Разделительные Ъ и Ь и мягкий знак после шипящих",
    "Части речи",
    "Запятая при однородных членах",
    "Обращение",
    "Безударные гласные и парные согласные в корне",
    "Состав слова и словообразование",
    "Склонение существительных и падежные окончания",
    "Глагол: -тся и -ться, Ь в глаголах, время",
)
NEW_PREFIXES = ("jru5vk", "jru5sc", "jru5sk", "jru5gl")
NEW_BLOCKS = tuple(enumerate(NEW_PREFIXES, start=5))
EXPANDED_KEYS = (1, 5, 6, 7, 8)


def test_grade5_russian_bank_order():
    tasks = junior.tasks_for(5, "russian")
    expected = [f"jru5-{i:02}" for i in range(1, 25)]
    expected += [f"jru5rz-{i:02}" for i in range(1, 11)]
    expected += [f"{prefix}-{i:02}" for prefix in NEW_PREFIXES for i in range(1, 17)]
    assert [t["id"] for t in tasks] == expected
    assert list(junior.topic_keys(5, "russian").items()) == [
        (topic, key) for key, topic in enumerate(TOPICS, 1)
    ]
    assert theory.keys_for(EXAM) == set(range(1, 9))
    keys = [key for key in range(1, 5) for _ in range(6)] + [1] * 10
    keys += [key for key in range(5, 9) for _ in range(16)]
    for task, key in zip(tasks, keys, strict=True):
        assert (task["topic"], junior.theory_key_of(task)) == (TOPICS[key - 1], key), task["id"]
    assert [t["accept"][0] for t in tasks[:6]] == [
        "подъезд", "съёмка", "ручьи", "пьеса", "предъявить", "объём, перья, объявление",
    ]


def test_grade5_check_answers_and_choices():
    for task in junior.tasks_for(5, "russian"):
        tid = task["id"]
        for answer in task["accept"]:
            assert junior.check(task, answer), (tid, answer)
        assert not junior.check(task, "") and not junior.check(task, "___нет___"), tid
        if task["choices"]:
            correct = [choice for choice in task["choices"] if junior.check(task, choice)]
            assert correct == [task["accept"][0]], tid
        if task.get("hint"):
            shown = junior.hint_for(task)
            assert shown == task["hint"] and not shown.startswith("Найди правило"), tid
            assert task["accept"][0].casefold() not in shown.casefold(), tid


@pytest.mark.parametrize("key", EXPANDED_KEYS)
def test_grade5_expanded_topic(key):
    block = [t for t in junior.tasks_for(5, "russian") if t["topic"] == TOPICS[key - 1]]
    assert len(block) == 16
    assert sum(not t["choices"] for t in block) >= 5
    positions = set()
    for task in block:
        tid = task["id"]
        answer = task["accept"][0]
        assert answer in task["explain"], tid
        assert answer.replace("ё", "е") in task["accept"], tid
        hint = task["hint"].casefold()
        assert hint and answer.casefold() not in hint, tid
        assert "числа" not in hint and "число" not in hint, tid
        assert task["prompt"].strip() and " / " not in task["prompt"], tid
        choices = task["choices"]
        if choices:
            assert 3 <= len(choices) <= 4 and len(set(choices)) == len(choices), tid
            positions.add(choices.index(answer))
        else:
            assert len(answer) > 1 and re.search(r"[а-яё]", answer, re.I), tid
    assert len(positions) > 1


@pytest.mark.parametrize("field", ["prompt", "hint"])
def test_grade5_unique_texts(field):
    seen = {}
    for task in junior.tasks_for(5, "russian"):
        if field == "prompt" and task["topic"] in TOPICS[1:4]:
            continue  # Старые темы 2–4 содержат короткие повторяющиеся условия.
        value = task[field].strip().casefold()
        assert value not in seen, (task["id"], seen.get(value))
        seen[value] = task["id"]


@pytest.mark.parametrize("number", [13, 15, 17, 19, 20, 21, 23])
def test_grade5_comma_choices(number):
    task = junior.BY_ID[f"jru5-{number:02}"]
    sentence = task["accept"][0]
    assert "," in sentence and junior.needs_punct(task)
    for choice in task["choices"]:
        assert choice.replace(",", "") == sentence.replace(",", "")
    assert not junior.check(task, sentence.replace(",", ""))


@pytest.mark.parametrize("key", EXPANDED_KEYS)
def test_grade5_russian_theory_card(key):
    slug = f"jr-rus5-{key:02}"
    path = theory.ROOT / f"{slug}.md"
    card = theory.parse(path)
    assert card == theory.get(EXAM, key)
    assert (card["slug"], card["exam_id"], card["key"], card["topic"]) == (slug, EXAM, key, TOPICS[key - 1])
    assert (card["status"], card["checked"], card["source"]) == ("verified", "2026-12-15", "ФГОС ООО / ФОП ООО")
    lines = path.read_text(encoding="utf-8").splitlines()
    assert "exam: младший путь" in lines and "subject: русский язык, 5 класс" in lines
    assert theory.valid_for_exam(card) and 2 <= card["minutes"] <= 6
    for part in ("rule", "example", "mistakes"):
        assert len(str(card[part])) > 200, (slug, part)
    assert card["deep"]
    steps = re.findall(r'aria-label="Шаг (\d+)"', card["example"])
    assert len(steps) >= 2 and list(map(int, steps)) == list(range(1, len(steps) + 1))
    assert re.search(r'<p class="th-answer">Ответ: .+?</p>', card["example"])


def test_grade5_russian_subject_page(client, junior5):
    page = client.get("/u2/p/russian")
    assert page.status_code == 200 and "Верно 0 из 98" in page.text
    view = page.context["view"]
    assert view["resume"]["href"] == "/u2/p/russian/jru5-01"
    groups = view["groups"]
    assert [g["topic"] for g in groups] == list(TOPICS)
    assert [g["total"] for g in groups] == [16, 6, 6, 6, 16, 16, 16, 16]
    for key, group in enumerate(groups, 1):
        assert group["theory_key"] == key and group["state"] == "new"
        assert group["theory"]["href"] == f"/u2/learn/{EXAM}/{key}"
        assert f'href="{group["theory"]["href"]}"' in page.text
        if key in EXPANDED_KEYS:
            assert f'href="/u2/entry/russian/{key}"' in page.text


def test_grade5_russian_day_plan_and_profile(client, junior5):
    today = client.get("/u2/today")
    assert today.status_code == 200
    with connect() as conn:
        plan = junior.today_plan(conn, junior5, 5)
    items = [item for item in plan["items"] if item["subject"] == "russian"]
    lesson, task = items
    assert (lesson["kind"], lesson["topic"], lesson["href"]) == ("theory", TOPICS[0], f"/u2/learn/{EXAM}/1")
    assert (task["kind"], task["id"]) == ("task", "jru5-01")
    assert f'href="{lesson["href"]}"' in today.text and 'href="/u2/p/russian/jru5-01"' in today.text
    assert plan["used"]["russian"] <= junior.SUBJECT_DAY_MINUTES
    profile = client.get("/u2/me")
    assert profile.status_code == 200 and profile.context["grade"] == 5
    assert 'name="grade" value="5" aria-pressed="true"' in profile.text


def test_grade5_russian_next_task():
    ids = [t["id"] for t in junior.tasks_for(5, "russian")]
    for current, following in zip(ids, ids[1:]):
        assert junior.next_open(5, "russian", current, set())["id"] == following, current
    assert junior.next_open(5, "russian", ids[-1], set()) is None
    assert junior.next_open(5, "russian", "jru5-24", set(ids[24:34]))["id"] == "jru5vk-01"


@pytest.mark.parametrize("key,prefix", [(1, "jru5"), *NEW_BLOCKS])
def test_grade5_russian_theory_to_task(client, junior5, key, prefix):
    first_id = f"{prefix}-01"
    page = client.get(f"/u2/learn/{EXAM}/{key}")
    assert page.status_code == 200 and page.context["th"]["topic"] == TOPICS[key - 1]
    for heading in ("Правило", "Разобранный пример", "Типичные ошибки", "Углубиться"):
        assert heading in page.text
    url = f"/u2/p/russian/{first_id}"
    assert f'class="u2-btn th-go" href="{url}"' in page.text
    with connect() as conn:
        assert theory.seen_keys(conn, junior5, EXAM) == {str(key)}
    task = junior.BY_ID[first_id]
    form = client.get(url)
    assert form.status_code == 200 and form.context["task"]["id"] == first_id
    assert task["explain"] not in form.text and not _shown_hints(form)
    if task["choices"]:
        for choice in task["choices"]:
            assert f'name="answer" value="{choice}"' in form.text
    else:
        assert 'name="answer"' in form.text and ">Проверить</button>" in form.text
    result = client.post(url, data={"csrf": _csrf(form), "answer": task["accept"][0]})
    assert result.status_code == 200 and "Верно!" in result.text and task["explain"] in result.text
    assert "Верно 1 из 98" in client.get("/u2/p/russian").text


def test_grade5_russian_hint_and_answer_forms(client, junior5):
    task = junior.BY_ID["jru5gl-14"]
    url = "/u2/p/russian/jru5gl-14"
    csrf = _csrf(client.get(url))
    wrong = {"csrf": csrf, "answer": "разольёться"}
    retry = client.post(url, data=wrong)
    assert "Почти" in retry.text and f'href="/u2/learn/{EXAM}/8"' in retry.text
    assert task["explain"] not in retry.text
    first = client.post(url + "/hint", data={"csrf": csrf})
    second = client.post(url + "/hint", data={"csrf": csrf})
    first_hints = _shown_hints(first)
    assert len(first_hints) == 1 and first_hints != [task["hint"]]
    assert _shown_hints(second) == [*first_hints, task["hint"]]
    for hint in _shown_hints(second):
        assert all(answer.casefold() not in hint.casefold() for answer in task["accept"])
    reveal = client.post(url, data=wrong)
    assert f'Правильный ответ: <b>{task["accept"][0]}</b>' in reveal.text and task["explain"] in reveal.text
    for answer in ("разольётся", "разольется"):
        result = client.post(url, data={"csrf": csrf, "answer": answer})
        assert result.status_code == 200 and "Верно!" in result.text, answer


@pytest.mark.parametrize("key,prefix", NEW_BLOCKS)
def test_grade5_russian_entry_gap_in_day_plan(client, junior5, key, prefix):
    url = f"/u2/entry/russian/{key}"
    page = client.get(url)
    topic = TOPICS[key - 1]
    assert page.status_code == 200 and f"Входная проверка: {topic}" in page.text
    items = page.context["items"]
    assert 5 <= len(items) <= 7 and len({t["id"] for t in items}) == len(items)
    assert all(t["topic"] == topic and t["id"].startswith(prefix + "-") for t in items)
    data = {"csrf": _csrf(page), "check": page.context["check_id"],
            "items": page.context["entry_items"], "attempt": page.context["attempt"]}
    for i, task in enumerate(items):
        data[f"a{i}"] = junior.BY_ID[task["id"]]["accept"][0] if i < 2 else "не знаю"
    result = client.post(url, data=data)
    assert result.status_code == 200 and result.context["res"]["status"] == "gap"
    today = client.get("/u2/today")
    assert today.status_code == 200 and f"Разобраться: {topic}" in today.text
    assert f'href="/u2/learn/{EXAM}/{key}"' in today.text and f'href="/u2/p/russian/{prefix}-01"' in today.text
