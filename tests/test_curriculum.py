"""Реестр программы и тем 3–4 классов: четверти 4 класса по датам, темы по предметам, тема по умолчанию для плана."""
from datetime import date, datetime

from test_app import client  # noqa: F401  — добавляет корень в sys.path

from app.content import curriculum, primary_gen
from app.content.primary_lit_banks import BANKS, SECTION_TITLES
from app.content.primary_tasks import TASKS

# id → (четверть, название, виды генератора) — как в программе «Школа России», 4 класс
_EXPECTED = {
    "m4numbers": (1, "Многозначные числа", ("add4", "sub4", "add6", "sub6")),
    "m4muldiv": (2, "Умножение и деление", ("mul2", "mul22", "div2", "rem")),
    "m4units": (3, "Единицы измерения", ("units",)),
    "m4motion": (3, "Задачи на движение", ("motion",)),
    "m4frac": (3, "Доли", ("frac",)),
    "m4measure": (4, "Периметр и площадь", ("peri", "area")),
    "m4spell": (1, "Орфография", ("rud",)),
    "m4ncase": (2, "Падежи существительных", ("nend",)),
    "m4adj": (3, "Падежные окончания прилагательных", ("aend",)),
    "m4pron": (3, "Местоимения", ("pron",)),
    "m4verb": (4, "Спряжение глаголов", ("conj",)),
    "m4syn": (4, "Синтаксис", ("syn",)),
}
# литературное чтение: раздел учебника = вид = тема; в реестре только разделы, чей банк уже есть
_READING = tuple((tid, q, kind) for tid, q, kind in curriculum.READING_SECTIONS if kind in BANKS)
_EXPECTED.update({tid: (q, SECTION_TITLES[kind], (kind,)) for tid, q, kind in _READING})

# 3 класс: четверти нет, виды — только генераторы 3 класса; у тем только из статики видов нет,
# её задания — статика с названием темы
_EXPECTED_3 = {
    "m3table": (None, "Таблица умножения", ("mul",)),
    "m3div": (None, "Деление", ("div",)),
    "m3order": (None, "Порядок действий", ("ord",)),
    "m3numbers": (None, "Многозначные числа", ()),
    "m3tasks": (None, "Задачи", ()),
    "m3units": (None, "Единицы измерения", ()),
    "m3measure": (None, "Периметр и площадь", ()),
    "r3dict": (None, "Словарные слова", ("rud",)),
    "r3parts": (None, "Состав слова", ()),
    "r3speech": (None, "Части речи", ()),
    "r3vowel": (None, "Безударные гласные", ()),
    "r3pair": (None, "Парные согласные", ()),
    "r3zhishi": (None, "Жи-ши", ()),
    "r3sep": (None, "Разделительные ъ и ь", ()),
    "w3earth": (None, "Земля и страна", ()),
    "w3living": (None, "Живая и неживая природа", ()),
    "w3animals": (None, "Животные и растения", ()),
    "w3water": (None, "Вода и воздух", ()),
    "w3human": (None, "Человек", ()),
    "w3safety": (None, "Безопасность", ()),
}


def test_quarter_follows_school_terms():
    assert curriculum.current_quarter(date(2026, 11, 30)) == 2          # конец 2-й четверти
    edges = {(2026, 8, 31): 4, (2026, 9, 1): 1, (2026, 10, 31): 1, (2026, 11, 1): 2, (2026, 12, 31): 2,
             (2027, 1, 1): 3, (2027, 3, 31): 3, (2027, 4, 1): 4, (2027, 5, 9): 4, (2027, 8, 31): 4}
    for (year, month, day), quarter in edges.items():
        assert curriculum.current_quarter(date(year, month, day)) == quarter, (year, month, day)
    assert curriculum.current_quarter(date(2027, 2, 14)) == 3
    assert curriculum.current_quarter() == curriculum.current_quarter(date.today())
    assert curriculum.current_quarter(datetime(2026, 11, 30, 12, 0)) == 2     # datetime из базы тоже подходит


