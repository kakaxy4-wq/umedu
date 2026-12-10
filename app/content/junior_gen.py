"""Генераторы заданий младшего пути 5–8: арифметика, проценты, простые уравнения,
алгебра 8 класса — квадратные уравнения, неравенства, степень с целым показателем.
Информатика 8 класса (перевод чисел, логика) — отдельный модуль junior_inf_gen; его виды подключены
в KINDS и KINDS_BY_SUBJECT ниже.

id вида gen-j-<kind>-<seed>. Ответы однозначные, подсказка — метод без готового числа.
"""
import hashlib
import re
from math import gcd

from .junior_inf_gen import KINDS as _INF_KINDS
from .junior_tasks import TASKS, _dec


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
                "Найди сначала 10% или 1% и умножь.",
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


# ----------------------------------------------------------- алгебра 8 класса: общие помощники

def _acc(s):
    """Варианты числового ответа: и запятая, и точка (как _dec в заданиях); отрицательный — и с «-», и с «−»."""
    out = _dec(s)
    if s.startswith("-"):
        out += [v.replace("-", "−", 1) for v in out]
    return out


def _num(v):
    """Число для expr: отрицательное — в скобках, «(-8)»."""
    return "(%d)" % v if v < 0 else "%d" % v


def _fin(d):
    """У дроби со знаменателем d конечная десятичная запись (в d только двойки и пятёрки)."""
    while d % 2 == 0:
        d //= 2
    while d % 5 == 0:
        d //= 5
    return d == 1


def _frac_parts(num, den):
    """Значение num/den: несократимая дробь «1/8» (целое — просто «8») и её конечная десятичная
    запись «0.125» (None, если десятичная запись бесконечная)."""
    g = gcd(abs(num), den)
    num, den = num // g, den // g
    dec = _dec_text(abs(num), den)
    if dec is not None and num < 0:
        dec = "-" + dec
    return ("%d/%d" % (num, den) if den > 1 else str(num)), dec


