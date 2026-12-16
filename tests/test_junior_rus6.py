"""Русский язык 6 класса. Банк, карточки теории и путь ученика по новым темам."""

import re

import pytest

from app import junior, theory
from app.db import connect
from test_app import client  # noqa: F401
from test_junior_math6 import STUBS, _csrf, _shown_hints, junior6  # noqa: F401

OLD_TOPICS = ["Приставки", "Падежи по вопросу", "Запятая в ССП", "Приставки пре- и при-"]
NEW_TOPICS = [
    (5, "jru6ch", "Чередующиеся гласные в корне"),
    (6, "jru6nn", "Н и НН в прилагательных"),
    (7, "jru6cm", "Числительные и местоимения"),
    (8, "jru6sl", "Сложные слова"),
]
CARD_ANSWERS = {
    5: "выросли, касаются",
    6: "гусиный пух, старинный узор",
    7: "пятистах, кое с кем",
    8: "железнодорожный мост, северо-восточный ветер",
}


def test_grade6_bank_order_and_keys():
    tasks = junior.tasks_for(6, "russian")
    topics = OLD_TOPICS + [topic for _, _, topic in NEW_TOPICS]
    assert len(tasks) == 88
    assert list(junior.topic_keys(6, "russian").items()) == list(zip(topics, range(1, 9), strict=True))
    for number, task in enumerate(tasks[:24], start=1):
        key = (number - 1) // 6 + 1
        assert (task["id"], task["topic"], junior.theory_key_of(task)) == (
            f"jru6-{number:02d}", OLD_TOPICS[key - 1], key,
        )
    for field in ("prompt", "hint"):
        values = [task[field].strip().casefold() for task in tasks[24:]]
        assert len(set(values)) == 64, field
        assert set(values).isdisjoint(t.get(field, "").strip().casefold() for t in tasks[:24]), field


@pytest.mark.parametrize("key,prefix,topic", NEW_TOPICS)
def test_grade6_task_block(key, prefix, topic):
    tasks = junior.tasks_for(6, "russian")
    start = 24 + (key - 5) * 16
    block = tasks[start:start + 16]
    assert [t["id"] for t in block] == [f"{prefix}-{n:02d}" for n in range(1, 17)]
    assert sum(not t["choices"] for t in block) >= 5
    positions = set()
    for task in block:
        tid, first = task["id"], task["accept"][0]
        assert (task["topic"], junior.theory_key_of(task)) == (topic, key), tid
        assert len(first.strip()) > 1 and first in task["explain"], tid
        assert task["prompt"].strip() and " / " not in task["prompt"], tid
        hint = task["hint"]
        assert hint and hint not in STUBS and junior.hint_for(task) == hint, tid
        assert not re.search(r"\bчисл[оа]\b", hint, re.I), tid
        for answer in task["accept"]:
            assert junior.check(task, answer), (tid, answer)
            assert answer.casefold() not in hint.casefold(), (tid, answer)
            assert answer.replace("ё", "е") in task["accept"], (tid, answer)
        assert not junior.check(task, ""), tid
        choices = task["choices"]
        if choices:
            assert 3 <= len(choices) <= 4 and len(set(choices)) == len(choices), tid
            assert [c for c in choices if junior.check(task, c)] == [first], tid
            positions.add(choices.index(first))
            if len({junior.norm(c) for c in choices}) < len(choices):
                assert junior.needs_punct(task), tid
    assert len(positions) >= 2, prefix


@pytest.mark.parametrize("tid", ["jru6cm-16", "jru6sl-15"])
def test_grade6_comma_choices(tid):
    task = junior.BY_ID[tid]
    first = task["accept"][0]
    assert "," in first and junior.needs_punct(task)
    assert all(re.findall(r"\w+", c) == re.findall(r"\w+", first) for c in task["choices"])
    assert sum(junior.norm(c) == junior.norm(first) for c in task["choices"]) >= 2
    assert not junior.check(task, first.replace(",", ""))


@pytest.mark.parametrize("key,prefix,topic", NEW_TOPICS)
def test_grade6_theory_card(key, prefix, topic):
    slug = f"jr-rus6-{key:02d}"
    path = theory.ROOT / f"{slug}.md"
    card = theory.parse(path)
    assert card == theory.get("jr-rus-6", key) and theory.valid_for_exam(card)
    assert (card["slug"], card["exam_id"], card["key"], card["topic"]) == (slug, "jr-rus-6", key, topic)
    assert card["topic"] == junior.BY_ID[f"{prefix}-01"]["topic"]
    assert (card["source"], card["status"], card["checked"]) == ("ФГОС ООО / ФОП ООО", "verified", "2026-12-15")
    metadata = path.read_text(encoding="utf-8").split("---", 2)[1].splitlines()
    assert "exam: младший путь" in metadata and "subject: русский язык, 6 класс" in metadata
    assert 2 <= card["minutes"] <= 6 and card["deep"]
    for field in ("rule", "example", "mistakes"):
        assert len(card[field]) > 200, (slug, field)
    steps = re.findall(r'aria-label="Шаг (\d+)"', card["example"])
    assert len(steps) >= 2 and list(map(int, steps)) == list(range(1, len(steps) + 1))
    assert re.findall(r'<p class="th-answer">(.*?)</p>', card["example"]) == ["Ответ: " + CARD_ANSWERS[key]]


