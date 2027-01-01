"""Генераторы литературного чтения 4 класса: банк карточек по разделам учебника (primary_lit_banks).

Тест обобщён по BANKS: все id перебираем целиком (банк конечен), каждое задание сравниваем с его карточкой.
Новый раздел добавляется записью в BANKS — эти тесты подхватывают его сами."""
import random

from app import primary
from app.content import primary_gen
from app.content.primary_lit_banks import BANKS, SECTION_TITLES, TYPES

KINDS = tuple(BANKS)                       # порядок видов = порядок разделов учебника
READING = (4, "reading")


def _key(s):
    return primary.norm(s)


def _kind(t):
    return t["id"].split("-")[1]


def _ids(kind):
    return ["gen-%s-%d" % (kind, i) for i in range(len(BANKS[kind]))]


def _all_tasks():
    return [primary_gen.task_by_id(task_id) for kind in KINDS for task_id in _ids(kind)]


def _tasks_of(kind):
    return [primary_gen.task_by_id(task_id) for task_id in _ids(kind)]


# ---------------------------------------------------------------------- банки

def test_section_titles_cover_all_sections():
    assert len(SECTION_TITLES) == 13                                   # 13 разделов учебника
    assert tuple(BANKS) == tuple(SECTION_TITLES) == KINDS              # все разделы собраны в порядке учебника
    assert all(title and title == title.strip() for title in SECTION_TITLES.values())
    assert all(kind.isascii() and kind.isalnum() for kind in SECTION_TITLES)   # вид — латиница без дефисов
    assert set(TYPES) == {"text", "author", "genre", "hero", "word", "moral", "order", "odd"}
    assert SECTION_TITLES["lchron"] == "Летописи, былины, жития" and SECTION_TITLES["lclas"] == "Чудесный мир классики"


def test_banks_are_big_enough():
    # банки идут в порядке разделов учебника; минимум по спецификации — 16 карточек на вид, всего ≥ 220
    assert KINDS == tuple(SECTION_TITLES)
    assert all(len(BANKS[kind]) >= 16 for kind in KINDS)
    assert sum(len(BANKS[kind]) for kind in KINDS) >= 220
    for kind in ("lchron", "lclas"):                                    # банки первого шага: 18–22 карточки
        assert 18 <= len(BANKS[kind]) <= 22, kind


def test_prompts_are_unique_within_kind():
    for kind in KINDS:
        prompts = [_key(card[1]) for card in BANKS[kind]]
        assert len(prompts) == len(set(prompts)), "повторяющиеся prompt в виде: " + kind


def test_every_card_builds_the_same_task_by_id():
    for kind in KINDS:
        for i, (qtype, prompt, choices, answer, hint, explain) in enumerate(BANKS[kind]):
            task_id = "gen-%s-%d" % (kind, i)
            t = primary_gen.task_by_id(task_id)
            assert t and t["id"] == task_id, task_id
            assert primary_gen.task_by_id(task_id) == t and primary.get_task(task_id) == t, task_id   # детерминизм
            assert t["subject"] == "reading" and t["grade"] == 4, task_id
            assert t["topic"] == SECTION_TITLES[kind] == primary_gen.TOPICS[kind], task_id
            assert (t["prompt"], t["choices"], t["accept"], t["hint"], t["explain"]) == (
                prompt, list(choices), [answer], hint, explain), task_id
            # поле type в условие не попадает — только в qtype
            assert t["qtype"] == qtype and "type" not in t, task_id


def test_choices_are_distinct_and_answer_is_inside():
    for t in _all_tasks():
        answer = t["accept"][0]
        size = 4 if t["qtype"] == "odd" else 3
        assert len(t["choices"]) == size and answer in t["choices"], t["id"]
        assert len({_key(c) for c in t["choices"]}) == size, "кнопки совпадают после norm: " + t["id"]
        assert all(c and c == c.strip() and len(c) <= 60 for c in t["choices"]), t["id"]
        # norm: регистр и пробелы не мешают принять верный ответ
        assert primary.check(t, answer) and primary.check(t, "  %s  " % answer.upper()), t["id"]
        assert all(not primary.check(t, c) for c in t["choices"] if c != answer), t["id"]
        assert not primary.check(t, "") and not primary.check(t, "___нет___"), t["id"]


def test_hint_before_answer_without_it_and_explain_with_it():
    for t in _all_tasks():
        answer = t["accept"][0]
        assert t["prompt"] and t["hint"] and t["explain"], t["id"]
        assert _key(answer) not in _key(t["hint"]), "подсказка раскрывает ответ: %s (%s)" % (t["id"], answer)
        assert _key(answer) in _key(t["explain"]), "в разборе нет ответа: " + t["id"]
        assert _key(t["hint"]) != _key(t["explain"]) and answer not in primary.hint_for(t), t["id"]
        pub = primary.public(t)
        assert not pub["numeric"] and not pub["letter"], t["id"]
        assert pub["choices"] == t["choices"] and pub["hint"] == t["hint"], t["id"]
        assert not {"explain", "accept", "qtype"} & set(pub), t["id"]      # разбор и ответ ученику заранее не видны


def test_types_are_valid_and_varied_in_every_kind():
    for kind in KINDS:
        types = {card[0] for card in BANKS[kind]}
        assert types <= set(TYPES) and len(types) >= 3, kind
        for t in _tasks_of(kind):
            assert t["qtype"] in TYPES and BANKS[kind][int(t["id"].rsplit("-", 1)[1])][0] == t["qtype"], t["id"]


def test_answer_position_varies_in_every_kind():
    for kind in KINDS:
        positions = {card[2].index(card[3]) for card in BANKS[kind]}
        assert len(positions) >= 2, "верный ответ всегда на одной кнопке: " + kind
        assert {t["choices"].index(t["accept"][0]) for t in _tasks_of(kind)} == positions, kind


