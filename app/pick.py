"""Выбор следующего задания: один и тот же вопрос не идёт сразу подряд.

После ошибки тот же вопрос можно снова показать только через несколько других.
Вариант зависит только от сида, поэтому подбираем сид, пока условие не совпадёт
с недавними. Если в пуле мало вариантов, окно сжимаем, начиная с самых старых.
"""
import random
import re

WINDOW = 4
TRIES = 40


def _norm(text):
    s = str(text or "").strip().lower().replace("ё", "е").replace("−", "-")
    return re.sub(r"\s+", " ", s)


def fingerprint(variant):
    """Один и тот же вопрос с переставленными вариантами ответа — один отпечаток."""
    if isinstance(variant, str):
        return _norm(variant)
    if variant is None:
        return ""
    ident = variant.get("id")
    if ident is not None and not (variant.get("data") or {}).get("kind"):
        return "id:" + str(ident)
    data = variant.get("data") or {}
    stem = (variant.get("text") or variant.get("prompt") or "").split("\n\n")[0]
    if data.get("kind") == "choice":
        return _norm(stem) + "||" + _norm(data.get("right") or variant.get("answer"))
    if ident is not None:
        return "id:" + str(ident)
    return _norm(variant.get("text") or variant.get("prompt") or "")


def choose_seed(make_fp, avoid, lo=1, hi=10 ** 6, rng=None):
    """Сид, чей отпечаток не среди недавних. avoid — свежие отпечатки первыми."""
    rng = rng or random
    avoid = [a for a in avoid if a]
    for drop in range(len(avoid) + 1):
        blocked = set(avoid[:-drop] if drop else avoid)
        for _ in range(TRIES):
            seed = rng.randrange(lo, hi)
            try:
                fp = make_fp(seed)
            except Exception:
                continue
            if fp and fp not in blocked:
                return seed
        if not blocked:
            break
    return rng.randrange(lo, hi)