@pytest.mark.parametrize("prefix,pairs", [
    ("jru6ch", {
        "02": ("предложение", "предлажение"),
        "04": ("зарница", "зорница"),
        "06": ("росток", "расток"),
        "07": ("соберу", "собиру"),
        "09": ("запереть", "запиреть"),
        "11": ("зажёг", "зажог"),
        "14": ("замирали", "измеряли"),
        "16": ("вырастают", "выростают"),
    }),
    ("jru6nn", {
        "02": ("глиняный", "глинянный"),
        "04": ("туманное", "туманое"),
        "06": ("соломенную", "соломеную"),
        "08": ("оловянный", "оловяный"),
        "11": ("масленый", "масленный"),
        "12": ("карман", "карма"),
        "14": ("каменный", "поставленный"),
        "16": ("кожаным", "кожанным"),
    }),
    ("jru6cm", {
        "05": ("пятидесяти", "пятьдесяти"),
        "06": ("двое ножниц", "два ножниц"),
        "08": ("двухсот", "двухста"),
        "09": ("ни у кого", "ниукого"),
        "11": ("восьмистах", "восьмисот"),
        "13": ("кое с кем", "кое-с-кем"),
        "14": ("ни с кем", "не с кем"),
        "15": ("пятьдесят", "пятьдесять"),
    }),
    ("jru6sl", {
        "02": ("землекоп", "землокоп"),
        "03": ("птицелов", "птицолов"),
        "06": ("юго-запад", "югозапад"),
        "08": ("полуострову", "полу-острову"),
        "09": ("железнодорожный", "железно-дорожный"),
        "10": ("северо-восточный", "северовосточный"),
        "16": ("светло-зелёный полукруг", "светло зелёный полу-круг"),
    }),
])
def test_grade6_written_answers(prefix, pairs):
    for number, (answer, wrong) in pairs.items():
        tid = f"{prefix}-{number}"
        task = junior.BY_ID[tid]
        assert not task["choices"] and junior.check(task, answer), tid
        assert not junior.check(task, wrong), (tid, wrong)


def test_grade6_subject_page_and_day_plan(client, junior6):
    page = client.get("/u2/p/russian")
    assert page.status_code == 200 and "Верно 0 из 88" in page.text
    view = page.context["view"]
    groups = view["groups"]
    assert [g["topic"] for g in groups] == OLD_TOPICS + [topic for _, _, topic in NEW_TOPICS]
    assert [g["total"] for g in groups] == [6] * 4 + [16] * 4
    assert view["resume"]["href"] == "/u2/p/russian/jru6-01"
    for key, group in enumerate(groups, start=1):
        assert group["theory_key"] == key and group["state"] == "new"
        assert group["theory"]["href"] == f"/u2/learn/jr-rus-6/{key}"
        assert f'href="{group["theory"]["href"]}"' in page.text
        assert f'href="/u2/entry/russian/{key}"' in page.text

    today = client.get("/u2/today")
    assert today.status_code == 200
    plan = [it for it in today.context["plan"] if it["subject"] == "russian"]
    assert [(it["kind"], it["href"]) for it in plan] == [
        ("theory", "/u2/learn/jr-rus-6/1"), ("task", "/u2/p/russian/jru6-01"),
    ]
    assert client.get("/u2/learn/jr-rus-6/9").status_code == 404
    assert client.get("/u2/entry/russian/9").status_code == 404
    assert client.get("/u2/learn/jr-rus-7/5").status_code == 404


@pytest.mark.parametrize("key,prefix,topic", NEW_TOPICS)
def test_grade6_theory_page_and_first_task(client, junior6, key, prefix, topic):
    page = client.get(f"/u2/learn/jr-rus-6/{key}")
    assert page.status_code == 200 and f'<h1 class="th-title">{topic}</h1>' in page.text
    for heading in ("Правило", "Разобранный пример", "Типичные ошибки", "Углубиться"):
        assert heading in page.text
    link = f"/u2/p/russian/{prefix}-01"
    assert f'class="u2-btn th-go" href="{link}"' in page.text
    with connect() as conn:
        assert theory.seen_keys(conn, junior6, "jr-rus-6") == {str(key)}
    task_page = client.get(link)
    assert task_page.status_code == 200 and junior.BY_ID[prefix + "-01"]["prompt"] in task_page.text