def test_known_facts_and_quotes_are_present():
    """Опорные факты и точные строки, на которые опирается банк первого шага (летописи и классика)."""
    texts = " ".join(card[1] + " " + card[5] for bank in BANKS.values() for card in bank)   # условия и разборы
    answers = {card[3] for bank in BANKS.values() for card in bank}
    for quote in ("И повесил Олег щит свой на вратах Царьграда",                     # летопись
                  "Ростом только в три вершка, / На спине с двумя горбами",            # Ершов
                  "Подруга дней моих суровых, / Голубка дряхлая моя!",                 # Пушкин, «Няне»
                  "Последняя туча рассеянной бури!",                                   # Пушкин, «Туча»
                  "Унылая пора! Очей очарованье!",                                     # Пушкин, об осени
                  "Свет мой, зеркальце! скажи",                                        # Пушкин, мёртвая царевна
                  "Терек воет, дик и злобен",                                          # Лермонтов
                  "Счастливая, счастливая, невозвратимая пора детства!"):              # Л. Толстой
        assert quote in texts, quote
    for answer in ("П. П. Ершов", "А. С. Пушкин", "М. Ю. Лермонтов", "Л. Н. Толстой", "А. П. Чехов",
                   "Илья Муромец", "Иван", "Елисей", "Об осени", "К Каспию", "Хадерилиаз", "Троицкий"):
        assert answer in answers, answer


# ---------------------------------------------------------------------- плохие id

def test_bad_ids_return_none():
    for kind in KINDS:
        n = len(BANKS[kind])
        bad = ["gen-%s-%d" % (kind, n), "gen-%s-x" % kind, "gen-%s-1-2" % kind, "gen-%s-01" % kind,
               "gen-%s--1" % kind, "gen-%s-1.0" % kind, "gen-%s-+0" % kind, "gen-%s-" % kind, "gen-%s" % kind,
               "gen-%s-0-" % kind, " gen-%s-0" % kind, "gen-%s-0 " % kind, "GEN-%s-0" % kind.upper(), ""]
        for task_id in bad:
            assert primary_gen.task_by_id(task_id) is None, task_id
            assert primary.get_task(task_id) is None, task_id
        # соседние с границами — нормальные id
        assert primary_gen.task_by_id("gen-%s-0" % kind) and primary_gen.task_by_id("gen-%s-%d" % (kind, n - 1))


# ---------------------------------------------------------------------- виды, темы, make_random

def test_reading_kinds_are_registered_generically():
    assert primary_gen.KINDS_BY_SUBJECT[READING] == KINDS == tuple(BANKS)
    assert all(k in primary_gen.GEN and k in primary_gen._RANDOM for k in KINDS)
    assert all(primary_gen.TOPICS[k] == SECTION_TITLES[k] for k in KINDS)
    assert primary_gen.has_kinds(4, "reading") and not primary_gen.has_kinds(3, "reading")
    done = {"gen-%s-0" % k for k in KINDS} | {"gen-mul-6-7", "gen-rud-берег"}
    assert primary_gen.count_solved(done, 4, "reading") == len(KINDS)
    assert primary_gen.count_solved(done, 4, "russian") == 1 and primary_gen.count_solved(done, 3, "math") == 1
    # русский не тронут: карточки 5-полевые, без qtype, тема и предмет прежние
    assert primary_gen.KINDS_BY_SUBJECT[(4, "russian")] == ("rud", "nend", "aend", "conj", "pron", "syn")
    for kind in ("pron", "syn"):
        t = primary_gen.task_by_id("gen-%s-0" % kind)
        assert t["subject"] == "russian" and "qtype" not in t and t["topic"] == primary_gen.TOPICS[kind]
    assert not set(KINDS) & set(primary_gen.KINDS_BY_SUBJECT[(4, "russian")])          # виды не пересекаются


def test_make_random_gives_cards_of_the_kind():
    for n, kind in enumerate(KINDS):
        random.seed(4400 + n)
        seen = set()
        for _ in range(80):
            t = primary_gen.make_random(4, "reading", kinds=(kind,))
            assert t and _kind(t) == kind and t["subject"] == "reading", kind
            assert primary_gen.task_by_id(t["id"]) == t, t["id"]
            seen.add(t["id"])
        assert seen and seen <= set(_ids(kind)), kind
        assert len(seen) >= min(10, len(BANKS[kind])), kind
    # строка — как один вид
    random.seed(99)
    assert {_kind(primary_gen.make_random(4, "reading", kinds=KINDS[0])) for _ in range(20)} == {KINDS[0]}
    # без kinds — случай по всем видам чтения
    random.seed(100)
    assert {_kind(primary_gen.make_random(4, "reading")) for _ in range(400)} == set(KINDS)
    # пересечение с доступным для класса и предмета: чужие виды отсеиваются, пусто — None
    assert primary_gen.make_random(3, "reading") is None                          # чтение только в 4 классе
    assert primary_gen.make_random(4, "russian", kinds=KINDS) is None
    assert primary_gen.make_random(4, "math", kinds=KINDS) is None
    assert primary_gen.make_random(4, "reading", kinds=("mul2",)) is None
    assert primary_gen.make_random(4, "reading", kinds=("nope",)) is None
    # exclude работает
    random.seed(101)
    first = primary_gen.make_random(4, "reading", kinds=(KINDS[0],))
    second = primary_gen.make_random(4, "reading", kinds=(KINDS[0],), exclude={first["id"]})
    assert _kind(second) == KINDS[0] and second["id"] != first["id"]
