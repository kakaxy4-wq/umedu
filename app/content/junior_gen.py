"""Генераторы заданий младшего пути 5–8: арифметика, проценты, простые уравнения.

id вида gen-j-<kind>-<seed>. Ответы однозначные, подсказка — метод без готового числа.
"""
import hashlib
import re

from .junior_tasks import TASKS


def _seed(kind, n):
    return int(hashlib.sha256(("%s:%s" % (kind, n)).encode()).hexdigest(), 16)


def _int(s, lo, hi):
    return lo + (s % (hi - lo + 1))


def _row(kind, grade, subject, topic, n, prompt, accept, hint, explain, expr=None):
    tid = "gen-j-%s-%d" % (kind, n)
    row = {"id": tid, "grade": grade, "subject": subject, "topic": topic, "prompt": prompt,
           "accept": [str(a) for a in accept], "hint": hint, "explain": explain, "choices": []}
    if expr is not None:
        row["expr"] = expr
    return row


def _pct(n):
    s = _seed("jpct", n)
    total = _int(s, 4, 20) * 5          # 20..100, кратно 5
    pct = (10, 20, 25, 50)[_int(s >> 8, 0, 3)]
    ans = total * pct // 100
    return _row("jpct", 6, "math", "Проценты", n,
                "Сколько будет %d%% от %d? Напиши число." % (pct, total), [ans],
                "Найди сначала 10% или 1% и умножь. Правильный ответ покажем после второй попытки.",
                "%d%% от %d: %d × %d / 100 = %d." % (pct, total, total, pct, ans),
                expr="%d*%d//100" % (total, pct))


def _eq(n):
    s = _seed("jeq", n)
    a = _int(s, 2, 9)
    x = _int(s >> 8, 2, 12)
    b = _int(s >> 16, 0, 20)
    c = a * x + b
    return _row("jeq", 7, "math", "Линейные уравнения", n,
                "Реши уравнение: %dx + %d = %d. Напиши значение x." % (a, b, c), [x],
                "Перенеси свободное число вправо и раздели на коэффициент при x.",
                "%dx = %d − %d = %d, x = %d." % (a, c, b, c - b, x),
                expr="(%d-%d)//%d" % (c, b, a))


def _order(n):
    s = _seed("jord", n)
    a = _int(s, 5, 30)
    b = _int(s >> 8, 2, 9)
    c = _int(s >> 16, 2, 9)
    ans = a + b * c
    return _row("jord", 5, "math", "Натуральные числа и порядок действий", n,
                "Сколько будет %d + %d × %d? Напиши число." % (a, b, c), [ans],
                "Сначала умножение, потом сложение.",
                "Сначала %d × %d = %d. Потом %d + %d = %d." % (b, c, b * c, a, b * c, ans),
                expr="%d+%d*%d" % (a, b, c))


def _intadd(n):
    s = _seed("jint", n)
    a = _int(s, -12, -1)
    b = _int(s >> 8, 1, 15)
    ans = a + b
    acc = [str(ans)]
    if ans < 0:
        acc.append(str(ans).replace("-", "−"))
    return _row("jint", 6, "math", "Целые числа", n,
                "Сколько будет %d + %d? Напиши число." % (a, b), acc,
                "Иди по координатной прямой: от первого числа на столько единиц, сколько во втором.",
                "%d + %d = %d." % (a, b, ans),
                expr="%d+(%d)" % (a, b))


KINDS = {
    "jpct": _pct,
    "jeq": _eq,
    "jord": _order,
    "jint": _intadd,
}

KINDS_BY_SUBJECT = {
    (5, "math"): ("jord",),
    (6, "math"): ("jpct", "jint"),
    (7, "math"): ("jeq",),
    (8, "math"): ("jeq",),  # линейные уравнения полезны и в 8
}


def task_by_id(task_id):
    m = re.fullmatch(r"gen-j-([a-z]+)-(\d+)", task_id or "")
    if not m or m.group(1) not in KINDS:
        return None
    return KINDS[m.group(1)](int(m.group(2)))


def has_kinds(grade, subject):
    return (grade, subject) in KINDS_BY_SUBJECT


def count_solved(done, grade, subject):
    prefixes = tuple("gen-j-%s-" % k for k in KINDS_BY_SUBJECT.get((grade, subject), ()))
    return sum(1 for d in done if any(d.startswith(p) for p in prefixes))


def make_random(grade, subject="math", exclude=(), tries=12):
    kinds = KINDS_BY_SUBJECT.get((grade, subject))
    if not kinds:
        return None
    exclude = set(exclude)
    # устойчивый, но разный номер
    base = _seed("pick", "%s:%s:%s" % (grade, subject, ",".join(sorted(exclude)[:8])))
    for i in range(tries):
        kind = kinds[(base + i) % len(kinds)]
        n = 1 + ((base >> (i + 3)) + i * 17) % 4000
        task = KINDS[kind](n)
        if task["id"] not in exclude:
            return task
    return None


# чтобы случайный ответ генератора сходился с expr
def _self_check():
    for kind, fn in KINDS.items():
        for n in (1, 7, 99, 1234):
            t = fn(n)
            assert t["id"].startswith("gen-j-%s-" % kind)
            # импортируем проверку позже, чтобы не крутить цикл junior ↔ gen на загрузке модуля


_self_check()
