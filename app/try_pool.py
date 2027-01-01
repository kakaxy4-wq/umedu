"""Набор пробных заданий для гостя (/try): какие задания уходят на страницу, как их загрузить и проверить.

Набор небольшой и фиксированный — те же задания из банков, что ученик решает в кабинете, только без рисунков, таблиц
и особых форматов ввода: число, одна буква или варианты ответа. 3–8 классы — статика primary/junior и карточки
литературного чтения, 9 класс и «10 и старше» — короткие номера ОГЭ и ЕГЭ из генераторов тренажёра (u2_onsite).

Форма страницы несёт только класс, предмет и номер задания в этом наборе: сервер принимает лишь сочетания из набора,
поэтому подменой полей нельзя добраться до других заданий. Ответ проверяет функция кабинета (primary.check,
junior.check, u2_web._check), но в журнал попытка не попадает — здесь нет ни одной записи в базу.

Сами задания с ответами в шаблон не передаются: public() отдаёт только условие, reveal() — ответ и разбор, и только
после отправки ответа.
"""
import re

from . import junior, primary, offer
from .content.primary_lit_banks import BANKS as _LIT_BANKS

POOL_SIZE = 6             # разных заданий на класс и предмет (меньше — если подходящих в банке меньше)
MAX_PROMPT = 160          # школьное задание: условие не длиннее, чтобы страница оставалась короткой
MAX_TEXT = 320            # экзаменационный номер: условие не длиннее
MAX_ANSWER = 100          # как в кабинете: ответ длиннее не принимается
_SEEDS = 40               # сколько сидов номера перебираем, чтобы найти без рисунка и таблицы
_INT = re.compile(r"-?\d+")
_NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")
# у варианта не должно быть ничего, что требует особого показа или особой проверки ответа
_SPECIAL = ("svg", "table", "code", "accept", "check", "data")

SCHOOL = {3: primary, 4: primary, 5: junior, 6: junior, 7: junior, 8: junior}
READING = "reading"

# класс → экзамены, из которых берём пробные номера; порядок — порядок вкладок на странице
EXAMS = {
    9: ("oge-math-2026", "oge-inf-2026", "oge-phys-2026"),
    10: ("ege-math-profile-2026", "ege-math-base-2026", "ege-inf-2026", "ege-phys-2026"),
}
# номера, у которых условие — текст без рисунка, таблицы, программы и особых правил ответа (см. _plain)
NUMBERS = {
    "oge-math-2026": (6, 8, 9, 10, 12, 14, 15, 16, 17),
    "oge-inf-2026": (3, 9, 10, 12, 13),
    "oge-phys-2026": (6, 7, 8, 9, 10, 11),
    "ege-math-profile-2026": (1, 2, 3, 4, 6, 7, 9, 10, 12),
    "ege-math-base-2026": (1, 4, 10, 11, 13, 15, 16, 17, 20),
    "ege-inf-2026": (5, 7, 8, 13, 14, 15, 16),
    "ege-phys-2026": (1, 2, 3, 7, 8, 11, 12, 13, 16),
}

_pools = {}


def _plain_school(task):
    """Школьное задание без рисунка, таблицы истинности и особых форматов: целое число, одна буква или варианты
    ответа; условие короткое. « / » внутри условия без кнопок — строки стихов, им нужен особый показ."""
    if task.get("format") or task.get("figure") or task.get("truth_rows"):
        return False
    prompt = task["prompt"]
    if len(prompt) > MAX_PROMPT or (" / " in prompt and not task["choices"]):
        return False
    if task["choices"]:
        return True
    accept = task["accept"]
    return all(_INT.fullmatch(a) for a in accept) or all(len(a) == 1 for a in accept)


def _plain(variant):
    """Номер экзамена с коротким числовым ответом, без рисунка, таблицы, программы и особых правил проверки."""
    if any(variant.get(key) for key in _SPECIAL):
        return False
    return bool(_NUMBER.fullmatch(str(variant["answer"]).strip())) and len(variant["text"]) <= MAX_TEXT


def _kind(grade, subject):
    """"exam", "school" или None — если такого класса или предмета в наборе нет."""
    if grade in EXAMS and subject in EXAMS[grade]:
        return "exam"
    mod = SCHOOL.get(grade)
    if mod and subject in {s["id"] for s in mod.subjects_for(grade)}:
        return "school"
    return None


