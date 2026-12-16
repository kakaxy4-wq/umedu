"""Русский язык 7 класса. Проверка тематических блоков, ответов, подсказок и связи с теорией."""
from app import junior, theory


def test_grade7_participles_block():
    topic = "Причастие: суффиксы и Н/НН"
    topics = junior.topic_keys(7, "russian")
    assert list(topics.items())[:5] == [
        ("Причастные и деепричастные обороты", 1),
        ("Не с глаголами и прилагательными", 2),
        ("Наречия", 3),
        ("Запятая в сложном предложении", 4),
        (topic, 5),
    ]
    tasks = junior.tasks_for(7, "russian")
    block = [t for t in tasks if t["topic"] == topic]
    assert [t["id"] for t in tasks[:24]] == [f"jru7-{n:02}" for n in range(1, 25)]
    assert tasks[24:40] == block
    assert [t["id"] for t in block] == [f"jru7pr-{n:02}" for n in range(1, 17)]
    _check_block(block, 5)

    card = theory.get("jr-rus-7", 5)
    assert card and theory.valid_for_exam(card)
    assert (card["slug"], card["topic"], card["checked"]) == ("jr-rus7-05", topic, "2026-12-15")
    assert card["deep"] and "Ответ: высушенные, высушены" in card["example"]


def test_grade7_gerunds_block():
    topic = "Деепричастие: образование, вид и НЕ с деепричастиями"
    assert junior.topic_keys(7, "russian")[topic] == 6
    tasks = junior.tasks_for(7, "russian")
    block = [t for t in tasks if t["topic"] == topic]
    assert tasks[40:56] == block
    assert [t["id"] for t in block] == [f"jru7dp-{n:02}" for n in range(1, 17)]
    _check_block(block, 6)

    card = theory.get("jr-rus-7", 6)
    assert card and theory.valid_for_exam(card)
    assert (card["slug"], card["topic"], card["checked"]) == ("jr-rus7-06", topic, "2026-12-15")
    assert card["deep"] and "Ответ: Так и не сверив цитату с оригиналом" in card["example"]


def test_grade7_ne_ni_block():
    topic = "НЕ и НИ в разных частях речи"
    assert junior.topic_keys(7, "russian")[topic] == 7
    tasks = junior.tasks_for(7, "russian")
    block = [t for t in tasks if t["topic"] == topic]
    assert tasks[56:72] == block
    assert [t["id"] for t in block] == [f"jru7ni-{n:02}" for n in range(1, 17)]
    _check_block(block, 7)

    comma_task = junior.get_task("jru7ni-13")
    assert junior.needs_punct(comma_task)
    assert len({junior.norm(v) for v in comma_task["choices"]}) == 1
    assert not junior.check(junior.get_task("jru7ni-08"), "ниукого")
    assert not junior.check(junior.get_task("jru7ni-09"), "ни с кем")
    assert not junior.check(junior.get_task("jru7ni-15"), "никто иной")

    card = theory.get("jr-rus-7", 7)
    assert card and theory.valid_for_exam(card)
    assert (card["slug"], card["topic"], card["checked"]) == ("jr-rus7-07", topic, "2026-12-15")
    assert card["deep"] and "Ни у кого из нас не оказалось ни карты, ни компаса." in card["example"]


def _check_block(block, key):
    assert len({t["prompt"] for t in block}) == len({t["hint"] for t in block}) == 16
    assert sum(not t["choices"] for t in block) >= 5

    for task in block:
        tid = task["id"]
        assert junior.theory_key_of(task) == key, tid
        answer = task["accept"][0]
        assert answer in task["explain"] and " / " not in task["prompt"], tid
        hint = junior.hint_for(task)
        assert hint == task["hint"] and hint and not any(w in hint.casefold() for w in ("числа", "число")), tid
        for variant in task["accept"]:
            assert junior.check(task, variant) and variant.casefold() not in hint.casefold(), tid
        assert not junior.check(task, "") and not junior.check(task, "___нет___"), tid
        if task["choices"]:
            assert 3 <= len(task["choices"]) <= 4, tid
            assert [v for v in task["choices"] if junior.check(task, v)] == [answer], tid
        else:
            assert answer.replace("ё", "е") in task["accept"], tid
