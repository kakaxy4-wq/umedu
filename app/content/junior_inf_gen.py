"""Генераторы школьной информатики 8 класса: перевод чисел и логика.

Виды (id gen-j-<kind>-<seed>) подключены в junior_gen.KINDS и KINDS_BY_SUBJECT[(8, "inf")]:
  jbase  перевод между двоичной, восьмеричной, десятичной и шестнадцатеричной системами и двоичное сложение;
  jlog   значение логического выражения при заданных переменных (или свойствах числа);
  jtab   столбец таблицы истинности выражения с двумя переменными.

Ответ считает код. Поле expr — арифметика ответа (только числа, скобки и + − * / // %): для записи в системе
с основанием base — значение этой записи, для столбца таблицы — число из его битов; agrees() сверяет expr
с accept. Подсказка — метод без готового ответа, и в ней вообще нет цифр: ответы «1» и «0» иначе случайно
оказываются в тексте (junior.hint_for считает спойлером любую цифру ответа).
"""
import ast
import hashlib
import itertools

from .junior_inf8 import ADD_NUDGE, BINARY_ROWS, CONVERSION, STATEMENTS, TABLES


def _seed(kind, n, salt=0):
    return int(hashlib.sha256(("%s:%s:%s" % (kind, n, salt)).encode()).hexdigest(), 16)


def _int(s, lo, hi):
    return lo + (s % (hi - lo + 1))


def _row(kind, topic, n, prompt, accept, hint, explain, expr, base=10, truth_rows=None, nudge=None):
    row = {"id": "gen-j-%s-%d" % (kind, n), "grade": 8, "subject": "inf", "topic": topic, "prompt": prompt,
           "accept": list(accept), "hint": hint, "explain": explain, "choices": [], "expr": expr, "base": base}
    if truth_rows:
        row["truth_rows"] = truth_rows
    if nudge:                                   # своя первая подсказка, если общая по теме заданию не подходит
        row["nudge"] = nudge
    return row


def _arith(expr):
    """Число из expr: только числа, скобки и + − * / // % (та же защита, что junior._arith)."""
    tree = ast.parse(expr, mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.USub, ast.UAdd,
                                 ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)):
            raise ValueError(expr)
    return eval(compile(tree, "<expr>", "eval"), {"__builtins__": {}})


def agrees(task, arith=_arith):
    """Ответ сходится с арифметикой: запись accept[0] в системе base — это число из expr."""
    return int(task["accept"][0], task["base"]) == arith(task["expr"])


def _and_join(parts):
    """«A», «A и B», «A, B и C»."""
    if len(parts) < 3:
        return " и ".join(parts)
    return ", ".join(parts[:-1]) + " и " + parts[-1]


# --------------------------------------------------------------- jbase: перевод чисел

_DIGITS = "0123456789ABCDEF"
_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_GROUP = {8: (3, "тройки", "тройка", "тройкой"), 16: (4, "четвёрки", "четвёрка", "четвёркой")}
_BASE_NAME = {8: "восьмеричная", 16: "шестнадцатеричная"}
_ZEROS = ("один нуль", "два нуля", "три нуля")
# кириллические двойники латинских A, B, C, E (заглавные и строчные): их легко набрать на русской раскладке
_TWIN = str.maketrans("ABCEabce", "".join(chr(c) for c in (0x410, 0x412, 0x421, 0x415, 0x430, 0x432, 0x441, 0x435)))


def _num(v, base):
    """Запись числа: «101101», «2B»."""
    out = ""
    while True:
        v, d = divmod(v, base)
        out = _DIGITS[d] + out
        if not v:
            return out


def _marked(v, base):
    """«101101₂» — запись с индексом основания."""
    return _num(v, base) + str(base).translate(_SUB)


def _plain(v, base):
    """Слишком простые числа: степени основания (1000₂, 10₈) и записи из одних старших цифр (11111₂, FF₁₆)."""
    p, top = base, base - 1
    while p < v:
        p *= base
    while top < v:
        top = top * base + base - 1
    return v in (p, top)


def _value(kind, n, lo, hi, base):
    """«Интересное» число из [lo, hi] по seed: не степень основания и не запись из одних старших цифр."""
    for salt in range(200):
        v = _int(_seed(kind, n, salt), lo, hi)
        if not _plain(v, base):
            return v
    return next(v for v in range(lo, hi + 1) if not _plain(v, base))