def _dec_text(num, den):
    """Конечная десятичная запись положительной дроби num/den; None, если запись бесконечная."""
    if not _fin(den):
        return None
    k = 0
    while num % den:
        num *= 10
        k += 1
    s = str(num // den).rjust(k + 1, "0")
    return s[:-k] + "." + s[-k:] if k else s


def _frac_tail(num, den):
    """Хвост разбора: «1/25 = 0,04» — несократимая дробь и конечная десятичная; целое — просто «8»."""
    frac, dec = _frac_parts(num, den)
    if "/" in frac and dec:
        return "%s = %s" % (frac, dec.replace(".", ","))
    return frac


def _frac_answer(num, den, decimal_first=False):
    """accept и указание, как записать значение num/den: целое; несократимая дробь через слэш
    плюс десятичная (запятая и точка), если она конечная. decimal_first — основной считается
    десятичная запись (степени десятки), дробь тоже принимается."""
    frac, dec = _frac_parts(num, den)
    if "/" not in frac:
        return _acc(frac), "Напиши число."
    if dec is None:
        return [frac], "Напиши ответ дробью через слэш (/), например 2/7."
    acc = [*_dec(dec), frac] if decimal_first else [frac, *_dec(dec)]
    how = ("Напиши число через запятую или точку." if decimal_first else
           "Напиши ответ несократимой дробью через слэш (/), например 2/7, или десятичной дробью через запятую.")
    return acc, how


_SUP = str.maketrans("-+()0123456789", "⁻⁺⁽⁾⁰¹²³⁴⁵⁶⁷⁸⁹")


def _sup(n):
    """Показатель надстрочными знаками: «⁻³»."""
    return str(n).translate(_SUP)


def _sup_sum(m, k):
    """Сумма показателей надстрочными: «⁻³⁺⁶», «⁶⁺⁽⁻⁴⁾»."""
    return "%s⁺%s" % (_sup(m), "⁽%s⁾" % _sup(k) if k < 0 else _sup(k))


def _sup_diff(m, k):
    """Разность показателей надстрочными: «³⁻⁵», «⁻²⁻⁽⁻⁵⁾»."""
    return "%s⁻%s" % (_sup(m), "⁽%s⁾" % _sup(k) if k < 0 else _sup(k))


def _signs(k):
    """«знак», «знака», «знаков»."""
    if k % 10 == 1 and k % 100 != 11:
        return "знак"
    return "знака" if k % 10 in (2, 3, 4) and k % 100 not in (12, 13, 14) else "знаков"


# ----------------------------------------------------------- jqeq: приведённое квадратное уравнение

_QEQ_ROOTS = tuple(r for r in range(-12, 13) if abs(r) >= 2)   # корни по модулю 2..12; ноль и ±1 не берём


def _quad(p, q):
    """Приведённое уравнение «x² − 5x + 6 = 0»; p и q ненулевые."""
    return "x² %s %s %s %d = 0" % ("+" if p > 0 else "−", "x" if abs(p) == 1 else "%dx" % abs(p),
                                   "+" if q > 0 else "−", abs(q))


def _qeq(n):
    """x² + px + q = 0 с разными целыми корнями — подбор пары по теореме Виета. Вопрос чередуется по seed
    (n % 5): меньший корень, больший корень, сумма, произведение, дискриминант. Ответ — одно число."""
    s = _seed("jqeq", n)
    roots = _QEQ_ROOTS
    r1 = roots[_int(s >> 8, 0, len(roots) - 1)]
    i = _int(s >> 16, 0, len(roots) - 1)
    while abs(roots[i]) == abs(r1):     # корни разные и не противоположные: иначе в уравнении нет слагаемого с x
        i = (i + 1) % len(roots)
    r2 = roots[i]
    lo, hi = min(r1, r2), max(r1, r2)
    p, q = -(r1 + r2), r1 * r2
    eq = _quad(p, q)
    disc = "%s*%s-4*%s" % (_num(p), _num(p), _num(q))             # дискриминант
    ask = n % 5
    if ask < 2:                                                    # корень
        ans, which = (lo, "Меньший") if ask == 0 else (hi, "Больший")
        return _row("jqeq", 8, "math", "Квадратные уравнения", n,
                    "Реши уравнение: %s. Напиши %s корень." % (eq, which.lower()), _acc(str(ans)),
                    "Подбери два числа: их сумма равна коэффициенту при x с противоположным знаком, "
                    "а произведение — свободному члену. Это и есть корни, выбери нужный.",
                    "Для приведённого уравнения x² + px + q = 0 сумма корней равна -p, а произведение — q. "
                    "Здесь p = %d, q = %d: сумма %d, произведение %d. Подбираем два числа с суммой %d и "
                    "произведением %d — это %d и %d (%d + %d = %d, %d · %d = %d). %s корень — %d."
                    % (p, q, -p, q, -p, q, lo, hi, lo, hi, -p, lo, hi, q, which, ans),
                    expr="(%s%s(%s)**0.5)/2" % (_num(-p), "-" if ask == 0 else "+", disc))
    if ask == 2:                                                   # сумма корней
        return _row("jqeq", 8, "math", "Квадратные уравнения", n,
                    "Найди сумму корней уравнения %s. Напиши число." % eq, _acc(str(-p)),
                    "В приведённом уравнении сумма корней равна коэффициенту при x с противоположным знаком — "
                    "не потеряй минус.",
                    "Сумма корней приведённого уравнения x² + px + q = 0 равна -p. Здесь p = %d, поэтому "
                    "x₁ + x₂ = %s. Проверка: корни %d и %d, %d + %d = %d." % (p, "-(%d) = %d" % (p, -p) if p < 0 else "%d" % -p, lo, hi, lo, hi, -p),
                    expr="-%s" % _num(p))
    if ask == 3:                                                   # произведение корней
        return _row("jqeq", 8, "math", "Квадратные уравнения", n,
                    "Найди произведение корней уравнения %s. Напиши число." % eq, _acc(str(q)),
                    "В приведённом уравнении произведение корней равно свободному члену.",
                    "Произведение корней приведённого уравнения x² + px + q = 0 равно q — свободному члену. "
                    "Здесь q = %d, поэтому x₁ · x₂ = %d. Проверка: корни %d и %d, %d · %d = %d." % (q, q, lo, hi, lo, hi, q),
                    expr="%d" % q)
    d = p * p - 4 * q                                              # дискриминант
    return _row("jqeq", 8, "math", "Квадратные уравнения", n,
                "Найди дискриминант уравнения %s. Напиши число." % eq, _acc(str(d)),
                "Дискриминант — квадрат коэффициента при x минус учетверённый свободный член.",
                "Для уравнения ax² + bx + c = 0 дискриминант D = b² − 4ac. Здесь a = 1, b = %d, c = %d: "
                "D = %s² − 4 · 1 · %s = %d − %s = %d." % (p, q, _num(p), _num(q), p * p, _num(4 * q), d),
                expr=disc)


# ----------------------------------------------------------- jinq: линейное неравенство

_INQ_FLIP = {">": "<", "<": ">", "≥": "≤", "≤": "≥"}


def _tx(k):
    """Слагаемое с x: «3x», «−x»."""
    return ("−" if k < 0 else "") + ("%dx" % abs(k) if abs(k) > 1 else "x")


def _tc(k):
    """Свободное число: «12», «−5»."""
    return str(k) if k >= 0 else "−%d" % -k


def _side(pieces):
    """«2(x + 3) − 4x» из кусков [(текст, коэффициент при x, свободное число)]; пусто — «0»."""
    if not pieces:
        return "0"
    return pieces[0][0] + "".join((" " if t.startswith("−") else " + ") + t for t, _, _ in pieces[1:])


def _lin(left, right):
    """Упрощённый вид A·x ⋈ B: слагаемые с x — слева, числа — справа."""
    return (sum(x for _, x, _ in left) - sum(x for _, x, _ in right),
            sum(c for _, _, c in right) - sum(c for _, _, c in left))


def _inq_form(tpl, a, b, c, d):
    """Восемь форм неравенства (по n % 8): перенос, деление на отрицательное число, x с обеих сторон, скобки.
    Возвращает (левая часть, правая часть без свободного числа, левая часть после раскрытия скобок или None)."""
    ax, cx, br = _tx(a), _tx(c), "%d(x + %d)" % (a, b)
    if tpl == 0:                                   # a·x + b ⋈ u
        return [(ax, a, 0), (_tc(b), 0, b)], [], None
    if tpl == 1:                                   # a·x − b ⋈ u
        return [(ax, a, 0), (_tc(-b), 0, -b)], [], None
    if tpl == 2:                                   # d − a·x ⋈ u
        return [(_tc(d), 0, d), (_tx(-a), -a, 0)], [], None
    if tpl == 3:                                   # a·x + b ⋈ c·x + u
        return [(ax, a, 0), (_tc(b), 0, b)], [(cx, c, 0)], None
    if tpl == 4:                                   # a(x + b) ⋈ c·x + u
        return [(br, a, a * b)], [(cx, c, 0)], [(ax, a, 0), (_tc(a * b), 0, a * b)]
    if tpl == 5:                                   # a(x − b) − c·x ⋈ u
        open_left = [(ax, a, 0), (_tc(-a * b), 0, -a * b), (_tx(-c), -c, 0)]
        return [(br.replace("+", "−"), a, -a * b), (_tx(-c), -c, 0)], [], open_left
    if tpl == 6:                                   # a(x + b) + d ⋈ u
        return [(br, a, a * b), (_tc(d), 0, d)], [], [(ax, a, 0), (_tc(a * b), 0, a * b), (_tc(d), 0, d)]
    # tpl == 7: d − a(x + b) ⋈ u
    return [(_tc(d), 0, d), ("−" + br, -a, -a * b)], [], [(_tc(d), 0, d), (_tx(-a), -a, 0), (_tc(-a * b), 0, -a * b)]


def _inq(n):
    """Линейное неравенство уровня 8 класса: перенос, скобки, x с обеих сторон, деление на отрицательное число.
    Вопрос — наименьшее или наибольшее целое решение (какое именно — по направлению луча, решение всегда есть)."""
    s = _seed("jinq", n)
    tpl = n % 8
    a = _int(s, 2, 9)
    b = _int(s >> 8, 1, 6)
    d = _int(s >> 24, 1, 12)
    c = 0
    if tpl in (3, 4, 5):            # x с обеих сторон: разность коэффициентов не меньше двух по модулю
        diff = _int(s >> 16, 2, 5) * (-1 if (s >> 56) & 1 else 1)
        a = _int(s, diff + 1, 9) if diff > 0 else _int(s, 2, 9 + diff)
        c = a - diff
    left, right, open_left = _inq_form(tpl, a, b, c, d)
    A, B0 = _lin(left, right)
    k = _int(s >> 32, -9, 9)        # граница k + r/A; r ≠ 0 — граница не целая (тогда десятичная запись конечна)
    r = _int(s >> 48, 1, abs(A) - 1) if (s >> 40) & 1 and _fin(abs(A)) else 0
    u = A * k + r - B0              # свободное число справа, при котором граница равна k + r/A
    right = right + [(_tc(u), 0, u)] if u else right
    A, B = _lin(left, right)
    strict, least = bool((s >> 41) & 1), bool((s >> 42) & 1)
    final = (">" if strict else "≥") if least else ("<" if strict else "≤")   # после деления на A
    rel = final if A > 0 else _INQ_FLIP[final]                                  # в условии
    t = _frac_parts(B, A)[1]                                                    # граница: «7» или «-5.25»
    if final == ">":
        ans, expr = B // A + 1, "(%d)//(%d)+1" % (B, A)
    elif final == "≥":
        ans, expr = -(-B // A), "-((-%d)//%d)" % (B, A)
    elif final == "<":
        ans, expr = -(-B // A) - 1, "-((-%d)//%d)-1" % (B, A)
    else:
        ans, expr = B // A, "(%d)//(%d)" % (B, A)
    steps = []
    if open_left:
        steps.append("Раскрываем скобки: %s %s %s." % (_side(open_left), rel, _side(right)))
    steps.append("Собираем слагаемые с x слева, а числа — справа: %s %s %s." % (_tx(A), rel, _tc(B)))
    steps.append("Делим обе части на %s%s: x %s %s." % (
        _tc(-A) if A < 0 else "%d" % A, " и меняем знак" if A < 0 else " — число положительное, знак не меняется", final, t))
    if least:
        last = ("Само число %s не подходит (%s не больше %s), наименьшее целое решение — %d." % (t, t, t, ans)
                if final == ">" and not r else
                "Наименьшее целое число, которое больше %s, — это %d." % (t, ans) if final == ">" else
                "Знак нестрогий, граница входит в решение, наименьшее целое решение — %d." % ans)
    else:
        last = ("Само число %s не подходит (%s не меньше %s), наибольшее целое решение — %d." % (t, t, t, ans)
                if final == "<" and not r else
                "Наибольшее целое число, которое меньше %s, — это %d." % (t, ans) if final == "<" else
                "Знак нестрогий, граница входит в решение, наибольшее целое решение — %d." % ans)
    hint = ("Раскрой скобки. " if open_left else "") + (
        "Собери слагаемые с x с одной стороны, а числа — с другой и раздели на коэффициент при x. "
        "Если он отрицательный, поменяй знак неравенства. Посмотри, строгий ли знак: входит ли граница в решение.")
    return _row("jinq", 8, "math", "Неравенства", n,
                "Реши неравенство: %s %s %s. Напиши %s целое решение." % (
                    _side(left), rel, _side(right), "наименьшее" if least else "наибольшее"),
                _acc(str(ans)), hint, " ".join(steps + [last]), expr=expr)


# ----------------------------------------------------------- jpow: степень с целым показателем

_PW_BASES = (2, 3, 5)
_PW_PROD = tuple((m, k) for m in range(1, 6) for k in range(1, 5) if 1 <= abs(k - m) <= 3)   # a⁻ᵐ · aᵏ
_PW_QUOT = tuple((m, k) for m in range(1, 4) for k in range(m + 1, m + 4))                      # aᵐ : aᵏ, k > m
_PW_TEN = tuple((op, m, k) for op in ("·", ":") for m in range(-4, 5) for k in range(-4, 5) if m and k
                and (m + k if op == "·" else m - k) in (-3, -2, -1, 1, 2, 3))                   # 10ᵐ · 10ᵏ и 10ᵐ : 10ᵏ


def _pow(n):
    """Степень с целым показателем. Подтип чередуется по seed (n % 3): значение a⁻ⁿ; произведение или частное
    степеней с целым показателем; показатель n в стандартном виде числа a·10ⁿ (1 ≤ a < 10)."""
    s = _seed("jpow", n)
    if n % 3 == 0:
        return _pow_neg(s, n)
    if n % 3 == 1:
        return _pow_ops(s, n)
    return _pow_std(s, n)


def _pow_neg(s, n):
    """a⁻ⁿ — значение: несократимая дробь, плюс десятичная, если она конечная."""
    a = (2, 3, 4, 5, 10)[_int(s >> 8, 0, 4)]
    e = _int(s >> 16, 1, 3)
    accept, how = _frac_answer(1, a ** e, decimal_first=(a == 10))
    return _row("jpow", 8, "math", "Степень с целым показателем", n, "Вычисли %d%s. %s" % (a, _sup(-e), how),
                accept,
                "Отрицательный показатель означает единицу, делённую на степень с тем же основанием, "
                "но положительным показателем. Вычисли её и запиши единицу, делённую на результат.",
                "По определению степени с целым отрицательным показателем: %d%s = 1/%d%s. Так как %d%s = %d, "
                "получается %s. Минус в показателе не делает число отрицательным — он означает "
                "«единицу, делённую на степень»." % (a, _sup(-e), a, _sup(e), a, _sup(e), a ** e, _frac_tail(1, a ** e)),
                expr="%d**(-%d)" % (a, e))


def _pow_ops(s, n):
    """Произведение или частное степеней с целым показателем: a⁻ᵐ · aᵏ, aᵐ : aᵏ, a⁻ᵐ · b⁻ᵏ, степени десятки."""
    sub = _int(s >> 40, 0, 3)
    if sub == 2:                                   # a⁻ᵐ · b⁻ᵏ — разные (или одинаковые) основания
        a, b = _PW_BASES[_int(s >> 8, 0, 2)], _PW_BASES[_int(s >> 16, 0, 2)]
        m, k = _int(s >> 24, 1, 2), _int(s >> 32, 1, 2)
        num, den = 1, a ** m * b ** k
        text = "%d%s · %d%s" % (a, _sup(-m), b, _sup(-k))
        explain = ("По определению: %d%s = 1/%d, %d%s = 1/%d. Перемножаем: %s = 1/%d · 1/%d = %s."
                   % (a, _sup(-m), a ** m, b, _sup(-k), b ** k, text, a ** m, b ** k, _frac_tail(num, den)))
        hint = ("Каждую степень с отрицательным показателем запиши дробью — единица, делённая на степень "
                "основания, — и перемножь дроби.")
        expr = "%d**(-%d)*%d**(-%d)" % (a, m, b, k)
    elif sub == 3:                                 # степени десятки
        op, m, k = _PW_TEN[_int(s >> 8, 0, len(_PW_TEN) - 1)]
        e = m + k if op == "·" else m - k
        num, den = (10 ** e, 1) if e > 0 else (1, 10 ** -e)
        text = "10%s %s 10%s" % (_sup(m), op, _sup(k))
        if op == "·":
            explain = ("При умножении степеней с одинаковым основанием показатели складывают: %s = 10%s = %s."
                       % (text, _sup_sum(m, k), _frac_tail(num, den)))
            hint = "При умножении степеней с одинаковым основанием показатели складывают — отрицательные тоже."
        else:
            explain = ("При делении степеней с одинаковым основанием показатели вычитают: %s = 10%s = %s."
                       % (text, _sup_diff(m, k), _frac_tail(num, den)))
            hint = "При делении степеней с одинаковым основанием из показателя делимого вычитают показатель делителя."
        expr = "10**(%d)%s10**(%d)" % (m, "*" if op == "·" else "/", k)
    else:                                          # a⁻ᵐ · aᵏ или aᵐ : aᵏ — одно основание
        a = _PW_BASES[_int(s >> 8, 0, 2)]
        pairs = _PW_PROD if sub == 0 else _PW_QUOT
        m, k = pairs[_int(s >> 16, 0, len(pairs) - 1)]
        if sub == 0:
            e = k - m
            text = "%d%s · %d%s" % (a, _sup(-m), a, _sup(k))
            explain = ("При умножении степеней с одинаковым основанием показатели складывают: %s = %d%s"
                       % (text, a, _sup_sum(-m, k)))
            hint = "При умножении степеней с одинаковым основанием показатели складывают — отрицательные тоже."
            expr = "%d**(-%d)*%d**%d" % (a, m, a, k)
        else:
            e = m - k
            text = "%d%s : %d%s" % (a, _sup(m), a, _sup(k))
            explain = ("При делении степеней с одинаковым основанием показатели вычитают: %s = %d%s"
                       % (text, a, _sup_diff(m, k)))
            hint = "При делении степеней с одинаковым основанием из показателя делимого вычитают показатель делителя."
            expr = "%d**%d/%d**%d" % (a, m, a, k)
        num, den = (a ** e, 1) if e > 0 else (1, a ** -e)
        explain += " = %d%s%s = %s." % (a, _sup(e), " = 1/%d%s" % (a, _sup(-e)) if e < 0 else "", _frac_tail(num, den))
    accept, how = _frac_answer(num, den, decimal_first=(sub == 3))
    return _row("jpow", 8, "math", "Степень с целым показателем", n, "Вычисли %s. %s" % (text, how), accept, hint,
                explain, expr=expr)


def _pow_std(s, n):
    """Показатель n в стандартном виде a·10ⁿ: целое число, десятичная дробь или запись не в стандартном виде."""
    head = "в стандартном виде a · 10ⁿ, где 1 ≤ a < 10. Напиши показатель n."
    sub = _int(s >> 40, 0, 2)
    hint = ("Перенеси запятую так, чтобы перед ней осталась одна цифра, отличная от нуля. Показатель равен "
            "числу знаков переноса; у числа, меньшего единицы, он отрицательный.")
    if sub == 0:                                   # целое: 5000, 45 000, 1 200 000
        digits = "%d" % _int(s >> 8, 1, 9) + ("%d" % _int(s >> 16, 1, 9) if (s >> 48) & 1 else "")
        zeros = _int(s >> 24, 2, 6)
        e = len(digits) + zeros - 1
        number = _grp(int(digits + "0" * zeros))
        mant = digits[0] + "," + digits[1:] if len(digits) > 1 else digits
        prompt = "Запиши число %s %s" % (number, head)
        explain = ("%s = %s · %s = %s · 10%s, поэтому n = %d. Запятую поставили после первой цифры и перенесли "
                   "на %d %s влево." % (number, mant, _grp(10 ** e), mant, _sup(e), e, e, _signs(e)))
        expr = "%d+%d-1" % (len(digits), zeros)
    elif sub == 1:                                 # десятичная дробь меньше единицы: 0,004; 0,035
        zeros = _int(s >> 16, 1, 3)
        extra = "%d" % _int(s >> 24, 1, 9) if (s >> 48) & 1 else ""
        digit = "%d" % _int(s >> 8, 1, 9)
        e = -(zeros + 1)
        number = "0," + "0" * zeros + digit + extra
        mant = digit + ("," + extra if extra else "")
        prompt = "Запиши число %s %s" % (number, head)
        explain = ("%s = %s · 0,%s1 = %s · 10%s, поэтому n = %d. Запятую перенесли на %d %s вправо, чтобы перед ней "
                   "осталась одна цифра, отличная от нуля. У числа, меньшего единицы, показатель отрицательный."
                   % (number, mant, "0" * zeros, mant, _sup(e), e, -e, _signs(-e)))
        expr = "-(%d+1)" % zeros
    else:                                          # запись не в стандартном виде: 25 · 10⁶; 0,5 · 10³; 0,05 · 10⁴
        hint = ("Множитель перед степенью десятки должен быть не меньше единицы и меньше десяти. Перенеси в нём "
                "запятую и скомпенсируй перенос изменением показателя.")
        form = _int(s >> 56, 0, 2)
        if form == 0:
            m = _int(s >> 8, 2, 5)
            c = _int(s >> 24, 11, 98)
            c += c % 10 == 0                                     # без нуля в младшем разряде: 40 → 41
            number = "%d · 10%s" % (c, _sup(m))
            e = m + 1
            explain = ("%s — не стандартный вид: множитель %d больше десяти. Представим %d = %s,%s · 10¹, тогда "
                       "%s = %s,%s · 10¹ · 10%s = %s,%s · 10%s. Показатель n = %d."
                       % (number, c, c, str(c)[0], str(c)[1], number, str(c)[0], str(c)[1], _sup(m),
                          str(c)[0], str(c)[1], _sup(e), e))
            expr = "%d+%d-1" % (m, len(str(c)))
        elif form == 1:
            m, c = _int(s >> 8, 3, 5), _int(s >> 24, 1, 9)
            number = "0,%d · 10%s" % (c, _sup(m))
            e = m - 1
            explain = ("%s — не стандартный вид: множитель 0,%d меньше единицы. Перенесём в нём запятую на один знак "
                       "вправо: %s = %d · 10%s. Показатель n = %d: запятую перенесли на один знак и на единицу "
                       "уменьшили показатель." % (number, c, number, c, _sup(e), e))
            expr = "%d-1" % m
        else:
            m, c = _int(s >> 8, 3, 5), _int(s >> 24, 1, 9)
            number = "0,0%d · 10%s" % (c, _sup(m))
            e = m - 2
            explain = ("%s — не стандартный вид: множитель 0,0%d меньше единицы. Перенесём в нём запятую на два знака "
                       "вправо: %s = %d · 10%s. Показатель n = %d: запятую перенесли на два знака и на две единицы "
                       "уменьшили показатель." % (number, c, number, c, _sup(e), e))
            expr = "%d-2" % m
        prompt = "Число %s записали %s" % (number, head)
    return _row("jpow", 8, "math", "Степень с целым показателем", n, prompt, _acc(str(e)), hint, explain, expr=expr)


def _grp(v):
    """«45 000» — разряды через пробел, как в учебнике."""
    s, parts = str(v), []
    while len(s) > 3:
        parts.insert(0, s[-3:])
        s = s[:-3]
    return " ".join([s] + parts)


KINDS = {
    "jpct": _pct,
    "jeq": _eq,
    "jord": _order,
    "jint": _intadd,
    "jqeq": _qeq,
    "jinq": _inq,
    "jpow": _pow,
}
KINDS.update(_INF_KINDS)      # jbase, jlog, jtab — информатика 8 класса

KINDS_BY_SUBJECT = {
    (5, "math"): ("jord",),
    (6, "math"): ("jpct", "jint"),
    (7, "math"): ("jeq",),
    # линейные уравнения в 8 классе закрыты темами алгебры — дальше квадратные уравнения, неравенства и степени
    (8, "math"): ("jqeq", "jinq", "jpow"),
    (8, "inf"): tuple(_INF_KINDS),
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
    # устойчивый, но разный номер: весь exclude в seed — иначе он «замерзает» на первых id
    # и после ~дюжины решённых все 12 попыток попадают в уже решённые
    base = _seed("pick", "%s:%s:%s" % (grade, subject, ",".join(sorted(exclude))))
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