def _school_pool(grade, subject):
    mod = SCHOOL[grade]
    ids = [t["id"] for t in mod.tasks_for(grade, subject)]
    if subject == READING:                 # у литературного чтения статики нет — только карточки генератора-банка
        ids = ["gen-%s-%d" % (kind, i) for kind in _LIT_BANKS for i in range(len(_LIT_BANKS[kind]))]
    out = []
    for task_id in ids:
        task = mod.get_task(task_id)
        if task and _plain_school(task):
            out.append({"kind": "school", "grade": grade, "subject": subject, "id": task_id})
            if len(out) == POOL_SIZE:
                break
    return out


def _u2():
    """u2_web импортирует общие функции из main — грузим main первым, чтобы не было цикла при импорте offer/try_pool."""
    from . import main  # noqa: F401
    from . import u2_web
    return u2_web


def _exam_pool(grade, exam_id):
    from . import u2_onsite
    u2_web = _u2()
    from .content import onsite_extra
    out = []
    for num in NUMBERS.get(exam_id, ()):
        if u2_onsite.mode_of(exam_id, num) != "gen" or onsite_extra.is_practice(exam_id, num):
            continue
        for seed in range(1, _SEEDS + 1):
            if _plain(u2_web._variant(exam_id, num, seed)):
                out.append({"kind": "exam", "grade": grade, "subject": exam_id, "exam_id": exam_id,
                            "num": num, "seed": seed})
                break
        if len(out) == POOL_SIZE:
            break
    return out


def pool(grade, subject):
    """Пробные задания класса и предмета — список; пусто, если такого сочетания в наборе нет."""
    kind = _kind(grade, subject)
    if kind is None:
        return []
    if (grade, subject) not in _pools:
        _pools[grade, subject] = _exam_pool(grade, subject) if kind == "exam" else _school_pool(grade, subject)
    return _pools[grade, subject]


def subjects(grade):
    """[{id, title}] — предметы класса, по которым есть пробные задания; у 9 класса и «10 и старше» это экзамены."""
    if grade in EXAMS:
        titled = {e["id"]: e["subject"] for e in offer.catalog()}
        candidates = [{"id": e, "title": titled.get(e, e)} for e in EXAMS[grade]]
    else:
        mod = SCHOOL.get(grade)
        candidates = [{"id": s["id"], "title": s["title"]} for s in mod.subjects_for(grade)] if mod else []
    return [s for s in candidates if pool(grade, s["id"])]


def _load(item):
    """Задание из банка тем же путём, что в кабинете: primary/junior.get_task или вариант тренажёра по сиду."""
    if item["kind"] == "school":
        return SCHOOL[item["grade"]].get_task(item["id"])
    return _u2()._variant(item["exam_id"], item["num"], item["seed"])


def check(item, given):
    """Верен ли ответ — функцией проверки кабинета. Ничего не пишет в базу."""
    task = _load(item)
    if not task:
        return False
    if item["kind"] == "school":
        return bool(SCHOOL[item["grade"]].check(task, given))
    return bool(_u2()._check(item["exam_id"], task, given))


def public(item):
    """Что можно показать до ответа: условие без ответа и разбора (из задания берутся только безопасные поля)."""
    task = _load(item)
    if not task:
        return None
    if item["kind"] == "school":
        data = SCHOOL[item["grade"]].public(task)
        for hidden in ("id", "grade", "subject", "hint"):
            data.pop(hidden, None)
        heading = data.pop("prompt")
        data.update(heading=heading, lines=heading.split(" / "), paragraphs=[], label="", points=None)
        return data
    from . import oge_drill
    u2_web = _u2()
    info = u2_web._task_info(u2_web.em.load(item["exam_id"]), item["num"])
    return {"topic": info["title"], "heading": "%s · %s" % (info["label"], info["title"]), "lines": [],
            "paragraphs": oge_drill.rich(task["text"]), "choices": [], "numeric": False, "letter": False,
            "label": info["label"], "points": info["points"]}


def reveal(item, given):
    """Что показать после ответа: верно ли, правильный ответ и разбор — как в кабинете."""
    task = _load(item)
    ok = check(item, given)
    if item["kind"] == "school":
        return {"ok": ok, "given": given, "answer": task["accept"][0], "explain": [task["explain"]], "steps": []}
    from . import oge_drill
    steps = _u2()._steps_view(task) or [oge_drill.rich(task["explain"])]
    return {"ok": ok, "given": given, "answer": task["answer"], "explain": [], "steps": steps}