def _expand(v, base):
    """Разложение по весам: «32 + 8 + 4 + 1» (двоичная) или «5 · 8 + 7», «2 · 16 + 11»."""
    parts, k = [], 0
    while v:
        v, d = divmod(v, base)
        if d:
            parts.insert(0, "%d" % (d << k) if base == 2 else "%d · %d" % (d, base ** k) if k else "%d" % d)
        k += 1
    return " + ".join(parts)


def _sum(v, base):
    """Арифметика значения записи: «32+8+4+1», «5*8+7»."""
    parts, k = [], 0
    while v:
        v, d = divmod(v, base)
        if d:
            parts.insert(0, "%d" % (base ** k) if d == 1 and k else "%d*%d" % (d, base ** k) if k else "%d" % d)
        k += 1
    return "+".join(parts)


def _division(v, base):
    """Деление с остатком до нулевого частного: шаги «26 : 2 = 12, остаток 0; …» и остатки снизу вверх «11010»."""
    steps, rests = [], ""
    while True:
        q, r = divmod(v, base)
        steps.append("%d : %d = %d, остаток %d" % (v, base, q, r))
        rests = _DIGITS[r] + rests
        if not q:
            return "; ".join(steps) + ".", rests
        v = q


def _regroup(bits, size):
    """Группы битов от правого края, слева дополнено нулями: «111011» по 4 → («0011», «1011»)."""
    padded = "0" * ((-len(bits)) % size) + bits
    return [padded[i:i + size] for i in range(0, len(padded), size)]


def _bits_of(v, base):
    """Цифры числа и группа битов на каждую: 73₈ → [(«7», «111»), («3», «011»)]."""
    return [(c, format(int(c, 16), "0%db" % _GROUP[base][0])) for c in _num(v, base)]


def _split_bits(v, to):
    """Разбор «двоичная запись → группы битов справа»: 10111100₂ → 1011|1100 → B, C."""
    size, plural, singular, _ = _GROUP[to]
    bits = _num(v, 2)
    groups = _regroup(bits, size)
    digits = [_DIGITS[int(g, 2)] for g in groups]
    return ("Разделим запись на %s справа%s: %s. Каждая %s — одна %s цифра: %s. Ответ %s."
            % (plural, ", слева дописаны нули" if len(bits) % size else "", "|".join(groups), singular, _BASE_NAME[to],
               ", ".join("%s — %s" % (g, d) for g, d in zip(groups, digits)), _marked(v, to)))


def _join_digits(v, frm, to):
    """Разбор «цифра за цифрой»: 47₈ → 100 и 111 → 100111₂."""
    pairs = _bits_of(v, frm)
    bits = "".join(t for _, t in pairs)
    dropped = len(bits) - len(bits.lstrip("0"))
    tail = ("Вместе %s — это и есть запись числа." % bits if not dropped else
            "Вместе %s; %s слева лишний, отбрасываем — остаётся %s." % (bits, _ZEROS[dropped - 1], bits.lstrip("0")))
    return ("Заменим каждую цифру числа %s %s битов: %s. %s"
            % (_marked(v, frm), _GROUP[frm][3], ", ".join("%s → %s" % p for p in pairs), tail))


def _via_binary(v, frm, to):
    """Разбор перевода через двоичную запись: 73₈ → 111 011 → 0011 1011 → 3B₁₆."""
    pairs = _bits_of(v, frm)
    bits = "".join(t for _, t in pairs)
    size, plural, _, _ = _GROUP[to]
    groups = _regroup(bits, size)
    digits = [_DIGITS[int(g, 2)] for g in groups]
    return ("Заменим каждую цифру числа %s %s битов: %s. Вместе %s. Сгруппируем биты заново справа по %s: %s. "
            "Это цифры %s. Ответ %s."
            % (_marked(v, frm), _GROUP[frm][3], ", ".join("%s → %s" % p for p in pairs), bits, plural,
               "|".join(groups), _and_join(digits), _marked(v, to)))


