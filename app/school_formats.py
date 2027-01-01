"""Поля формы, доступные ученику, и проверка банка школьных форматов."""

import random

from .figure_safe import figure_ok


def pair_text(pairs):
    return "; ".join(f"{left} → {right}" for left, right in pairs)


def public(task):
    fmt = task.get("format")
    fields = {"format": fmt} if fmt else {}
    if fmt == "match":
        left, right = zip(*task["pairs"])
        options = sorted(right)
        random.Random(task["id"]).shuffle(options)
        fields.update(left=left, options=options)
    if task.get("figure") and figure_ok(task["figure"]):
        fields["figure"] = task["figure"]
    return fields


def _pair_feedback(task, selected):
    return [{"left": left, "selected": value, "wrong": value != right}
            for (left, right), value in zip(task["pairs"], selected, strict=True)]


def form_response(task, form, name, norm):
    if task.get("format") != "match":
        return str(form.get(name, "")), []
    options = {norm(value): value for _, value in task["pairs"]}
    selected = []
    for i in range(len(task["pairs"])):
        values = form.getlist(f"{name}_{i}")
        selected.append(options.get(norm(values[0])) if len(values) == 1 else None)
    rows = _pair_feedback(task, selected)
    answer = pair_text((row["left"], row["selected"]) for row in rows) if all(selected) else ""
    return answer, rows


def saved_pair_feedback(task, answer):
    """В журнале хранится текст пар. Восстанавливаем выбор только из полной записи."""
    choices = {right for _, right in task["pairs"]}
    parts = answer.split("; ")
    if len(parts) != len(task["pairs"]):
        return []
    selected = []
    for (left, _), part in zip(task["pairs"], parts):
        label, sep, value = part.partition(" → ")
        if not sep or label != left or value not in choices:
            return []
        selected.append(value)
    return _pair_feedback(task, selected)


def validate(task, norm):
    fmt = task.get("format")
    if fmt is None:
        return
    if fmt == "match":
        pairs = task.get("pairs", ())
        if (3 <= len(pairs) <= 5 and not task["choices"]
                and all(len(row) == 2 for row in pairs)
                and all(len({norm(v) for v in column if norm(v)}) == len(pairs) for column in zip(*pairs))
                and task["accept"] == [pair_text(pairs)]
                and public(task)["options"] != [right for _, right in pairs]):
            return
    elif fmt == "odd":
        if len(task["choices"]) == 4 and len(task["accept"]) == 1 and task["accept"][0] in task["choices"]:
            return
    elif fmt == "picture" and figure_ok(task.get("figure")):
        return
    raise RuntimeError("Ошибка в формате задания: " + task["id"])
