"""Русский язык 7 класса. Тема 5, проверка ответов и связь с карточкой теории."""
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
    assert len({t["prompt"] for t in block}) == len({t["hint"] for t in block}) == 16
    assert sum(not t["choices"] for t in block) >= 5

    for task in block:
        tid = task["id"]
        assert junior.theory_key_of(task) == 5, tid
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

    card = theory.get("jr-rus-7", 5)
    assert card and theory.valid_for_exam(card)
    assert (card["slug"], card["topic"], card["checked"]) == ("jr-rus7-05", topic, "2026-12-15")
    assert card["deep"] and "Ответ: высушенные, высушены" in card["example"]