def _columns(a, b):
    """Сложение по столбцам справа налево: «1 + 1 = 10 — пишем 0, переносим 1»."""
    out, carry, shift = [], 0, 0
    while a >> shift or b >> shift or carry:
        terms = [(a >> shift) & 1, (b >> shift) & 1] + ([1] if carry else [])
        total = sum(terms)
        out.append("%s = %s — пишем %d, %s" % (" + ".join(str(t) for t in terms), format(total, "b"), total % 2,
                                              "переносим 1" if total > 1 else "переноса нет"))
        carry, shift = total // 2, shift + 1
    return out


def _letter_note(v):
    """«Буква B обозначает 11.» — для букв шестнадцатеричной записи."""
    pairs = [(c, int(c, 16)) for c in _num(v, 16) if c.isalpha()]
    if not pairs:
        return ""
    if len(pairs) == 1:
        return " Буква %s обозначает %d." % pairs[0]
    return " Буквы %s обозначают %s." % (_and_join([c for c, _ in pairs]), _and_join([str(d) for _, d in pairs]))


def _hex_accept(text):
    """«5E»: первая запись — как в учебнике; принимаем ещё кириллический двойник (строчные сравнение
    и так не различает)."""
    twin = text.translate(_TWIN)
    return [text, twin] if twin != text else [text]


def _b2d(n):
    v = _value("b2d", n, 10, 255, 2)
    return ("Переведи %s в десятичную систему." % _marked(v, 2), [str(v)],
            "%s = %s = %d." % (_marked(v, 2), _expand(v, 2), v), _sum(v, 2), 10)


def _d2b(n):
    v = _value("d2b", n, 10, 255, 2)
    steps, digits = _division(v, 2)
    return ("Запиши десятичное число %d в двоичной системе без начальных нулей." % v, [digits],
            "Делим с остатком на два: %s Остатки читаем снизу вверх: %s. Проверка: %s = %s = %d."
            % (steps, digits, _marked(v, 2), _expand(v, 2), v), str(v), 2)


def _o2d(n):
    v = _value("o2d", n, 9, 511, 8)
    return ("Переведи %s в десятичную систему." % _marked(v, 8), [str(v)],
            "%s = %s = %d." % (_marked(v, 8), _expand(v, 8), v), _sum(v, 8), 10)


def _d2o(n):
    v = _value("d2o", n, 9, 511, 8)
    steps, digits = _division(v, 8)
    return ("Запиши десятичное число %d в восьмеричной системе." % v, [digits],
            "Делим с остатком на восемь: %s Остатки читаем снизу вверх: %s. Проверка: %s = %s = %d."
            % (steps, digits, _marked(v, 8), _expand(v, 8), v), str(v), 8)


def _h2d(n):
    v = _value("h2d", n, 17, 254, 16)
    return ("Переведи %s в десятичную систему." % _marked(v, 16), [str(v)],
            "%s = %s = %d.%s" % (_marked(v, 16), _expand(v, 16), v, _letter_note(v)), _sum(v, 16), 10)


def _d2h(n):
    v = _value("d2h", n, 17, 254, 16)
    hi, lo = divmod(v, 16)
    rest = ("остаток %d записываем буквой %s" % (lo, _DIGITS[lo])) if lo > 9 else "остаток %d — младшая цифра" % lo
    top = "Частное %d — старшая цифра%s" % (hi, ", она записывается буквой %s" % _DIGITS[hi] if hi > 9 else "")
    return ("Запиши десятичное число %d в шестнадцатеричной системе цифрами и латинскими буквами." % v,
            _hex_accept(_num(v, 16)),
            "%d : 16 = %d, остаток %d. %s; %s. Ответ %s. Проверка: %s = %s = %d."
            % (v, hi, lo, top, rest, _num(v, 16), _marked(v, 16), _expand(v, 16), v), str(v), 16)


def _b2o(n):
    v = _value("b2o", n, 8, 511, 2)
    return "Переведи %s в восьмеричную систему." % _marked(v, 2), [_num(v, 8)], _split_bits(v, 8), str(v), 8


def _b2h(n):
    v = _value("b2h", n, 16, 255, 2)
    return ("Переведи %s в шестнадцатеричную систему." % _marked(v, 2), _hex_accept(_num(v, 16)),
            _split_bits(v, 16), str(v), 16)


