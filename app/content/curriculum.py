"""Реестр программ и тем начальной школы: что сейчас проходят в школе.

Новая программа — запись в PROGRAMS и её темы в TOPICS. id тем — латиница без дефисов
(чтобы не путать с id заданий gen-...), стабильные: на них ссылаются выбранные учеником
темы (primary_pref). В шаблоны попадает только title отсюда, никакого ввода пользователя.

4 класс идёт по четвертям. Учебные четверти РФ (типичные каникулы): 1-я — 1 сен—31 окт, 2-я — 1 ноя—31 дек,
3-я — 1 янв—31 мар, 4-я — 1 апр—31 авг (май—август считаем 4-й четвертью, летом — тоже).
Разбивки программы 3 класса по четвертям в проекте нет, поэтому темы 3 класса идут одним списком
(quarter None, NO_QUARTER_GRADES): генераторы 3 класса, затем темы только из статики в порядке банка
заданий. Тема по умолчанию там — первая в списке, в любой день.

Задания темы — её виды генератора (kinds) и статика. static_topics называет темы статических заданий
(поле topic в primary_tasks); по умолчанию статика называется так же, как тема программы. Тема только
из статики (окружающий мир, большая часть русского языка 3 класса) обходится без генератора: kinds
пустые, и все её задания — static_topics.

Литературное чтение 4 класса: раздел учебника = вид генератора = тема программы. Тема попадает
в реестр только когда банк вида уже есть (primary_lit_banks.BANKS) — иначе генератор не смог бы
собрать её задания; с появлением банка тема появляется сама.
"""
from datetime import date

from .primary_lit_banks import BANKS as _LIT_BANKS
from .primary_lit_banks import SECTION_TITLES as _LIT_TITLES
from .primary_tasks import TASKS as _TASKS

DEFAULT_PROGRAM = "school_russia"

PROGRAMS = {
    "school_russia": {
        "id": "school_russia",
        "title": "Школа России",
        "authors": {"math": "М. И. Моро", "russian": "В. П. Канакина, В. Г. Горецкий",
                    "reading": "Л. Ф. Климанова, В. Г. Горецкий"},
        "grades": (3, 4),
    },
}

SUBJECTS = ("math", "russian", "reading", "world")
QUARTERS = (1, 2, 3, 4)
NO_QUARTER_GRADES = (3,)
_STATIC_TOPICS = {(t["grade"], t["subject"], t["topic"]) for t in _TASKS}


def _t(tid, quarter, title, kinds, subject, grade=4, program=DEFAULT_PROGRAM, static=None):
    """Тема программы. kinds — виды генератора (пустые у темы только из статики); static — темы
    статических заданий (поле topic в primary_tasks), по умолчанию тема называется как сама тема."""
    return {"id": tid, "program": program, "grade": grade, "subject": subject, "quarter": quarter,
            "title": title, "kinds": tuple(kinds),
            "static_topics": tuple(static) if static is not None else (title,)}


TOPICS = [
    # --------------------------------------------------------------- математика, 4 класс
    _t("m4numbers", 1, "Многозначные числа", ("add4", "sub4", "add6", "sub6"), subject="math"),
    _t("m4muldiv", 2, "Умножение и деление", ("mul2", "mul22", "div2", "rem"), subject="math"),
    _t("m4units", 3, "Единицы измерения", ("units",), subject="math"),
    _t("m4motion", 3, "Задачи на движение", ("motion",), subject="math"),
    _t("m4frac", 3, "Доли", ("frac",), subject="math"),
    _t("m4measure", 4, "Периметр и площадь", ("peri", "area"), subject="math"),
    # --------------------------------------------------------------- русский язык, 4 класс
    _t("m4spell", 1, "Орфография", ("rud",), subject="russian"),
    _t("m4ncase", 2, "Падежи существительных", ("nend",), subject="russian"),
    _t("m4adj", 3, "Падежные окончания прилагательных", ("aend",), subject="russian"),
    _t("m4pron", 3, "Местоимения", ("pron",), subject="russian"),
    _t("m4verb", 4, "Спряжение глаголов", ("conj",), subject="russian"),
    _t("m4syn", 4, "Синтаксис", ("syn",), subject="russian"),
]

