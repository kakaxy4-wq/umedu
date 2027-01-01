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


def form_answer(task, form, name, norm):
    if task.get("format") != "match":
        return str(form.get(name, ""))
    options = {norm(value): value for _, value in task["pairs"]}
    chosen = []
    for i, (left, _) in enumerate(task["pairs"]):
        values = form.getlist(f"{name}_{i}")
        right = options.get(norm(values[0])) if len(values) == 1 else None
        if right is None:
            return ""
        chosen.append((left, right))
    return pair_text(chosen)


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