def _o2b(n):
    v = _value("o2b", n, 8, 511, 8)
    return ("Запиши число %s в двоичной системе без начальных нулей." % _marked(v, 8), [_num(v, 2)],
            _join_digits(v, 8, 2), str(v), 2)


def _h2b(n):
    v = _value("h2b", n, 17, 254, 16)
    return ("Запиши число %s в двоичной системе без начальных нулей." % _marked(v, 16), [_num(v, 2)],
            _join_digits(v, 16, 2), str(v), 2)


def _oh(n):
    """Восьмеричная ↔ шестнадцатеричная — через двоичную запись; направление чередуется по биту seed."""
    if _seed("oh", n) & 1:
        v = _value("oh8", n, 16, 511, 8)
        return ("Переведи %s в шестнадцатеричную систему." % _marked(v, 8), _hex_accept(_num(v, 16)),
                _via_binary(v, 8, 16), str(v), 16)
    v = _value("oh16", n, 16, 511, 16)
    return "Переведи %s в восьмеричную систему." % _marked(v, 16), [_num(v, 8)], _via_binary(v, 16, 8), str(v), 8


def _badd(n):
    s = _seed("badd", n)
    k = (3, 4, 5)[_int(s, 0, 2)]                      # разрядность слагаемых: оба — k-разрядные
    a = _int(s >> 8, 1 << (k - 1), (1 << k) - 1)
    b = _int(s >> 16, 1 << (k - 1), (1 << k) - 1)
    return ("Сложи %s и %s. Ответ запиши в двоичной системе." % (_marked(a, 2), _marked(b, 2)), [_num(a + b, 2)],
            "Складываем по столбцам справа налево: %s. Получается %s. Проверка: %s = %d, %s = %d, %d + %d = %d = %s."
            % ("; ".join(_columns(a, b)), _marked(a + b, 2), _marked(a, 2), a, _marked(b, 2), b, a, b, a + b,
               _marked(a + b, 2)), "%d+%d" % (a, b), 2)


_HINTS = {
    "b2d": "Подпиши над цифрами веса разрядов: справа единицы, дальше каждая позиция вдвое тяжелее. "
           "Сложи веса только тех разрядов, где стоят единицы.",
    "d2b": "Найди самую большую степень двойки, которая помещается в число, и разложи остаток так же. "
           "Другой путь — дели с остатком на два, пока частное не станет нулём, и прочитай остатки снизу вверх.",
    "o2d": "Умножь старшую цифру на восемь и прибавь младшую. Если цифр три, после первого шага умножь "
           "результат ещё на восемь и прибавь последнюю цифру.",
    "d2o": "Дели число с остатком на восемь, затем так же дели частное, пока оно не станет нулём. "
           "Остатки прочитай снизу вверх.",
    "h2d": "Замени каждую букву её значением: A — десять, B — одиннадцать и так далее. Старшую цифру умножь "
           "на шестнадцать и прибавь младшую.",
    "d2h": "Раздели число на шестнадцать: частное — старшая цифра, остаток — младшая. Остаток больше девяти "
           "запиши буквой.",
    "b2o": "Раздели двоичную запись справа на тройки. Неполную тройку слева дополни нулями. Замени каждую "
           "тройку одной восьмеричной цифрой.",
    "b2h": "Разбей двоичную запись справа на четвёрки. Неполную четвёрку слева дополни нулями. Замени каждую "
           "четвёрку одной шестнадцатеричной цифрой.",
    "o2b": "Замени каждую восьмеричную цифру тройкой битов, включая нули, и соедини тройки. Нули слева, "
           "перед первой единицей, отбрось.",
    "h2b": "Замени каждую шестнадцатеричную цифру четвёркой битов, включая нули внутри, и соедини четвёрки. "
           "Нули слева, перед первой единицей, отбрось.",
    "oh": "Пройди через двоичную запись: замени каждую цифру группой битов (три бита у восьмеричной цифры, "
          "четыре у шестнадцатеричной), затем сгруппируй биты заново от правого края.",
    "badd": "Запиши слагаемые одно под другим и складывай по столбцам справа налево. Две единицы в столбце "
            "дают ноль и перенос влево, три единицы — единицу и снова перенос.",
}