# ------------------------------------------------------------- литературное чтение, 4 класс
# Разделы учебника в его порядке: (id темы, четверть, вид генератора — банк раздела). Название тема берёт
# из SECTION_TITLES. В TOPICS раздел попадает, только когда его банк уже есть в BANKS.
READING_SECTIONS = (
    ("r4chron", 1, "lchron"),
    ("r4clas", 1, "lclas"),
    ("r4poet1", 2, "lpoet1"),
    ("r4tales", 2, "ltales"),
    ("r4time", 3, "ltime"),
    ("r4child", 3, "lchild"),
    ("r4poet2", 3, "lpoet2"),
    ("r4nature", 3, "lnature"),
    ("r4poet3", 4, "lpoet3"),
    ("r4home", 4, "lhome"),
    ("r4fant", 4, "lfant"),
    ("r4world", 4, "lworld"),
    ("r4fable", 4, "lfable"),
)

TOPICS += [_t(tid, quarter, _LIT_TITLES[kind], (kind,), subject="reading")
           for tid, quarter, kind in READING_SECTIONS if kind in _LIT_BANKS]

# 3 класс: темы без четвертей одним списком. Первые темы математики и русского языка — генераторы 3 класса
# вместе со статикой той же темы; темы только из статики обходятся без генератора.
TOPICS += [
    # математика, 3 класс
    _t("m3table", None, "Таблица умножения", ("mul",), subject="math", grade=3),
    _t("m3div", None, "Деление", ("div",), subject="math", grade=3),
    _t("m3order", None, "Порядок действий", ("ord",), subject="math", grade=3),
    _t("m3numbers", None, "Многозначные числа", (), subject="math", grade=3),
    _t("m3tasks", None, "Задачи", (), subject="math", grade=3),
    _t("m3units", None, "Единицы измерения", (), subject="math", grade=3),
    _t("m3measure", None, "Периметр и площадь", (), subject="math", grade=3),
    # русский язык, 3 класс
    _t("r3dict", None, "Словарные слова", ("rud",), subject="russian", grade=3),
    _t("r3parts", None, "Состав слова", (), subject="russian", grade=3),
    _t("r3speech", None, "Части речи", (), subject="russian", grade=3),
    _t("r3vowel", None, "Безударные гласные", (), subject="russian", grade=3),
    _t("r3pair", None, "Парные согласные", (), subject="russian", grade=3),
    _t("r3zhishi", None, "Жи-ши", (), subject="russian", grade=3),
    _t("r3sep", None, "Разделительные ъ и ь", (), subject="russian", grade=3),
    # окружающий мир, 3 класс: генераторов нет, только статика
    _t("w3earth", None, "Земля и страна", (), subject="world", grade=3),
    _t("w3living", None, "Живая и неживая природа", (), subject="world", grade=3),
    _t("w3animals", None, "Животные и растения", (), subject="world", grade=3),
    _t("w3water", None, "Вода и воздух", (), subject="world", grade=3),
    _t("w3human", None, "Человек", (), subject="world", grade=3),
    _t("w3safety", None, "Безопасность", (), subject="world", grade=3),
]

_BY_ID = {t["id"]: t for t in TOPICS}


def current_quarter(today=None):
    """Учебная четверть даты (по умолчанию сегодня): 1–4."""
    d = today or date.today()
    month_day = (d.month, d.day)
    if (9, 1) <= month_day <= (10, 31):
        return 1
    if (11, 1) <= month_day <= (12, 31):
        return 2
    if (1, 1) <= month_day <= (3, 31):
        return 3
    return 4


def topics_for(program, grade, subject=None):
    """Темы программы для класса (и предмета) в порядке реестра — копии, их можно дополнять флагами."""
    return [dict(t) for t in TOPICS if t["program"] == program and t["grade"] == grade
            and (subject is None or t["subject"] == subject)]


