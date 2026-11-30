"""Реестр программ и тем начальной школы: что сейчас проходят в школе, по четвертям.

Новая программа — запись в PROGRAMS и её темы в TOPICS. id тем — латиница без дефисов
(чтобы не путать с id заданий gen-...), стабильные: на них ссылаются выбранные учеником
темы (primary_pref). В шаблоны попадает только title отсюда, никакого ввода пользователя.

Учебные четверти РФ (типичные каникулы): 1-я — 1 сен—31 окт, 2-я — 1 ноя—31 дек,
3-я — 1 янв—31 мар, 4-я — 1 апр—31 авг (май—август считаем 4-й четвертью, летом — тоже).

Литературное чтение 4 класса: раздел учебника = вид генератора = тема программы. Тема попадает
в реестр только когда банк вида уже есть (primary_lit_banks.BANKS) — иначе генератор не смог бы
собрать её задания; с появлением банка тема появляется сама.
"""
from datetime import date

from .primary_lit_banks import BANKS as _LIT_BANKS
from .primary_lit_banks import SECTION_TITLES as _LIT_TITLES

DEFAULT_PROGRAM = "school_russia"

PROGRAMS = {
    "school_russia": {
        "id": "school_russia",
        "title": "Школа России",
        "authors": {"math": "М. И. Моро", "russian": "В. П. Канакина, В. Г. Горецкий",
                    "reading": "Л. Ф. Климанова, В. Г. Горецкий"},
        "grades": (4,),
    },
}

SUBJECTS = ("math", "russian", "reading")
QUARTERS = (1, 2, 3, 4)


def _t(tid, quarter, title, kinds, subject, grade=4, program=DEFAULT_PROGRAM):
    return {"id": tid, "program": program, "grade": grade, "subject": subject, "quarter": quarter,
            "title": title, "kinds": tuple(kinds)}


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
    """Темы программы для класса (и предмета) в порядке четвертей — копии, их можно дополнять флагами."""
    return [dict(t) for t in TOPICS if t["program"] == program and t["grade"] == grade
            and (subject is None or t["subject"] == subject)]


def topic_by_id(tid):
    """Тема по id или None: неизвестный id не должен попадать в предпочтения ученика."""
    found = _BY_ID.get(tid) if isinstance(tid, str) else None
    return dict(found) if found else None


def default_topic(program, grade, subject, today=None):
    """Первая тема текущей четверти; если в четверти своей темы нет — ближайшая соседней."""
    topics = topics_for(program, grade, subject)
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
        if t["subject"] not in SUBJECTS or t["quarter"] not in QUARTERS or not t["title"]:
            raise RuntimeError("тема с пустым или чужим полем: %s" % t["id"])
        if not t["id"].isascii() or not t["id"].isalnum():
            raise RuntimeError("id темы — латиница и цифры без дефисов: %s" % t["id"])
        if not t["kinds"] or any(not isinstance(k, str) or not k or "-" in k for k in t["kinds"]):
            raise RuntimeError("у темы нет видов генератора: %s" % t["id"])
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