# (ключ подсказки, вид) в порядке чередования по seed
_CONVERTS = (
    ("b2d", _b2d), ("d2b", _d2b), ("o2d", _o2d), ("d2o", _d2o), ("h2d", _h2d), ("d2h", _d2h),
    ("b2o", _b2o), ("o2b", _o2b), ("b2h", _b2h), ("h2b", _h2b), ("oh", _oh), ("badd", _badd),
)


def _base(n):
    """Перевод чисел. Подтип чередуется по seed (n % 12): двенадцать направлений и двоичное сложение."""
    key, make = _CONVERTS[n % len(_CONVERTS)]
    prompt, accept, explain, expr, base = make(n)
    # общая подсказка темы — про перевод; сложение получает свою, про разряды
    return _row("jbase", CONVERSION, n, prompt, accept, _HINTS[key], explain, expr, base,
                nudge=ADD_NUDGE if key == "badd" else None)


# --------------------------------------------------------------- логика
# Выражение — кортеж (операция, аргументы…); лист — имя переменной («A») или свойство числа («prop», текст,
# значение). Операции: not, and, or, imp («Если A, то B»), eq / xor («A и B совпадают / различны»).

_SHAPES = (
    lambda x, y, z, w: ("and", x, y),
    lambda x, y, z, w: ("or", x, y),
    lambda x, y, z, w: ("or", ("and", x, y), z),
    lambda x, y, z, w: ("and", ("or", x, y), z),
    lambda x, y, z, w: ("not", ("and", x, y)),
    lambda x, y, z, w: ("not", ("or", x, y)),
    lambda x, y, z, w: ("or", ("and", x, y), ("and", z, w)),
    lambda x, y, z, w: ("and", ("or", x, y), ("or", z, w)),
    lambda x, y, z, w: ("imp", x, y),
    lambda x, y, z, w: ("imp", ("and", x, y), z),
    lambda x, y, z, w: ("imp", x, ("or", y, z)),
    lambda x, y, z, w: ("eq", x, y),
    lambda x, y, z, w: ("xor", x, y),
)
_SHAPES2 = (0, 1, 2, 3, 4, 5, 8, 11, 12)     # две переменные: без форм, которым нужно три-четыре литерала
_SHAPES3 = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10)   # три переменные: «совпадают / различны» оставляем двум

_OPS = {
    "and": (lambda a, b: a and b, lambda a, b: "(%s*%s)" % (a, b)),
    "or": (lambda a, b: a or b, lambda a, b: "(%s+%s-%s*%s)" % (a, b, a, b)),
    "imp": (lambda a, b: (not a) or b, lambda a, b: "(1-%s+%s*%s)" % (a, a, b)),
    "eq": (lambda a, b: a == b, lambda a, b: "(1-(%s-%s)*(%s-%s))" % (a, b, a, b)),
    "xor": (lambda a, b: a != b, lambda a, b: "((%s-%s)*(%s-%s))" % (a, b, a, b)),
}


def _atom(e):
    return isinstance(e, str) or e[0] == "prop"


def _val(e, env):
    if isinstance(e, str):
        return env[e]
    if e[0] == "prop":
        return e[2]
    if e[0] == "not":
        return not _val(e[1], env)
    return _OPS[e[0]][0](_val(e[1], env), _val(e[2], env))


def _calc(e, env):
    """Арифметика значения: И — произведение, ИЛИ — сумма без двойного счёта, НЕ — дополнение до единицы."""
    if isinstance(e, str):
        return str(env[e])
    if e[0] == "prop":
        return str(int(e[2]))
    if e[0] == "not":
        return "(1-%s)" % _calc(e[1], env)
    return _OPS[e[0]][1](_calc(e[1], env), _calc(e[2], env))


def _side(x):
    """Операнд импликации: переменная (и её отрицание) без скобок — «Если НЕ A, то B», действие — в скобках."""
    return _txt(x) if _atom(x) or x[0] == "not" else "(%s)" % _txt(x)