def test_default_program_and_switcher_list():
    assert curriculum.DEFAULT_PROGRAM == "school_russia"
    program = curriculum.PROGRAMS[curriculum.DEFAULT_PROGRAM]
    assert program["id"] == "school_russia" and program["title"] == "Школа России"
    assert program["authors"]["math"] == "М. И. Моро"
    assert program["authors"]["russian"] == "В. П. Канакина, В. Г. Горецкий"
    assert program["grades"] == (3, 4)
    assert set(program["authors"]) == {"math", "russian", "reading"}   # новых авторов нет, окружающему миру не добавляли
    listed = curriculum.programs()
    assert [p["id"] for p in listed] == ["school_russia"]
    assert [p["id"] for p in curriculum.programs(4)] == ["school_russia"]
    assert [p["id"] for p in curriculum.programs(3)] == ["school_russia"]
    assert curriculum.programs(5) == []                                     # класс без программы
    listed[0]["title"] = "изменено"                                         # список — копии, реестр цел
    assert curriculum.PROGRAMS["school_russia"]["title"] == "Школа России"


def test_topics_match_program_and_cover_all_quarters():
    math = curriculum.topics_for("school_russia", 4, "math")
    russian = curriculum.topics_for("school_russia", 4, "russian")
    reading = curriculum.topics_for("school_russia", 4, "reading")
    assert [t["id"] for t in math] == ["m4numbers", "m4muldiv", "m4units", "m4motion", "m4frac", "m4measure"]
    assert [t["id"] for t in russian] == ["m4spell", "m4ncase", "m4adj", "m4pron", "m4verb", "m4syn"]
    for subject in ("math", "russian", "reading"):
        assert {t["quarter"] for t in curriculum.topics_for("school_russia", 4, subject)} == {1, 2, 3, 4}
    assert len(reading) == 13
    assert [t["quarter"] for t in reading].count(1) == 2
    assert [t["quarter"] for t in reading].count(2) == 2
    assert [t["quarter"] for t in reading].count(3) == 4
    assert [t["quarter"] for t in reading].count(4) == 5
    assert [t["id"] for t in reading] == ["r4chron", "r4clas", "r4poet1", "r4tales",
                                          "r4time", "r4child", "r4poet2", "r4nature",
                                          "r4poet3", "r4home", "r4fant", "r4world", "r4fable"]
    assert [t["id"] for t in curriculum.topics_for("school_russia", 4)] == (
        [t["id"] for t in math] + [t["id"] for t in russian] + [t["id"] for t in reading])
    assert [t["id"] for t in curriculum.topics_for("school_russia", 3)] == list(_EXPECTED_3)
    assert [t["id"] for t in curriculum.topics_for("school_russia", 3, "world")] == [
        "w3earth", "w3living", "w3animals", "w3water", "w3human", "w3safety"]
    assert curriculum.topics_for("school_russia", 3, "reading") == []
    assert curriculum.topics_for("school_russia", 4, "world") == []
    assert curriculum.topics_for("нет-такой-программы", 4) == []


def test_topic_fields_are_complete_and_stable():
    assert [t["id"] for t in curriculum.TOPICS] == list(_EXPECTED) + list(_EXPECTED_3)
    assert len({t["id"] for t in curriculum.TOPICS}) == len(curriculum.TOPICS)
    assert not set(_EXPECTED) & set(_EXPECTED_3)                       # id тем 3 и 4 класса не пересекаются
    for t in curriculum.TOPICS:
        assert set(t) == {"id", "program", "grade", "subject", "quarter", "title", "kinds", "static_topics"}
        assert t["program"] == curriculum.DEFAULT_PROGRAM and t["title"]
        assert t["subject"] in ("math", "russian", "reading", "world")
        assert t["id"].isascii() and t["id"].isalnum()                 # без дефисов: не путать с gen-...
        assert len(set(t["kinds"])) == len(t["kinds"])
        assert t["static_topics"] == (t["title"],)                     # статика называется как тема
        expected = _EXPECTED_3 if t["id"] in _EXPECTED_3 else _EXPECTED
        assert (t["quarter"], t["title"], t["kinds"]) == expected[t["id"]], t["id"]
        if t["id"] in _EXPECTED_3:
            # 3 класс: четверти нет, задания — виды генераторов 3 класса или статика с названием темы
            assert t["grade"] == 3 and t["quarter"] is None
            assert t["kinds"] or any(task["grade"] == 3 and task["subject"] == t["subject"]
                                     and task["topic"] == t["title"] for task in TASKS), t["id"]
            assert all(k in primary_gen.KINDS_BY_SUBJECT[(3, t["subject"])] for k in t["kinds"]), t["id"]
        else:
            assert t["grade"] == 4 and t["quarter"] in (1, 2, 3, 4) and t["kinds"]


