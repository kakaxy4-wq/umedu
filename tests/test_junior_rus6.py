"""Банк русского языка 6 класса и его карточки теории."""

from app import junior, theory


def test_grade6_alternating_roots_block():
    topic = "Чередующиеся гласные в корне"
    tasks = junior.tasks_for(6, "russian")
    assert [t["id"] for t in tasks[:24]] == [f"jru6-{n:02}" for n in range(1, 25)]
    assert list(junior.topic_keys(6, "russian").items())[:5] == [
        ("Приставки", 1), ("Падежи по вопросу", 2), ("Запятая в ССП", 3),
        ("Приставки пре- и при-", 4), (topic, 5),
    ]
    block = [t for t in tasks if t["topic"] == topic]
    assert tasks[24:40] == block
    assert [t["id"] for t in block] == [f"jru6ch-{n:02}" for n in range(1, 17)]
    _check_task_block(block)


def _check_task_block(block):
    assert sum(not t["choices"] for t in block) >= 5
    for field in ("prompt", "hint"):
        assert len({t[field] for t in block}) == 16
    for t in block:
        tid, first = t["id"], t["accept"][0]
        assert first in t["explain"] and " / " not in t["prompt"], tid
        hint = junior.hint_for(t)
        assert hint == t["hint"] and hint, tid
        assert "число" not in hint.casefold() and "числа" not in hint.casefold(), tid
        for answer in t["accept"]:
            assert answer.casefold() not in hint.casefold() and junior.check(t, answer), tid
            assert answer.replace("ё", "е") in t["accept"], tid
        if t["choices"]:
            assert 3 <= len(t["choices"]) <= 4, tid
            assert [c for c in t["choices"] if junior.check(t, c)] == [first], tid


def test_grade6_alternating_roots_written_answers():
    pairs = {
        "02": ("предложение", "предлажение"),
        "04": ("зарница", "зорница"),
        "06": ("росток", "расток"),
        "07": ("соберу", "собиру"),
        "09": ("запереть", "запиреть"),
        "11": ("зажёг", "зажог"),
        "14": ("замирали", "измеряли"),
        "16": ("вырастают", "выростают"),
    }
    for number, (answer, wrong) in pairs.items():
        task = junior.BY_ID[f"jru6ch-{number}"]
        assert not task["choices"] and junior.check(task, answer), number
        assert not junior.check(task, wrong), number


def test_grade6_alternating_roots_theory():
    card = theory.get("jr-rus-6", 5)
    assert card and theory.valid_for_exam(card)
    assert card["topic"] == junior.BY_ID["jru6ch-01"]["topic"]
    assert card["slug"] == "jr-rus6-05" and card["checked"] == "2026-12-15"
    assert "Ответ: выросли, касаются" in card["example"] and card["deep"]


def test_grade6_adjective_n_block():
    topic = "Н и НН в прилагательных"
    tasks = junior.tasks_for(6, "russian")
    block = [t for t in tasks if t["topic"] == topic]
    assert junior.topic_keys(6, "russian")[topic] == 6
    assert tasks[40:56] == block
    assert [t["id"] for t in block] == [f"jru6nn-{n:02}" for n in range(1, 17)]
    _check_task_block(block)


def test_grade6_adjective_n_written_answers():
    pairs = {
        "02": ("глиняный", "глинянный"),
        "04": ("туманное", "туманое"),
        "06": ("соломенную", "соломеную"),
        "08": ("оловянный", "оловяный"),
        "11": ("масленый", "масленный"),
        "12": ("карман", "карма"),
        "14": ("каменный", "поставленный"),
        "16": ("кожаным", "кожанным"),
    }
    for number, (answer, wrong) in pairs.items():
        task = junior.BY_ID[f"jru6nn-{number}"]
        assert not task["choices"] and junior.check(task, answer), number
        assert not junior.check(task, wrong), number


def test_grade6_adjective_n_theory():
    card = theory.get("jr-rus-6", 6)
    assert card and theory.valid_for_exam(card)
    assert card["topic"] == junior.BY_ID["jru6nn-01"]["topic"]
    assert card["slug"] == "jr-rus6-06" and card["checked"] == "2026-12-15"
    assert "Ответ: гусиный пух, старинный узор" in card["example"] and card["deep"]


def test_grade6_numerals_pronouns_block():
    topic = "Числительные и местоимения"
    tasks = junior.tasks_for(6, "russian")
    block = [t for t in tasks if t["topic"] == topic]
    assert junior.topic_keys(6, "russian")[topic] == 7
    assert tasks[56:72] == block
    assert [t["id"] for t in block] == [f"jru6cm-{n:02}" for n in range(1, 17)]
    _check_task_block(block)
    punctuation = block[-1]
    assert junior.needs_punct(punctuation)
    assert len({junior.norm(c) for c in punctuation["choices"]}) == 1


def test_grade6_numerals_pronouns_written_answers():
    pairs = {
        "05": ("пятидесяти", "пятьдесяти"),
        "06": ("двое ножниц", "два ножниц"),
        "08": ("двухсот", "двухста"),
        "09": ("ни у кого", "ниукого"),
        "11": ("восьмистах", "восьмисот"),
        "13": ("кое с кем", "кое-с-кем"),
        "14": ("ни с кем", "не с кем"),
        "15": ("пятьдесят", "пятьдесять"),
    }
    for number, (answer, wrong) in pairs.items():
        task = junior.BY_ID[f"jru6cm-{number}"]
        assert not task["choices"] and junior.check(task, answer), number
        assert not junior.check(task, wrong), number


def test_grade6_numerals_pronouns_theory():
    card = theory.get("jr-rus-6", 7)
    assert card and theory.valid_for_exam(card)
    assert card["topic"] == junior.BY_ID["jru6cm-01"]["topic"]
    assert card["slug"] == "jr-rus6-07" and card["checked"] == "2026-12-15"
    assert "Ответ: пятистах, кое с кем" in card["example"] and card["deep"]