def _txt(e):
    """Учебная запись: «НЕ A ИЛИ B», «(A И B) ИЛИ C», «Если A, то B», «A и B совпадают», «A и (НЕ B) различны»."""
    if isinstance(e, str):
        return e
    op = e[0]
    if op == "prop":
        return e[1]
    if op == "not":
        return "НЕ " + (e[1] if isinstance(e[1], str) else "(%s)" % _txt(e[1]))
    if op == "imp":
        return "Если %s, то %s" % (_side(e[1]), _side(e[2]))
    # операнды И и ИЛИ: переменная или её отрицание — без скобок, действие — в скобках; у «совпадают / различны»
    # отрицание тоже в скобках, чтобы «(НЕ A) и B» не читалось как «НЕ (A и B)»
    loose = op in ("and", "or")
    left, right = (_txt(x) if _atom(x) or (loose and x[0] == "not") else "(%s)" % _txt(x) for x in e[1:])
    if op == "and":
        return "%s И %s" % (left, right)
    if op == "or":
        return "%s ИЛИ %s" % (left, right)
    return "%s и %s %s" % (left, right, "совпадают" if op == "eq" else "различны")


def _nodes(e):
    """Действия выражения снизу вверх (постфиксный обход); листья — не действия."""
    if _atom(e):
        return []
    return [x for k in e[1:] for x in _nodes(k)] + [e]


def _vars(e):
    if isinstance(e, str):
        return {e}
    return set() if e[0] == "prop" else set().union(*(_vars(x) for x in e[1:]))


def _column(e, names):
    """Значения по всем наборам переменных: «0010»."""
    return "".join(str(int(_val(e, dict(zip(names, bits))))) for bits in itertools.product((0, 1), repeat=len(names)))


def _canon(e):
    """Канонический вид, чтобы одно и то же выражение не приходило в разных записях: у коммутативных И и ИЛИ
    операнды идут по порядку записи («A И B», а не «B И A»); у «совпадают / различны» отрицание
    стоит только у второй части — у первой его снимаем, меняя операцию («(НЕ A) и B совпадают»
    равносильно «A и B различны»)."""
    if _atom(e):
        return e
    if e[0] == "not":
        return ("not", _canon(e[1]))
    op = e[0]
    kids = [_canon(x) for x in e[1:]]
    if op in ("and", "or"):
        if _txt(kids[0]) > _txt(kids[1]):
            kids.reverse()
    elif op in ("eq", "xor"):
        if not isinstance(kids[0], str):
            kids[0] = kids[0][1]
            op = "xor" if op == "eq" else "eq"
        other = kids[1][1] if isinstance(kids[1], tuple) else kids[1]       # без отрицания — для порядка
        if _txt(kids[0]) > _txt(other):
            kids = [other, ("not", kids[0])] if other is not kids[1] else kids[::-1]
    return (op, *kids)


def _sensible(e, names):
    """Годится для задания: использованы все переменные, выражение не сводится к одной из них, ни одно
    подвыражение — не константа («A И НЕ A»), операнды одной операции различны."""
    if _vars(e) != set(names):
        return False
    if _column(e, names) in [_column(x, names) for nm in names for x in (nm, ("not", nm))]:
        return False
    return all(len(set(_column(x, names))) > 1 and (len(x) == 2 or _txt(x[1]) != _txt(x[2])) for x in _nodes(e))


def _expr(kind, n, names, shapes):
    """Выражение по seed: форма и литералы (переменная или её отрицание); негодные отбрасываем."""
    lits = tuple(names) + tuple(("not", nm) for nm in names)
    for salt in range(300):
        s = _seed(kind, n, salt)
        shape = _SHAPES[shapes[_int(s, 0, len(shapes) - 1)]]
        e = shape(*(lits[_int(s >> (8 * (j + 1)), 0, len(lits) - 1)] for j in range(4)))
        if _sensible(e, names):
            return _canon(e)
    return ("and", names[0], names[1])


def _values(kind, n, e, names):
    """Набор значений переменных; ответ чередуем по биту seed, чтобы единицы и нули доставались поровну."""
    want = _seed(kind, n, "answer") & 1
    for salt in range(100):
        s = _seed(kind, n, 1000 + salt)
        env = {nm: (s >> i) & 1 for i, nm in enumerate(names)}
        if int(_val(e, env)) == want:
            return env
    return env