def topic_by_id(tid):
    """Тема по id или None: неизвестный id не должен попадать в предпочтения ученика."""
    found = _BY_ID.get(tid) if isinstance(tid, str) else None
    return dict(found) if found else None


def default_topic(program, grade, subject, today=None):
    """Тема по умолчанию, пока ученик и родитель ничего не выбрали. У 4 класса — первая тема текущей
    четверти; если в четверти своей темы нет — ближайшая соседней. У 3 класса темы без четвертей —
    первая тема списка, в любой день."""
    topics = topics_for(program, grade, subject)
    if topics and topics[0]["quarter"] is None:
        return topics[0]
    quarter = current_quarter(today)
    own = [t for t in topics if t["quarter"] == quarter]
    if own:
        return own[0]
    for step in (1, 2, 3):
        for neighbour in (quarter - step, quarter + step):
            near = [t for t in topics if t["quarter"] == neighbour]
            if near:
                return near[-1] if neighbour < quarter else near[0]
    return None


def kinds_for(topic_or_id):
    """Виды генератора темы — по её словарю или по id. Неизвестное — пустой кортеж."""
    topic = topic_by_id(topic_or_id) if isinstance(topic_or_id, str) else topic_or_id
    return tuple(topic.get("kinds", ())) if isinstance(topic, dict) else ()


def programs(grade=None):
    """Программы для переключателя (для класса, если он задан), по алфавиту названий."""
    return [dict(p) for p in sorted(PROGRAMS.values(), key=lambda p: p["title"])
            if grade is None or grade in p["grades"]]


def _validate():
    if len(_BY_ID) != len(TOPICS):
        raise RuntimeError("повторяется id темы программы")
    for tid, p in PROGRAMS.items():
        if p["id"] != tid or not p["title"] or not p["grades"]:
            raise RuntimeError("программа без id, названия или классов: %s" % tid)
    for t in TOPICS:
        if t["program"] not in PROGRAMS or t["grade"] not in PROGRAMS[t["program"]]["grades"]:
            raise RuntimeError("тема вне программы: %s" % t["id"])
        if t["subject"] not in SUBJECTS or not t["title"]:
            raise RuntimeError("тема с пустым или чужим полем: %s" % t["id"])
        # без четверти тема может быть только в классе, где программы не делят по четвертям (3 класс)
        if t["quarter"] not in QUARTERS and not (t["quarter"] is None and t["grade"] in NO_QUARTER_GRADES):
            raise RuntimeError("тема вне учебных четвертей: %s" % t["id"])
        if not t["id"].isascii() or not t["id"].isalnum():
            raise RuntimeError("id темы — латиница и цифры без дефисов: %s" % t["id"])
        if any(not isinstance(k, str) or not k or "-" in k for k in t["kinds"]):
            raise RuntimeError("пустой вид генератора у темы: %s" % t["id"])
        has_static = any((t["grade"], t["subject"], name) in _STATIC_TOPICS for name in t["static_topics"])
        if not t["kinds"] and not has_static:
            raise RuntimeError("у темы нет ни видов генератора, ни статических заданий: %s" % t["id"])
    # разделы литературного чтения: id и четверти корректны, у каждого банка есть раздел (тема) в учебнике
    ids, kinds = set(), set()
    for tid, quarter, kind in READING_SECTIONS:
        if tid in ids or not tid.isascii() or not tid.isalnum() or quarter not in QUARTERS:
            raise RuntimeError("ошибка в разделе литературного чтения: %s" % tid)
        if kind not in _LIT_TITLES:
            raise RuntimeError("у раздела литературного чтения нет названия: %s" % kind)
        ids.add(tid)
        kinds.add(kind)
    if set(_LIT_BANKS) - kinds:
        raise RuntimeError("банк литературного чтения без раздела в учебнике: %s" % ", ".join(sorted(set(_LIT_BANKS) - kinds)))
    for tid in ids & set(_BY_ID):
        if _BY_ID[tid]["subject"] != "reading":
            raise RuntimeError("id раздела литературного чтения занят темой другого предмета: %s" % tid)


_validate()
