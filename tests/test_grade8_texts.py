from app import junior
from app.content.junior_gen import KINDS
from app.content.junior_tasks import TASKS


def test_russian_hint_for_has_no_numbers_stub():
    for task in TASKS:
        if task.get("subject") != "russian":
            continue
        hint = junior.hint_for(task)
        assert "числа" not in hint.lower(), (task["id"], hint)


def test_no_second_attempt_phrase_in_hints():
    for task in TASKS:
        hint = junior.hint_for(task)
        assert "после второй попытки" not in hint.lower(), ("hint_for", task["id"], hint)
        task_hint = str(task.get("hint", ""))
        assert "после второй попытки" not in task_hint.lower(), ("task_hint", task["id"], task_hint)

    for kind, fn in KINDS.items():
        for n in range(30):
            task = fn(n)
            hint = str(task.get("hint", ""))
            assert "после второй попытки" not in hint.lower(), ("gen_hint", kind, n, hint)
            hf = junior.hint_for(task)
            assert "после второй попытки" not in hf.lower(), ("gen_hint_for", kind, n, hf)


def test_russian_tasks_show_their_own_hint_without_any_accepted_answer():
    from app import learn_aid

    for grade in range(5, 9):
        tasks = junior.tasks_for(grade, "russian")
        assert tasks
        for task in tasks:
            hint = junior.hint_for(task)
            assert hint and hint == task.get("hint"), task["id"]
            assert all(a.casefold() not in hint.casefold() for a in task["accept"]), task["id"]
            assert learn_aid.school_hint_texts(junior, task)[1] == hint, task["id"]


def test_subject_fallback_when_hint_is_missing_or_spoils_the_answer():
    task = {"subject": "russian", "accept": ["тетрадь"], "explain": "Это тетрадь."}
    fallback = junior.hint_for(task)
    assert fallback and "числа" not in fallback and "тетрадь" not in fallback.casefold()
    for hint in ("ТЕТРАДЬ", "Впиши ТЕТРАДЬ сюда."):
        assert junior.hint_for({**task, "hint": hint}) == fallback
    for subject in ("math", "geom", "phys", "chem"):
        assert junior.hint_for({**task, "subject": subject}) != fallback


def test_non_russian_hints_stay_on_subject():
    tasks = [t for t in TASKS if t["subject"] != "russian"]
    tasks.extend(make(17) for make in KINDS.values())
    for task in tasks:
        hint = junior.hint_for(task).casefold()
        for fragment in ("перечитай правило в «разобраться»", "знак или букв", "орфограмм"):
            assert fragment not in hint, task["id"]