_LOGIC_HINTS = {
    "and": "Для И нужны две истинные части. Вычисли каждую часть отдельно: если хотя бы одна ложна, "
           "всё выражение ложно.",
    "or": "Для ИЛИ достаточно одной истинной части. Вычисли каждую часть отдельно: если хотя бы одна истинна, "
          "всё выражение истинно.",
    "not": "Сначала вычисли выражение в скобках по его операции, затем поменяй значение на противоположное.",
    "imp": "Проверь условие слева и следствие справа. Импликация ложна только в одном случае: условие истинно, "
           "а следствие ложно.",
    "eq": "Вычисли значение каждой части отдельно. Выражение истинно, когда части совпадают.",
    "xor": "Вычисли значение каждой части отдельно. Выражение истинно, когда части различны.",
}

_TABLE_HINTS = {
    "column": "Вычисляй по одной строке: подставь значения A и B, начни с НЕ и выражения в скобках. Результаты "
              "записывай сверху вниз — начальный ноль тоже нужен.",
    "count": "Заполни столбец по строкам: для каждой пары значений A и B вычисли выражение. Затем сосчитай "
             "нужные результаты.",
}


def _truth(v, she=False):
    """«истинно / ложно»; she — для импликации («истинна / ложна»)."""
    return ("истинна" if v else "ложна") if she else ("истинно" if v else "ложно")


def _leaves(e):
    """Листья выражения слева направо: переменные и свойства числа."""
    if _atom(e):
        return [e]
    return [x for k in e[1:] for x in _leaves(k)]


def _explain_value(e, env):
    """Разбор: значения свойств числа и всех действий снизу вверх, затем итог; в конце — ответ."""
    v, op, seen, steps = int(_val(e, env)), e[0], set(), []
    if op in ("and", "or", "not"):                 # у импликации и «совпадают / различны» части названы в итоге
        for x in _leaves(e):
            if not isinstance(x, str) and _txt(x) not in seen:
                seen.add(_txt(x))
                steps.append("%s — %s" % (_txt(x), _truth(x[2])))
    for x in _nodes(e)[:-1]:
        text = "%s = %d" % (_txt(x), int(_val(x, env)))
        if text not in seen:
            seen.add(text)
            steps.append(text)
    if op in ("and", "or", "not"):
        last = "%s%s = %d" % ("поэтому " if steps else "", _txt(e), v)
    elif op == "imp":
        last = "условие «%s» — %s, следствие «%s» — %s, поэтому импликация %s" % (
            _txt(e[1]), _truth(_val(e[1], env)), _txt(e[2]), _truth(_val(e[2], env)), _truth(v, she=True))
    else:
        last = "«%s» — %s, «%s» — %s: значения %s, поэтому выражение %s" % (
            _txt(e[1]), _truth(_val(e[1], env)), _txt(e[2]), _truth(_val(e[2], env)),
            "одинаковы" if _val(e[1], env) == _val(e[2], env) else "различны", _truth(v))
    return "Вычисляем: %s. Ответ: %d." % ("; ".join(steps + [last]), v)


# --------------------------------------------------------------- jlog: значение логического выражения

_PROPS = (
    ("число чётное", None, lambda n, k: n % 2 == 0),
    ("число нечётное", None, lambda n, k: n % 2 == 1),
    ("число кратно %d", (3, 4, 5, 9, 10), lambda n, k: n % k == 0),
    ("последняя цифра числа равна %d", tuple(range(10)), lambda n, k: n % 10 == k),
    ("число больше %d", "bound", lambda n, k: n > k),
    ("число меньше %d", "bound", lambda n, k: n < k),
    ("число двузначное", None, lambda n, k: 10 <= n <= 99),
)


def _property(number, s, i):
    """Свойство числа по номеру: («число больше 12», истинно или ложно)."""
    text, choice, test = _PROPS[i]
    if choice is None:
        k = 0
    elif choice == "bound":                       # граница рядом с числом, но не равная ему
        k = _int(s, max(1, number - 20), number + 20)
        k += k == number
    else:
        k = choice[_int(s, 0, len(choice) - 1)]
    return text % k if "%d" in text else text, test(number, k)