@pytest.mark.parametrize("tid,next_id", [
    ("jru6ch-11", "jru6ch-12"), ("jru6nn-16", "jru6cm-01"),
    ("jru6cm-16", "jru6sl-01"), ("jru6sl-16", None),
])
def test_grade6_task_page_accepts_answer_forms(client, junior6, tid, next_id):
    task = junior.BY_ID[tid]
    url = f"/u2/p/russian/{tid}"
    page = client.get(url)
    assert page.status_code == 200 and task["prompt"] in page.text
    assert not _shown_hints(page) and "Подсказка</button>" in page.text
    assert task["hint"] not in page.text and task["explain"] not in page.text
    if task["choices"]:
        assert re.findall(r'class="jr-choice" name="answer" value="([^"]+)"', page.text) == list(task["choices"])
    else:
        assert 'class="jr-input" name="answer"' in page.text and ">Проверить</button>" in page.text
    for answer in task["accept"]:
        result = client.post(url, data={"csrf": _csrf(page), "answer": answer})
        assert result.status_code == 200 and "Верно!" in result.text and task["explain"] in result.text, answer
        links = re.findall(r'<a class="u2-btn" href="([^"]+)">Дальше</a>', result.text)
        assert links == ([f"/u2/p/russian/{next_id}"] if next_id else [])


@pytest.mark.parametrize("tid,wrong,key", [
    ("jru6ch-11", "зажог", 5), ("jru6nn-08", "оловяный", 6),
    ("jru6cm-09", "ниукого", 7), ("jru6sl-15", "В музее сохранили паровоз электровоз и вагон-ресторан.", 8),
])
def test_grade6_task_hints_and_reveal(client, junior6, tid, wrong, key):
    task = junior.BY_ID[tid]
    url = f"/u2/p/russian/{tid}"
    token = _csrf(client.get(url))
    data = {"csrf": token, "answer": wrong}
    retry = client.post(url, data=data)
    assert retry.status_code == 200 and "Почти!" in retry.text and "Правильный ответ:" not in retry.text
    theory_url = f"/u2/learn/jr-rus-6/{key}"
    assert f'href="{theory_url}">Открыть теорию</a>' in retry.text
    assert task["explain"] not in retry.text and task["hint"] not in retry.text
    first = _shown_hints(client.post(url + "/hint", data={"csrf": token}))
    assert len(first) == 1 and first[0] != task["hint"]
    second = client.post(url + "/hint", data={"csrf": token})
    assert _shown_hints(second) == [first[0], task["hint"]] and "Ещё подсказка" not in second.text
    for answer in task["accept"]:
        assert answer.casefold() not in first[0].casefold()
    revealed = client.post(url, data=data)
    assert revealed.status_code == 200 and f'Правильный ответ: <b>{task["accept"][0]}</b>' in revealed.text
    assert task["explain"] in revealed.text and f'href="{theory_url}">Разобраться</a>' in revealed.text


@pytest.mark.parametrize("key,prefix,topic", NEW_TOPICS)
def test_grade6_entry_gap_updates_day_plan(client, junior6, key, prefix, topic):
    url = f"/u2/entry/russian/{key}"
    page = client.get(url)
    assert page.status_code == 200 and f"Входная проверка: {topic}" in page.text
    items = page.context["items"]
    assert 5 <= len(items) <= 7 and len({t["id"] for t in items}) == len(items)
    assert all(t["id"].startswith(prefix + "-") and t["topic"] == topic for t in items)
    data = {"csrf": _csrf(page), "items": page.context["entry_items"], "attempt": page.context["attempt"]}
    for index, item in enumerate(items):
        task = junior.BY_ID[item["id"]]
        wrong = next((c for c in task["choices"] if c != task["accept"][0]), "пропуск")
        data[f"a{index}"] = task["accept"][0] if index < 2 else wrong
    result = client.post(url, data=data)
    assert result.status_code == 200 and f"Верно 2 из {len(items)}" in result.text
    assert "нужно разобраться" in result.text
    today = client.get("/u2/today")
    assert today.status_code == 200
    plan = [it for it in today.context["plan"] if it["subject"] == "russian"]
    assert [(it["kind"], it["href"]) for it in plan] == [
        ("theory", f"/u2/learn/jr-rus-6/{key}"), ("task", f"/u2/p/russian/{prefix}-01"),
    ]
    assert plan[1]["why"] == "пробел"
    assert f"Разобраться: {topic}" in today.text and f'href="/u2/p/russian/{prefix}-01"' in today.text
