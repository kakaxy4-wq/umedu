"""Связь заданий первой темы с теорией и проверкой ответов по русскому языку."""
from app import junior, theory


def test_grade5_signs_block():
    topic = "Разделительные Ъ и Ь и мягкий знак после шипящих"
    tasks = junior.tasks_for(5, "russian")
    block = [t for t in tasks if t["topic"] == topic]
    assert [t["id"] for t in tasks[:24]] == [f"jru5-{n:02}" for n in range(1, 25)]
    assert block == tasks[:6] + tasks[24:34]
    assert [t["id"] for t in block[6:]] == [f"jru5rz-{n:02}" for n in range(1, 11)]
    assert list(junior.topic_keys(5, "russian").items())[:4] == [
        (topic, 1), ("Части речи", 2), ("Запятая при однородных членах", 3), ("Обращение", 4),
    ]
    card = theory.get("jr-rus-5", 1)
    assert card["topic"] == topic and theory.valid_for_exam(card)
    assert len({t["prompt"] for t in block}) == len({t["hint"] for t in block}) == 16
    assert sum(not t["choices"] for t in block) >= 5
    for t in block:
        answer = t["accept"][0]
        hint = junior.hint_for(t)
        assert answer in t["explain"] and answer.casefold() not in hint.casefold(), t["id"]
        assert hint == t["hint"] and " / " not in t["prompt"], t["id"]
        assert answer.replace("ё", "е") in t["accept"], t["id"]
        assert all(junior.check(t, a) for a in t["accept"]), t["id"]
        if t["choices"]:
            assert 3 <= len(t["choices"]) <= 4, t["id"]
            assert [c for c in t["choices"] if junior.check(t, c)] == [answer], t["id"]