def _log_number(n):
    """Значение выражения из свойств числа: «число кратно 3 И число больше 20»."""
    want = _seed("jnum", n, "answer") & 1
    e, number = ("not", ("prop", "число чётное", True)), 12      # запасной вариант, если подбор не удался
    for salt in range(200):
        s = _seed("jnum", n, salt)
        number = _int(s, 7, 99)
        i, j = _int(s >> 8, 0, len(_PROPS) - 1), _int(s >> 16, 0, len(_PROPS) - 1)
        if j == i or {i, j} == {0, 1}:             # одно свойство дважды или «чётное И нечётное»
            continue
        p_text, p = _property(number, s >> 24, i)
        q_text, q = _property(number, s >> 40, j)
        form = _int(s >> 64, 0, 3)
        if form == 2:
            e = ("not", ("prop", p_text, p))
        elif form == 3:
            e = ("imp", ("prop", p_text, p), ("prop", q_text, q))
        else:
            e = ("and" if form == 0 else "or", ("prop", p_text, p), ("prop", q_text, q))
        if int(_val(e, {})) == want:
            break
    return _row("jlog", STATEMENTS, n,
                "Дано число %d. Вычисли значение выражения «%s». Ответь 1 или 0." % (number, _txt(e)),
                [str(int(_val(e, {})))], _LOGIC_HINTS[e[0]], _explain_value(e, {}), _calc(e, {}))


def _log(n):
    """Значение логического выражения. Подтип чередуется по seed (n % 3): две переменные, три переменные,
    свойства числа."""
    if n % 3 == 2:
        return _log_number(n)
    names = "AB" if n % 3 == 0 else "ABC"
    e = _expr("jlog", n, names, _SHAPES2 if len(names) == 2 else _SHAPES3)
    env = _values("jlog", n, e, names)
    return _row("jlog", STATEMENTS, n,
                "Даны значения переменных: %s. Вычисли значение выражения «%s». Ответь 1 или 0."
                % (", ".join("%s = %d" % (nm, env[nm]) for nm in names), _txt(e)),
                [str(int(_val(e, env)))], _LOGIC_HINTS[e[0]], _explain_value(e, env), _calc(e, env))


# --------------------------------------------------------------- jtab: столбец таблицы истинности

def _table(n):
    """Таблица истинности. Подтип чередуется по seed (n % 3): все четыре бита, сколько единиц, сколько нулей."""
    e = _expr("jtab", n, "AB", _SHAPES2)
    envs = [dict(zip("AB", (int(c) for c in row))) for row in BINARY_ROWS]
    column = "".join(str(int(_val(e, env))) for env in envs)
    text = _txt(e)
    mids = ["Столбец «%s»: %s." % (_txt(x), "".join(str(int(_val(x, env))) for env in envs))
            for x in _nodes(e)[-3:-1]]
    explain = " ".join(mids + ["По строкам %s выражение равно %s"
                               % (_and_join(list(BINARY_ROWS)), _and_join(list(column)))])
    ones = column.count("1")
    if n % 3 == 0:
        return _row("jtab", TABLES, n,
                    "Заполни столбец «%s». Запиши четыре бита подряд по строкам таблицы сверху вниз." % text,
                    [column], _TABLE_HINTS["column"], "%s. Сверху вниз получается %s." % (explain, column),
                    "+".join("%d*%d" % (int(b), 10 ** (3 - i)) for i, b in enumerate(column)), 10, BINARY_ROWS)
    if n % 3 == 1:
        return _row("jtab", TABLES, n, "Сколько единиц в столбце «%s» для всех четырёх пар значений A и B?" % text,
                    [str(ones)], _TABLE_HINTS["count"], "%s — единиц %d." % (explain, ones), "+".join(column))
    return _row("jtab", TABLES, n, "Сколько нулей в столбце «%s» для всех четырёх пар значений A и B?" % text,
                [str(4 - ones)], _TABLE_HINTS["count"], "%s — нулей %d." % (explain, 4 - ones),
                "+".join("1" if b == "0" else "0" for b in column))


KINDS = {"jbase": _base, "jlog": _log, "jtab": _table}


def _self_check():
    for kind, fn in KINDS.items():
        for n in (1, 7, 99, 1234):
            task = fn(n)
            assert task["id"] == "gen-j-%s-%d" % (kind, n) and agrees(task), task["id"]


_self_check()
