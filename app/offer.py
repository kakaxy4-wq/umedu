"""Какие классы и предметы реально есть на сайте — собрано из кода, а не вписано руками.

Одни данные для лендинга («Как это устроено»), страницы пробного задания (/try) и тестов. Начальная школа —
primary.subjects_for (литературное чтение только у 4 класса), 5–8 классы — junior.subjects_for (геометрия, физика,
химия и информатика там, где есть их задания), экзамены — каталог /u2/start (u2_web._catalog): предметы, по которым
задания проверяются на сайте, и те, что помечены «скоро». Так тексты не расходятся с кабинетом.
"""
from . import junior, perevod, primary, students

# класс → экзамен. 10 — это «10 и старше»: в списке классов 10 и 11 идут вместе, и одиннадцатиклассник выбирает его
EXAM_GRADES = {9: "ОГЭ", 10: "ЕГЭ"}
SENIOR_NOTE = "«10 и старше» — это 10 и 11 классы вместе: там готовятся к ЕГЭ"


def join_ru(items):
    """«математика, русский язык и окружающий мир»; один предмет — как есть."""
    items = [str(i) for i in items]
    return items[0] if len(items) < 2 else ", ".join(items[:-1]) + " и " + items[-1]


def catalog():
    """Каталог экзаменов /u2/start. main грузим первым: u2_web импортирует из него общие функции."""
    from . import main  # noqa: F401
    from . import u2_web
    return u2_web._catalog()


def school_subjects(grade):
    """Школьные предметы класса строчными («математика»); у 9 класса и старше — пусто, там экзамены."""
    mod = primary if grade in students.PRIMARY_GRADE_NUMS else junior if grade in students.JUNIOR_GRADE_NUMS else None
    return [s["title"].lower() for s in mod.subjects_for(grade)] if mod else []


def exam_subjects(exam):
    """(предметы, где задания проверяются на сайте; те, что «скоро») — строчными, как в каталоге /u2/start."""
    ready, soon = [], []
    for e in catalog():
        if e["exam"] != exam:
            continue
        (ready if e["ready"] else soon).append(e["subject"].lower())
    # «математика · база» и «математика · профиль» — один предмет с двумя уровнями
    merged, levels = [], {}
    for subject in ready:
        name, _, level = subject.partition(" · ")
        if level:
            levels.setdefault(name, []).append(level)
            if name not in merged:
                merged.append(name)
        else:
            merged.append(subject)
    return [m + " (" + " и ".join(levels[m]) + ")" if m in levels else m for m in merged], soon


def transfer_exams():
    """Готовые переводные экзамены каталога: [(«в 8 класс», «математика»)], в порядке каталога."""
    return [(e["exam"][len("Переводной"):].strip().lower(), e["subject"].lower()) for e in catalog()
            if e["ready"] and e["exam"].startswith("Переводной в")]


def by_grades():
    """По строке на класс из списка регистрации (students.signup_grades): что там есть — школьные предметы или экзамен.

    {"grade", "title", "exam", "subjects", "soon", "text"} — text готовой фразой для страницы («ОГЭ: …; литература — скоро»).
    """
    rows = []
    for grade, title in students.signup_grades().items():
        exam = EXAM_GRADES.get(grade)
        if exam:
            ready, soon = exam_subjects(exam)
            text = exam + ": " + join_ru(ready) + ("; " + join_ru(soon) + " — скоро" if soon else "")
            rows.append({"grade": grade, "title": title, "exam": exam, "subjects": ready, "soon": soon, "text": text})
            continue
        subjects = school_subjects(grade)
        # восьмикласснику на младшем пути школьный план связан с переводным в 9 класс (app/perevod.py)
        if grade == perevod.LINK_GRADE and any(e["id"] == perevod.EXAM_ID and e["ready"] for e in catalog()):
            subjects = subjects + ["переводной в 9 класс"]
        rows.append({"grade": grade, "title": title, "exam": None, "subjects": subjects, "soon": [], "text": join_ru(subjects)})
    return rows


def landing_rows():
    """Строки для лендинга: классы с одним и тем же набором школьных предметов — одной строкой («5–7 классы»)."""
    out = []
    for row in by_grades():
        prev = out[-1] if out else None
        if prev and prev["exam"] is None and row["exam"] is None and prev["subjects"] == row["subjects"]:
            prev["grades"].append(row["grade"])
            prev["title"] = "%d–%d классы" % (prev["grades"][0], row["grade"])
        else:
            out.append({**row, "grades": [row["grade"]]})
    return out


def transfer_line():
    """«Переводные экзамены (математика): в 8 класс и в 9 класс» — или пусто, если готовых переводных нет."""
    exams = transfer_exams()
    if not exams:
        return ""
    return "Переводные экзамены (%s): %s" % (join_ru(sorted({s.partition(" · ")[0] for _, s in exams})),
                                             join_ru([g for g, _ in exams]))
