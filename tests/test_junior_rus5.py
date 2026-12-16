"""Связь заданий русского языка за 5 класс с теорией и проверкой ответов."""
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
    _check_block(block)


def test_grade5_root_spelling_block():
    topic = "Безударные гласные и парные согласные в корне"
    block = [t for t in junior.tasks_for(5, "russian") if t["topic"] == topic]
    assert [t["id"] for t in block] == [f"jru5vk-{n:02}" for n in range(1, 17)]
    assert junior.topic_keys(5, "russian")[topic] == 5
    card = theory.get("jr-rus-5", 5)
    assert card["slug"] == "jr-rus5-05" and card["topic"] == topic and theory.valid_for_exam(card)
    _check_block(block)


def test_grade5_word_structure_block():
    topic = "Состав слова и словообразование"
    tasks = junior.tasks_for(5, "russian")
    block = [t for t in tasks if t["topic"] == topic]
    assert block == tasks[50:66]
    assert [t["id"] for t in block] == [f"jru5sc-{n:02}" for n in range(1, 17)]
    assert junior.topic_keys(5, "russian")[topic] == 6
    card = theory.get("jr-rus-5", 6)
    assert card["slug"] == "jr-rus5-06" and card["topic"] == topic and theory.valid_for_exam(card)
    _check_block(block)


def test_grade5_noun_declension_block():
    topic = "Склонение существительных и падежные окончания"
    tasks = junior.tasks_for(5, "russian")
    block = [t for t in tasks if t["topic"] == topic]
    assert block == tasks[66:82]
    assert [t["id"] for t in block] == [f"jru5sk-{n:02}" for n in range(1, 17)]
    assert junior.topic_keys(5, "russian")[topic] == 7
    card = theory.get("jr-rus-5", 7)
    assert card["slug"] == "jr-rus5-07" and card["topic"] == topic and theory.valid_for_exam(card)
    _check_block(block)


def test_grade5_verb_block():
    topic = "Глагол: -тся и -ться, Ь в глаголах, время"
    tasks = junior.tasks_for(5, "russian")
    block = [t for t in tasks if t["topic"] == topic]
    assert block == tasks[82:98]
    assert [t["id"] for t in block] == [f"jru5gl-{n:02}" for n in range(1, 17)]
    assert junior.topic_keys(5, "russian")[topic] == 8
    card = theory.get("jr-rus-5", 8)
    assert card["slug"] == "jr-rus5-08" and card["topic"] == topic and theory.valid_for_exam(card)
    _check_block(block)


def _check_block(block):
    assert len({t["prompt"] for t in block}) == len({t["hint"] for t in block}) == 16
    assert sum(not t["choices"] for t in block) >= 5
    for t in block:
        answer = t["accept"][0]
        hint = junior.hint_for(t)
        assert answer in t["explain"] and answer.casefold() not in hint.casefold(), t["id"]
        assert hint == t["hint"] and " / " not in t["prompt"], t["id"]
        assert all(word not in hint.casefold() for word in ("числа", "число")), t["id"]
        assert answer.replace("ё", "е") in t["accept"], t["id"]
        assert all(junior.check(t, a) for a in t["accept"]), t["id"]
        if t["choices"]:
            assert 3 <= len(t["choices"]) <= 4, t["id"]
            assert [c for c in t["choices"] if junior.check(t, c)] == [answer], t["id"]