def test_topic_by_id_known_and_unknown():
    topic = curriculum.topic_by_id("m4muldiv")
    assert (topic["title"], topic["quarter"], topic["subject"], topic["kinds"]) == (
        "Умножение и деление", 2, "math", ("mul2", "mul22", "div2", "rem"))
    third = curriculum.topic_by_id("w3safety")
    assert (third["title"], third["quarter"], third["grade"], third["subject"], third["kinds"]) == (
        "Безопасность", None, 3, "world", ())
    for unknown in ("m4muldiv-1", "m5muldiv", "gen-mul-6-7", "Умножение", "m4muldi", "", None, 4, ["m4muldiv"]):
        assert curriculum.topic_by_id(unknown) is None, unknown
    topic["title"] = "изменено"                                         # вернули копию, реестр цел
    assert curriculum.topic_by_id("m4muldiv")["title"] == "Умножение и деление"


def test_default_topic_is_first_topic_of_current_quarter():
    today = date(2026, 11, 30)
    assert curriculum.default_topic("school_russia", 4, "math", today)["id"] == "m4muldiv"
    assert curriculum.default_topic("school_russia", 4, "russian", today)["id"] == "m4ncase"
    assert curriculum.default_topic("school_russia", 4, "reading", today)["id"] == "r4poet1"
    assert curriculum.default_topic("school_russia", 4, "math") == curriculum.default_topic(
        "school_russia", 4, "math", date.today())
    assert curriculum.default_topic("school_russia", 4, "math", date(2026, 9, 1))["id"] == "m4numbers"
    assert curriculum.default_topic("school_russia", 4, "math", date(2027, 2, 10))["id"] == "m4units"
    assert curriculum.default_topic("school_russia", 4, "math", date(2027, 5, 15))["id"] == "m4measure"
    assert curriculum.default_topic("school_russia", 4, "russian", date(2027, 8, 1))["id"] == "m4verb"
    assert curriculum.default_topic("school_russia", 4, "math", today) == curriculum.topics_for("school_russia", 4, "math")[1]
    # 3 класс: тем без четвертей тема по умолчанию — первая в списке, в любой день
    assert curriculum.default_topic("school_russia", 3, "math", today)["id"] == "m3table"
    assert curriculum.default_topic("school_russia", 3, "world", date(2027, 5, 15))["id"] == "w3earth"
    assert curriculum.default_topic("school_russia", 3, "reading", today) is None


def test_kinds_for_topic_or_id():
    kinds = ("mul2", "mul22", "div2", "rem")
    assert curriculum.kinds_for("m4muldiv") == kinds
    assert curriculum.kinds_for(curriculum.topic_by_id("m4muldiv")) == kinds
    assert curriculum.kinds_for(curriculum.default_topic("school_russia", 4, "math", date(2026, 11, 30))) == kinds
    assert curriculum.kinds_for({"id": "x", "kinds": ["add6", "sub6"]}) == ("add6", "sub6")
    assert curriculum.kinds_for("нет-такой-темы") == () and curriculum.kinds_for(None) == ()
    assert curriculum.kinds_for({"title": "без видов"}) == ()
    assert curriculum.kinds_for("m3table") == ("mul",) and curriculum.kinds_for("m3tasks") == ()


def test_math_topics_use_existing_generators():
    """Виды математических тем — реальные генераторы 4 класса, в том же порядке. Русские виды появятся позже."""
    kinds = tuple(k for t in curriculum.topics_for("school_russia", 4, "math") for k in t["kinds"])
    assert kinds == primary_gen.KINDS_BY_SUBJECT[(4, "math")]
    assert all(k in primary_gen.GEN for k in kinds)
    assert curriculum.kinds_for("m4ncase") == ("nend",)                # реестр русского уже полный
