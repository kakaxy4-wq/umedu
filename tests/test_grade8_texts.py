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
