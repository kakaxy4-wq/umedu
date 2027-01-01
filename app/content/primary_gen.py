"""Генераторы заданий для 3–4 классов: математика, русский язык и литературное чтение.

Вариант кодируется в id: gen-<вид>-<параметры>. Один и тот же id всегда даёт
одно и то же задание — попытка в primary_attempt пишется по этому же id, поэтому
схема базы не меняется. Обучение: у каждого задания короткая подсказка `hint`
(до решения, без ответа) и полный разбор `explain` (после ответа, с ответом).

Виды 3 и 4 классов и темы, к которым они относятся, — в curriculum.TOPICS: там реестр
тем, здесь — как собрать задание по id. Словарные слова — в RU_WORDS,
остальные банки русского языка (падежи, прилагательные, глаголы, местоимения,
синтаксис) — в primary_ru_banks: формы там прописаны заранее, индексы входят в id.
Литературное чтение 4 класса — только генератор-банк, без статики: раздел учебника
= вид = тема (названия в SECTION_TITLES, карточки в BANKS — primary_lit_banks).
"""
import ast

from .primary_lit_banks import BANKS as LIT_BANKS
from .primary_lit_banks import SECTION_TITLES as LIT_SECTION_TITLES
from .primary_ru_banks import (ADJECTIVES, CASES, GENDERS, NOUNS, NOUN_BY_NAME, PRONOUNS, SYNTAX, VERBS,
                               adjective_forms)

TOPICS = {
    "mul": "Таблица умножения",
    "div": "Деление",
    "ord": "Порядок действий",
    "add4": "Многозначные числа",
    "sub4": "Многозначные числа",
    "add6": "Многозначные числа",
    "sub6": "Многозначные числа",
    "mul2": "Умножение и деление",
    "mul22": "Умножение и деление",
    "div2": "Умножение и деление",
    "rem": "Умножение и деление",
    "units": "Единицы измерения",
    "motion": "Задачи",
    "frac": "Доли",
    "peri": "Периметр и площадь",
    "area": "Периметр и площадь",
    "rud": "Словарные слова",
    "nend": "Падежи",
    "aend": "Падежные окончания прилагательных",
    "conj": "Спряжение глаголов",
    "pron": "Местоимения",
    "syn": "Синтаксис",
}

# Словарные слова по ФГОС НОО: (слово, позиция опасной буквы, буква-ловушка).
# Букву нельзя проверить ударением — только запомнить, поэтому формат «вставь букву».
RU_WORDS = {
    3: [("берег", 1, "а"), ("восток", 1, "а"), ("город", 1, "а"), ("девочка", 1, "и"),
        ("дежурный", 1, "и"), ("завтрак", 1, "о"), ("капуста", 1, "о"), ("карандаш", 1, "о"),
        ("картина", 1, "о"), ("квартира", 1, "о"), ("комната", 1, "а"), ("компьютер", 1, "а"),
        ("космос", 1, "а"), ("лимон", 1, "е"), ("морковь", 4, "а"), ("обед", 2, "и"),
        ("овощи", 2, "а"), ("огород", 2, "а"), ("орех", 2, "и"), ("посуда", 1, "а"),
        ("понедельник", 3, "и"), ("праздник", 2, "о"), ("ракета", 1, "о"), ("растение", 1, "о"),
        ("рисунок", 1, "е"), ("родина", 1, "а"), ("сапоги", 1, "о"), ("сахар", 1, "о"),
        ("сентябрь", 1, "и"), ("сирень", 1, "е"), ("тарелка", 1, "о"), ("трактор", 2, "о"),
        ("урожай", 2, "а"), ("яблоко", 2, "о")],
    4: [("агроном", 1, "о"), ("аллея", 1, "и"), ("багаж", 1, "о"), ("бассейн", 1, "о"),
        ("билет", 1, "о"), ("болото", 1, "а"), ("вагон", 1, "о"), ("вокзал", 1, "а"),
        ("герой", 1, "о"), ("горизонт", 2, "о"), ("календарь", 1, "о"), ("коллекция", 1, "а"),
        ("коридор", 1, "а"), ("костюм", 3, "и"), ("лагерь", 1, "и"), ("лестница", 1, "и"),
        ("лопата", 1, "а"), ("медаль", 1, "и"), ("метель", 1, "и"), ("мечта", 1, "и"),
        ("надежда", 3, "и"), ("обложка", 3, "а"), ("остров", 4, "а"), ("пассажир", 1, "о"),
        ("песок", 1, "и"), ("пирог", 1, "е"), ("платок", 2, "о"), ("победа", 1, "а"),
        ("погода", 1, "а"), ("салют", 1, "о"), ("свитер", 1, "е"), ("соловей", 1, "а"),
        ("столица", 2, "а"), ("топор", 1, "а"), ("тетрадь", 1, "и"), ("шоссе", 1, "а"),
        ("экскурсия", 1, "и"),
        # дополнение: ещё словарные 4 класса (аквариум, алфавит, богатство, железо, километр,
        # мебель, пейзаж, север, товарищ, человек) — только новые id, старые не трогаем
        ("аквариум", 3, "о"), ("алфавит", 3, "о"), ("богатство", 1, "а"), ("железо", 1, "и"),
        ("километр", 1, "е"), ("мебель", 1, "и"), ("пейзаж", 1, "и"), ("север", 1, "и"),
        ("товарищ", 1, "а"), ("человек", 1, "и")],
}
RU_BY_WORD = {w: (w, i, bad) for grade, words in RU_WORDS.items() for (w, i, bad) in words}
RU_WORD_GRADE = {w: grade for grade, words in RU_WORDS.items() for (w, i, bad) in words}

KINDS_BY_SUBJECT = {
    (3, "math"): ("mul", "div", "ord"),
    # порядок как в curriculum.TOPICS: числа → умножение и деление → единицы, движение, доли → площадь
    (4, "math"): ("add4", "sub4", "add6", "sub6", "mul2", "mul22", "div2", "rem",
                  "units", "motion", "frac", "peri", "area"),
    (3, "russian"): ("rud",),
    # порядок видов задан задачей:rud, nend, aend, conj, pron, syn (в curriculum темы идут по четвертям,
    # поэтому там местоимения раньше глаголов — порядок там и здесь не обязаны совпадать)
    (4, "russian"): ("rud", "nend", "aend", "conj", "pron", "syn"),
    # литературное чтение: виды = разделы учебника в его порядке (порядок ключей BANKS); новый раздел
    # добавляется только записью в primary_lit_banks.BANKS — здесь ничего дописывать не нужно
    (4, "reading"): tuple(LIT_BANKS),
}


def _int(s):
    if not s.isdigit():
        raise ValueError(s)
    return int(s)


def _row(kind, grade, prompt, accept, hint, explain, subject="math"):
    return {"id": None, "grade": grade, "subject": subject, "topic": TOPICS[kind],
            "prompt": prompt, "accept": [str(accept)], "choices": [],
            "explain": explain, "hint": hint}


_ARITH_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Add, ast.Sub, ast.Mult,
                ast.FloorDiv, ast.Div, ast.USub, ast.UAdd)


def _arith(expr):
    """Считает пример из чисел и + − × ÷ — та же защита, что primary._arith для статики."""
    tree = ast.parse(expr, mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, _ARITH_NODES):
            raise ValueError(expr)
    return eval(compile(tree, "<expr>", "eval"), {"__builtins__": {}}, {})


def _checked(task, expr):
    """Независимая проверка математического вида: accept[0] обязан совпасть с примером,
    иначе задание не отдаём (None). Пример сохраняется в задании — для тестов, ученику не виден."""
    value = _arith(expr)
    if task["accept"] != [str(value)]:
        return None
    task["expr"] = expr
    return task


def _mul(*parts):
    if len(parts) != 2:
        return None
    a, b = _int(parts[0]), _int(parts[1])
    if not (2 <= a <= 9 and 2 <= b <= 9):
        return None
    t = _row("mul", 3, "Сколько будет %d × %d? Напиши число." % (a, b), a * b,
             "Умножение — это несколько раз по столько: %d × %d — по %d взять %d раз. Числа можно менять местами: %d × %d = %d × %d." % (a, b, b, a, a, b, b, a),
             "%d × %d = %d." % (a, b, a * b))
    t["id"] = "gen-mul-%d-%d" % (a, b)
    return _checked(t, "%d*%d" % (a, b))


def _div(*parts):
    if len(parts) != 2:
        return None
    a, b = _int(parts[0]), _int(parts[1])
    if b < 2 or a < b * 2 or a % b != 0 or a // b > 9:
        return None
    q = a // b
    t = _row("div", 3, "Сколько будет %d ÷ %d? Напиши число." % (a, b),
             q,
             "Деление обратно умножению: подбери число, которое при умножении на делитель даст делимое.",
             "%d ÷ %d = %d, потому что %d × %d = %d." % (a, b, q, b, q, a))
    t["id"] = "gen-div-%d-%d" % (a, b)
    return _checked(t, "%d//%d" % (a, b))


def _ord(*parts):
    if len(parts) != 3:
        return None
    a, b, c = _int(parts[0]), _int(parts[1]), _int(parts[2])
    if not (2 <= b <= 9 and 2 <= c <= 9):
        return None
    d = a - b * c
    if not (1 <= d <= 30):
        return None
    t = _row("ord", 3, "Сколько будет %d − %d × %d? Напиши число." % (a, b, c), d,
             "Порядок действий: сначала умножение и деление, потом сложение и вычитание.",
             "Сначала умножение: %d × %d = %d. Потом вычитание: %d − %d = %d." % (b, c, b * c, a, b * c, d))
    t["id"] = "gen-ord-%d-%d-%d" % (a, b, c)
    return _checked(t, "%d-%d*%d" % (a, b, c))


def _num(n):
    """Число для условия и разбора: классы через неразрывный пробел, как в учебнике и в статике
    («45 678», «100 000»); четырёхзначные — слитно («7000»)."""
    return "{:,}".format(n).replace(",", "\u00a0") if n >= 10000 else str(n)


def _add4(*parts):
    if len(parts) != 2:
        return None
    a, b = _int(parts[0]), _int(parts[1])
    if not (1000 <= a <= 9999 and 1000 <= b <= 9999) or a + b > 9999:
        return None
    t = _row("add4", 4, "Сколько будет %s + %s? Напиши число." % (_num(a), _num(b)), a + b,
             "Складывай по разрядам: единицы к единицам, десятки к десяткам. Не забудь перенос через десяток.",
             "%s + %s = %s. Проверка: %s − %s = %s — сходится." % (
                 _num(a), _num(b), _num(a + b), _num(a + b), _num(b), _num(a)))
    t["id"] = "gen-add4-%d-%d" % (a, b)
    return _checked(t, "%d+%d" % (a, b))


def _sub4(*parts):
    if len(parts) != 2:
        return None
    a, b = _int(parts[0]), _int(parts[1])
    if not (2000 <= a <= 9999 and 1000 <= b < a):
        return None
    t = _row("sub4", 4, "Сколько будет %s − %s? Напиши число." % (_num(a), _num(b)), a - b,
             "Вычитай по разрядам. Если в разряде не хватает — занимай десяток у старшего.",
             "%s − %s = %s. Проверка: %s + %s = %s — сходится." % (
                 _num(a), _num(b), _num(a - b), _num(a - b), _num(b), _num(a)))
    t["id"] = "gen-sub4-%d-%d" % (a, b)
    return _checked(t, "%d-%d" % (a, b))


def _mul2(*parts):
    if len(parts) != 2:
        return None
    a, b = _int(parts[0]), _int(parts[1])
    if not (12 <= a <= 99 and 2 <= b <= 9):
        return None
    t = _row("mul2", 4, "Сколько будет %d × %d? Напиши число." % (a, b), a * b,
             "Умножай по разрядам: единицы, потом десятки, потом сложи результаты.",
             "%d × %d: %d × %d = %d, %d × %d = %d, вместе %d + %d = %d." % (
                 a, b, a // 10 * 10, b, a // 10 * 10 * b, a % 10, b, a % 10 * b,
                 a // 10 * 10 * b, a % 10 * b, a * b))
    t["id"] = "gen-mul2-%d-%d" % (a, b)
    return _checked(t, "%d*%d" % (a, b))


def _rem(*parts):
    if len(parts) != 2:
        return None
    a, b = _int(parts[0]), _int(parts[1])
    if not (20 <= a <= 99 and 3 <= b <= 9):
        return None
    q, r = divmod(a, b)
    if r == 0:
        return None
    t = _row("rem", 4, "Чему равен остаток от деления %d на %d? Напиши число." % (a, b), r,
             "Раздели с остатком: подбери наибольшее число, которое умножить на %d и не превысить %d. Остаток всегда меньше делителя." % (b, a),
             "%d = %d × %d + %d. Остаток — %d, он меньше делителя %d." % (a, b, q, r, r, b))
    t["id"] = "gen-rem-%d-%d" % (a, b)
    return _checked(t, "%d-%d*%d" % (a, b, q))


def _add6(*parts):
    if len(parts) != 2:
        return None
    a, b = _int(parts[0]), _int(parts[1])
    if not (10000 <= a <= 899999 and 10000 <= b <= 999999) or a + b > 1000000:
        return None
    t = _row("add6", 4, "Сколько будет %s + %s? Напиши число." % (_num(a), _num(b)), a + b,
             "Складывай по разрядам, начиная с единиц. Если в разряде получилось десять или больше — "
             "единицу переносим в следующий разряд.",
             "%s + %s = %s. Проверка вычитанием: %s − %s = %s — получилось первое слагаемое, значит верно." % (
                 _num(a), _num(b), _num(a + b), _num(a + b), _num(b), _num(a)))
    t["id"] = "gen-add6-%d-%d" % (a, b)
    return _checked(t, "%d+%d" % (a, b))


def _sub6(*parts):
    if len(parts) != 2:
        return None
    a, b = _int(parts[0]), _int(parts[1])
    if not (20000 <= a <= 1000000 and 10000 <= b < a):
        return None
    t = _row("sub6", 4, "Сколько будет %s − %s? Напиши число." % (_num(a), _num(b)), a - b,
             "Вычитай по разрядам, начиная с единиц. Если в разряде не хватает — займём единицу у старшего разряда.",
             "%s − %s = %s. Проверка сложением: %s + %s = %s — получилось уменьшаемое, значит верно." % (
                 _num(a), _num(b), _num(a - b), _num(a - b), _num(b), _num(a)))
    t["id"] = "gen-sub6-%d-%d" % (a, b)
    return _checked(t, "%d-%d" % (a, b))


def _mul22(*parts):
    """Умножение на двузначное: разбор по разрядам второго множителя."""
    if len(parts) != 2:
        return None
    a, b = _int(parts[0]), _int(parts[1])
    if not (12 <= a <= 99 and 12 <= b <= 99):
        return None
    tens, ones = b // 10 * 10, b % 10
    if ones:
        explain = ("%d × %d = %d. По разрядам: сначала умножаем на десятки, %d × %d = %d, потом на единицы, "
                   "%d × %d = %d. Складываем: %d + %d = %d." % (
                       a, b, a * b, a, tens, a * tens, a, ones, a * ones, a * tens, a * ones, a * b))
    else:
        explain = "%d × %d = %d. Второй множитель — круглые десятки: умножаем первое число на десятки." % (
            a, b, a * b)
    t = _row("mul22", 4, "Сколько будет %d × %d? Напиши число." % (a, b), a * b,
             "Умножай по частям: сначала на десятки второго числа, потом на его единицы. Результаты сложи.",
             explain)
    t["id"] = "gen-mul22-%d-%d" % (a, b)
    return _checked(t, "%d*%d" % (a, b))


def _div2(*parts):
    """Деление на двузначное нацело: gen-div2-A-B, ответ — частное."""
    if len(parts) != 2:
        return None
    a, b = _int(parts[0]), _int(parts[1])
    if not 12 <= b <= 25 or a % b or not 12 <= a // b <= 40:
        return None
    q = a // b
    t = _row("div2", 4, "Сколько будет %d ÷ %d? Напиши число." % (a, b), q,
             "Деление проверяют умножением. Подбирай ответ: сначала примерно, потом проверь, умножив делитель.",
             "%d ÷ %d = %d. Проверка: %d × %d = %d." % (a, b, q, b, q, a))
    t["id"] = "gen-div2-%d-%d" % (a, b)
    return _checked(t, "%d//%d" % (a, b))


MOTION_SPEEDS = (40, 50, 60, 70, 80)   # км/ч
MOTION_TIMES = (2, 3, 4, 5)            # часы
MOTION_KINDS = ("s", "t", "v")         # что ищем: расстояние, время, скорость
_MOTION_WHO = ("Автомобиль", "Автобус", "Поезд", "Грузовик", "Мотоциклист")


def _hours(n):
    """«2 часа», «5 часов» — для текста задач."""
    return "%d %s" % (n, "часа" if n in (2, 3, 4) else "часов")


def _motion(*parts):
    """Задача на движение gen-motion-k-V-T: s = v × t, целые."""
    if len(parts) != 3:
        return None
    k = parts[0]
    if k not in MOTION_KINDS:
        return None
    v, t = _int(parts[1]), _int(parts[2])
    if v not in MOTION_SPEEDS or t not in MOTION_TIMES:
        return None
    s = v * t
    who = _MOTION_WHO[(v // 10 + t) % len(_MOTION_WHO)]
    if k == "s":
        prompt = "%s ехал со скоростью %d км/ч %s. Какое расстояние в километрах он проехал? Напиши число." % (
            who, v, _hours(t))
        hint = "Чтобы найти расстояние, умножь скорость на время."
        explain = "Расстояние — это скорость, умноженная на время: %d × %d = %d. Ответ: %d км." % (v, t, s, s)
        answer, expr = s, "%d*%d" % (v, t)
    elif k == "t":
        prompt = "%s ехал со скоростью %d км/ч и проехал %d км. Сколько часов он был в пути? Напиши число." % (
            who, v, s)
        hint = "Чтобы найти время, раздели расстояние на скорость."
        explain = "Время — это расстояние, делённое на скорость: %d ÷ %d = %d. Ответ: %s." % (s, v, t, _hours(t))
        answer, expr = t, "%d//%d" % (s, v)
    else:
        prompt = "%s проехал %d км за %s. С какой скоростью в км/ч он ехал? Напиши число." % (who, s, _hours(t))
        hint = "Чтобы найти скорость, раздели расстояние на время."
        explain = "Скорость — это расстояние, делённое на время: %d ÷ %d = %d. Ответ: %d км/ч." % (s, t, v, v)
        answer, expr = v, "%d//%d" % (s, t)
    task = _row("motion", 4, prompt, answer, hint, explain)
    task["id"] = "gen-motion-%s-%d-%d" % (k, v, t)
    return _checked(task, expr)


# Перевод единиц: во что (предложный падеж, ед. и мн. число), что ищем, во сколько раз больше, пределы N,
# краткие названия единиц. Подсказки — словами, без цифр, чтобы не подсказать ответ.
UNITS = {
    "km2m": {"in_unit": ("километре", "километрах"), "what": "метров", "ratio": 1000, "n": (2, 12),
             "short": ("км", "м"), "hint": "В одном километре тысяча метров."},
    "kg2g": {"in_unit": ("килограмме", "килограммах"), "what": "граммов", "ratio": 1000, "n": (2, 12),
             "short": ("кг", "г"), "hint": "В одном килограмме тысяча граммов."},
    "t2kg": {"in_unit": ("тонне", "тоннах"), "what": "килограммов", "ratio": 1000, "n": (1, 5),
             "short": ("т", "кг"), "hint": "В одной тонне тысяча килограммов."},
    "h2min": {"in_unit": ("часе", "часах"), "what": "минут", "ratio": 60, "n": (2, 10),
              "short": ("ч", "мин"), "hint": "В одном часе шестьдесят минут."},
    "m2dm": {"in_unit": ("квадратном метре", "квадратных метрах"), "what": "квадратных дециметров", "ratio": 100,
             "n": (1, 5), "short": ("м²", "дм²"), "hint": "В одном квадратном метре сто квадратных дециметров."},
}


def _units(*parts):
    """Перевод единиц gen-units-KIND-N: ответ — та же величина в меньших единицах."""
    if len(parts) != 2:
        return None
    u = UNITS.get(parts[0])
    if not u:
        return None
    n = _int(parts[1])
    if not u["n"][0] <= n <= u["n"][1]:
        return None
    big, small = u["short"]
    value = n * u["ratio"]
    form = u["in_unit"][0 if n == 1 else 1]
    t = _row("units", 4, "Сколько %s в %d %s? Напиши число." % (u["what"], n, form), value, u["hint"],
             "В 1 %s %d %s, значит %d %s = %d %s." % (big, u["ratio"], small, n, big, value, small))
    t["id"] = "gen-units-%s-%d" % (parts[0], n)
    return _checked(t, "%d*%d" % (n, u["ratio"]))


FRAC_DENOMINATORS = (2, 3, 4, 5, 10)


def _frac(*parts):
    """Найти K/N от NUM: gen-frac-K-N-NUM."""
    if len(parts) != 3:
        return None
    k, n, num = _int(parts[0]), _int(parts[1]), _int(parts[2])
    if n not in FRAC_DENOMINATORS or not 1 <= k < n or not 12 <= num <= 120 or num % n:
        return None
    one = num // n
    explain = "Одна доля: %d ÷ %d = %d." % (num, n, one)
    if k > 1:
        explain += " Таких долей %d, значит %d × %d = %d." % (k, one, k, one * k)
    t = _row("frac", 4, "Найди %d/%d от %d. Напиши число." % (k, n, num), one * k,
             "Сначала найди одну долю: раздели число на знаменатель (то, что под чертой). "
             "Потом возьми столько долей, сколько в числителе (над чертой).", explain)
    t["id"] = "gen-frac-%d-%d-%d" % (k, n, num)
    return _checked(t, "%d*%d//%d" % (num, k, n))


def _rect(*parts):
    """Стороны прямоугольника из id gen-peri-L-W / gen-area-L-W: длина и ширина, 3 <= W < L <= 20."""
    if len(parts) != 2:
        return None
    length, width = _int(parts[0]), _int(parts[1])
    return (length, width) if 3 <= width < length <= 20 else None


def _peri(*parts):
    rect = _rect(*parts)
    if not rect:
        return None
    length, width = rect
    p = 2 * (length + width)
    t = _row("peri", 4, "Длина прямоугольника %d см, ширина %d см. Чему равен периметр в сантиметрах? "
             "Напиши число." % (length, width), p,
             "Периметр — сумма длин всех сторон. У прямоугольника две длины и две ширины.",
             "Длина и ширина вместе: %d + %d = %d. Таких пар две, поэтому умножаем на два: %d × 2 = %d. "
             "Периметр — %d см." % (length, width, length + width, length + width, p, p))
    t["id"] = "gen-peri-%d-%d" % (length, width)
    return _checked(t, "2*(%d+%d)" % (length, width))


def _area(*parts):
    rect = _rect(*parts)
    if not rect:
        return None
    length, width = rect
    t = _row("area", 4, "Длина прямоугольника %d см, ширина %d см. Чему равна площадь в квадратных сантиметрах? "
             "Напиши число." % (length, width), length * width,
             "Площадь прямоугольника — это длина, умноженная на ширину.",
             "Площадь = длина × ширина: %d × %d = %d. Площадь — %d см²." % (length, width, length * width, length * width))
    t["id"] = "gen-area-%d-%d" % (length, width)
    return _checked(t, "%d*%d" % (length, width))


def _rud(*parts):
    """Словарное слово: вставь букву, которую нельзя проверить ударением."""
    if len(parts) != 1:
        return None
    word = parts[0]
    if word not in RU_BY_WORD:
        return None
    grade = RU_WORD_GRADE[word]
    idx, bad = RU_BY_WORD[word][1], RU_BY_WORD[word][2]
    letter = word[idx]
    if letter == bad:
        return None
    t = _row("rud", grade, "Вставь пропущенную букву: %s?%s. Нажми на правильную букву." % (word[:idx], word[idx + 1:]),
             letter,
             "Словарное слово: букву нельзя проверить ударением. Сомневаешься — вспомни, как слово писали в учебнике, и запомни.",
             "%s — словарное слово: пишем «%s» (%s). Его написание надо запомнить." % (word.capitalize(), letter, (word[:idx] + "«%s»" % letter + word[idx + 1:])),
             subject="russian")
    t["choices"] = [letter, bad]
    t["id"] = "gen-rud-%s" % word
    return t


# ------------------------------------------------------- русский язык 4 класса: банки в primary_ru_banks

_NEND_HINT = {
    2: "«Нет» требует родительного падежа: нет (кого? чего?).",
    3: "Предлог «к» требует дательного падежа: к (кому? чему?).",
    4: "«Вижу» требует винительного падежа: вижу (кого? что?). Подумай, слово отвечает на вопрос «кто?» "
       "или «что?» — от этого зависит окончание.",
    5: "Предлог «перед» требует творительного падежа: перед (кем? чем?).",
    6: "«Думаю о» требует предложного падежа: думаю (о ком? о чём?).",
}
_AEND_HINT = ("Сначала определи падеж и род существительного — по слову-помощнику и его окончанию. "
              "Прилагательное должно стоять в том же роде и падеже, что и существительное.")
_GENDER_NAME = ("мужской", "женский", "средний")
_CONJ_HINT = ("Сначала определи спряжение: глаголы на -ить — II спряжение, а некоторые глаголы на -ать и -еть — "
              "исключения, они тоже II спряжения. Потом вспомни окончание нужного лица и числа.")
# окончания спряжения по формам: [спряжение][(число − 1) × 3 + лицо − 1]
_CONJ_END = {1: ("-у или -ю", "-ешь", "-ет", "-ем", "-ете", "-ут или -ют"),
             2: ("-у или -ю", "-ишь", "-ит", "-им", "-ите", "-ат или -ят")}
_SUBJECTS = (("я", "мы"), ("ты", "вы"), ("он", "они"))     # [лицо − 1][число]


def _key(s):
    """Сравнение форм как в primary.norm (ё → е, без регистра); сам primary сюда импортировать нельзя — круг."""
    return s.lower().replace("ё", "е")


def _two_others(forms, correct, start):
    """Две разные настоящие формы того же слова, не совпадающие с верной, по кругу от start. Меньше двух — None."""
    uniq = []
    for f in forms:
        if _key(f) != _key(correct) and all(_key(f) != _key(u) for u in uniq):
            uniq.append(f)
    return (uniq[start % len(uniq)], uniq[(start + 1) % len(uniq)]) if len(uniq) >= 2 else None


def _buttons(correct, wrong, pos):
    """Три кнопки: верная форма на позиции pos, остальные — неверные."""
    out = list(wrong)
    out.insert(pos % 3, correct)
    return out


def _case_frame(case, form=None, following=""):
    """Рамка падежного задания: слово-помощник, вопрос и место для слова.
    form — форма, которая стоит сразу после предлога (для него «о/об» зависит от её первой буквы),
    following — существительное, которое стоит после прилагательного. Без form предлог в текст
    не пишем (для существительного его мы не знаем, пока не выбрали форму), но вопрос — с предлогом.
    Возвращает (вопрос с предлогом, текст до слова, текст после)."""
    _, question, helper, prep = CASES[case]
    ask_prep = prep                                   # в вопросе предлог всегда «о»: «о ком? о чём?»
    if prep and form:
        prep = "об" if form[0].lower() in "аоэиуы" else "о"
    return ((ask_prep + " " if ask_prep else "") + question,
            helper + " " + (prep + " " if prep and form else ""), (" " + following if following else ""))


def _nend(*parts):
    """Падежное окончание существительного: gen-nend-I-C (I — слово в банке, C — падеж 2..6). Выбор из 3 форм."""
    if len(parts) != 2:
        return None
    i, case = _int(parts[0]), _int(parts[1])
    if not 0 <= i < len(NOUNS) or not 2 <= case <= 6:
        return None
    word, gender, decl, animate, stem, forms = NOUNS[i]
    correct = forms[case - 1]
    # неверные кнопки — настоящие формы этого же слова в других падежах, по кругу от следующего падежа
    wrong = _two_others([forms[c % 6] for c in range(case, case + 6)], correct, i)
    if not wrong:
        return None
    question, lead, _ = _case_frame(case)
    _, full_lead, _ = _case_frame(case, form=correct)
    ending = correct[len(stem):] if correct.startswith(stem) else ""
    end_text = "окончание -%s" % ending if ending not in ("", "ь") else "окончание нулевое"
    if case == 4 and _key(correct) == _key(forms[1]):
        end_text += " (у одушевлённых существительных винительный похож на родительный)"
    elif case == 4 and _key(correct) == _key(forms[0]):
        end_text += " (винительный совпадает с именительным)"
    t = _row("nend", 4, "Выбери верную форму слова «%s»: %s… (%s)?" % (word, lead, question), correct,
             "%s Это слово %d-го склонения — вспомни его окончание в этом падеже." % (_NEND_HINT[case], decl),
             "Верно: %s%s. Это %s падеж (%s %s). Слово «%s» — %d-го склонения, %s." % (
                 full_lead, correct, CASES[case][0], CASES[case][2], question, word, decl, end_text),
             subject="russian")
    t["choices"] = _buttons(correct, wrong, i + case)
    t["id"] = "gen-nend-%d-%d" % (i, case)
    return t


def _aend(*parts):
    """Падежное окончание прилагательного: gen-aend-I-G-C (I — прилагательное, G 0/1/2 — м/ж/с, C — падеж 2..6).
    Род и падеж задаёт подходящее по смыслу неодушевлённое существительное того же рода из банка: «к … полю».
    Выбор из 3."""
    if len(parts) != 3:
        return None
    i, g, case = _int(parts[0]), _int(parts[1]), _int(parts[2])
    if not 0 <= i < len(ADJECTIVES) or not 0 <= g <= 2 or not 2 <= case <= 6:
        return None
    word, stem, _, noun_names = ADJECTIVES[i]
    forms = adjective_forms(i)
    correct = forms[g][case - 1]
    noun_form = NOUN_BY_NAME[noun_names[GENDERS[g]][(i * 5 + case) % len(noun_names[GENDERS[g]])]][5][case - 1]
    # неверные: другая падежная форма того же рода + тот же падеж в другом роде (если форма отличается)
    same = _two_others([forms[g][c % 6] for c in range(case, case + 6)], correct, i + case)
    if not same:
        return None
    cross = [forms[gg][case - 1] for gg in range(3) if gg != g
             and _key(forms[gg][case - 1]) != _key(correct) and _key(forms[gg][case - 1]) != _key(same[0])]
    wrong = [same[0], cross[(i + case) % len(cross)] if cross else same[1]]
    if len({_key(w) for w in wrong}) != 2:
        return None
    question, lead, after = _case_frame(case, form=correct, following=noun_form)
    change = ("его форма совпадает с начальной — %s" % correct if correct == word else "%s → %s" % (word, correct))
    t = _row("aend", 4, "Выбери верную форму слова «%s»: %s…%s (%s)?" % (word, lead, after, question), correct,
             _AEND_HINT,
             "Верно: %s%s%s. «%s» — %s падеж (%s %s), %s род. Прилагательное стоит в том же роде и падеже, "
             "что и существительное: %s, окончание -%s." % (lead, correct, after, noun_form, CASES[case][0],
                                                         CASES[case][2], question, _GENDER_NAME[g], change,
                                                         correct[len(stem):]),
             subject="russian")
    t["choices"] = _buttons(correct, wrong, i * 2 + case + g)
    t["id"] = "gen-aend-%d-%d-%d" % (i, g, case)
    return t


def _conj(*parts):
    """Спряжение глагола: gen-conj-I-P-N (I — глагол в банке, P — лицо 1..3, N — 0 ед. ч. / 1 мн. ч.). Выбор из 3:
    верная форма, та же основа с окончанием другого спряжения и настоящая форма другого лица в том же числе."""
    if len(parts) != 3:
        return None
    i, person, number = _int(parts[0]), _int(parts[1]), _int(parts[2])
    if not 0 <= i < len(VERBS) or not 1 <= person <= 3 or not 0 <= number <= 1:
        return None
    infinitive, conj, why, forms, classic = VERBS[i]
    k = number * 3 + person - 1
    correct = forms[k]
    who = _SUBJECTS[person - 1][number]
    same_number = [forms[number * 3 + q] for q in range(3) if q != person - 1]
    if classic[k] and _key(classic[k]) != _key(correct):
        wrong = [classic[k], same_number[i % 2]]
    else:
        wrong = same_number[i % 2:] + same_number[:i % 2]
    if len({_key(w) for w in wrong} | {_key(correct)}) != 3:
        return None
    t = _row("conj", 4, "Выбери верную форму глагола «%s»: %s …?" % (infinitive, who), correct, _CONJ_HINT,
             "Верно: %s %s. «%s» — %s. В форме «%s» окончание %s." % (who, correct, infinitive, why, correct, _CONJ_END[conj][k]),
             subject="russian")
    t["choices"] = _buttons(correct, wrong, i + person + number)
    t["id"] = "gen-conj-%d-%d-%d" % (i, person, number)
    return t


def _card(kind, bank, parts, subject="russian"):
    """Задание из готовой карточки банка: gen-<вид>-I (I — карточка).
    Карточки русского языка — 5 полей (задание, кнопки, ответ, подсказка, разбор); литературного чтения — 6,
    первое поле type (вид вопроса: text, author, genre, hero, word, moral, order) в условие не попадает —
    сохраняем его в qtype (в public() его нет), по нему можно отбирать вопросы нужного вида."""
    if len(parts) != 1:
        return None
    i = _int(parts[0])
    if not 0 <= i < len(bank):
        return None
    card = bank[i]
    if len(card) == 6:
        qtype, prompt, choices, answer, hint, explain = card
    else:
        qtype = None
        prompt, choices, answer, hint, explain = card
    if answer not in choices:
        return None
    t = _row(kind, 4, prompt, answer, hint, explain, subject=subject)
    t["choices"] = list(choices)
    if qtype == "odd":
        t["format"] = "odd"
    if qtype:
        t["qtype"] = qtype
    t["id"] = "gen-%s-%d" % (kind, i)
    return t


def _pron(*parts):
    """Местоимения: gen-pron-I — личные, притяжательные, изменение по падежам."""
    return _card("pron", PRONOUNS, parts)


def _syn(*parts):
    """Синтаксис: gen-syn-I — подлежащее, сказуемое, вид по цели высказывания."""
    return _card("syn", SYNTAX, parts)


GEN = {"mul": _mul, "div": _div, "ord": _ord, "add4": _add4, "sub4": _sub4, "add6": _add6, "sub6": _sub6,
       "mul2": _mul2, "mul22": _mul22, "div2": _div2, "rem": _rem, "units": _units, "motion": _motion,
       "frac": _frac, "peri": _peri, "area": _area, "rud": _rud,
       "nend": _nend, "aend": _aend, "conj": _conj, "pron": _pron, "syn": _syn}


def task_by_id(task_id):
    """Собирает задание из id. Неизвестный или некорректный id — None (маршрут даст 404)."""
    if not task_id or not task_id.startswith("gen-"):
        return None
    parts = task_id.split("-")
    if len(parts) < 3 or parts[1] not in GEN:
        return None
    try:
        task = GEN[parts[1]](*parts[2:])
    except (ValueError, TypeError):
        return None
    return task if task and task["id"] == task_id else None


def has_kinds(grade, subject):
    return (grade, subject) in KINDS_BY_SUBJECT


def count_solved(done, grade, subject):
    """Сколько решённых id относятся к генераторам предмета (для баланса в плане дня)."""
    prefixes = tuple("gen-%s-" % k for k in KINDS_BY_SUBJECT.get((grade, subject), ()))
    return sum(1 for d in done if d.startswith(prefixes))


def _r_nend(r, grade):
    return _nend(str(r.randrange(len(NOUNS))), str(r.randint(2, 6)))


def _r_aend(r, grade):
    return _aend(str(r.randrange(len(ADJECTIVES))), str(r.randrange(3)), str(r.randint(2, 6)))


def _r_conj(r, grade):
    return _conj(str(r.randrange(len(VERBS))), str(r.randint(1, 3)), str(r.randint(0, 1)))


def _r_pron(r, grade):
    return _pron(str(r.randrange(len(PRONOUNS))))


def _r_syn(r, grade):
    return _syn(str(r.randrange(len(SYNTAX))))


def _r_rud(r, grade):
    return _rud(r.choice(RU_WORDS[grade])[0])


def _r_div(r, grade):
    b = r.randint(2, 9)
    return _div(str(b * r.randint(2, 9)), str(b))


def _r_ord(r, grade):
    b, c = r.randint(2, 9), r.randint(2, 9)
    return _ord(str(b * c + r.randint(1, 30)), str(b), str(c))


def _r_sub4(r, grade):
    a = r.randint(2000, 9999)
    return _sub4(str(a), str(r.randint(1000, a - 1)))


def _r_add6(r, grade):
    a = r.randint(10000, 899999)
    return _add6(str(a), str(r.randint(10000, min(999999, 1000000 - a))))


def _r_sub6(r, grade):
    a = r.randint(20000, 1000000)
    return _sub6(str(a), str(r.randint(10000, a - 1)))


def _r_div2(r, grade):
    b = r.randint(12, 25)
    return _div2(str(b * r.randint(12, 40)), str(b))


def _r_rem(r, grade):
    return _rem(str(r.randint(20, 99)), str(r.randint(3, 9)))


def _r_motion(r, grade):
    return _motion(r.choice(MOTION_KINDS), str(r.choice(MOTION_SPEEDS)), str(r.choice(MOTION_TIMES)))


def _r_units(r, grade):
    kind = r.choice(tuple(UNITS))
    return _units(kind, str(r.randint(*UNITS[kind]["n"])))


def _r_frac(r, grade):
    n = r.choice(FRAC_DENOMINATORS)
    # число — кратное знаменателю, от 12 до 120
    return _frac(str(r.randint(1, n - 1)), str(n), str(n * r.randint(-(-12 // n), 120 // n)))


def _r_rect(r, grade):
    length = r.randint(4, 20)
    return str(length), str(r.randint(3, length - 1))


# Как выбрать случайные параметры вида: вид → (random, класс) → задание или None.
_RANDOM = {
    "rud": _r_rud,
    "nend": _r_nend,
    "aend": _r_aend,
    "conj": _r_conj,
    "pron": _r_pron,
    "syn": _r_syn,
    "mul": lambda r, g: _mul(str(r.randint(2, 9)), str(r.randint(2, 9))),
    "div": _r_div,
    "ord": _r_ord,
    "add4": lambda r, g: _add4(str(r.randint(1000, 8999)), str(r.randint(1000, 9999))),
    "sub4": _r_sub4,
    "add6": _r_add6,
    "sub6": _r_sub6,
    "mul2": lambda r, g: _mul2(str(r.randint(12, 99)), str(r.randint(2, 9))),
    "mul22": lambda r, g: _mul22(str(r.randint(12, 99)), str(r.randint(12, 99))),
    "div2": _r_div2,
    "rem": _r_rem,
    "units": _r_units,
    "motion": _r_motion,
    "frac": _r_frac,
    "peri": lambda r, g: _peri(*_r_rect(r, g)),
    "area": lambda r, g: _area(*_r_rect(r, g)),
}


# ------------------------------------------------------- литературное чтение 4 класса: банки в primary_lit_banks

def _lit_gen(kind, bank):
    """Сборщик вида литературного чтения: gen-<вид>-I — карточка I банка (класс 4, subject reading)."""
    def gen(*parts):
        return _card(kind, bank, parts, subject="reading")
    return gen


def _lit_random(kind, bank):
    """Случайная карточка банка — для _RANDOM: вид → (random, класс) → задание или None."""
    def random_card(r, grade):
        return _card(kind, bank, (str(r.randrange(len(bank))),), subject="reading")
    return random_card


def _register_lit_kinds():
    """Каждый банк литературного чтения — вид генератора: тема, сборщик заданий и случайный выбор.
    Новый раздел учебника добавляется только записью в BANKS — здесь он подхватывается сам."""
    for kind, bank in LIT_BANKS.items():
        TOPICS[kind] = LIT_SECTION_TITLES[kind]
        GEN[kind] = _lit_gen(kind, bank)
        _RANDOM[kind] = _lit_random(kind, bank)


_register_lit_kinds()


def make_random(grade, subject="math", exclude=(), tries=12, kinds=None, rng=None):
    """Случайный нерешённый вариант предмета. exclude — уже решённые и текущий id.
    kinds — если задан, выбирать только из этих видов (например, виды выбранной темы):
    берём пересечение с тем, что доступно для класса и предмета. rng — для повторяемого набора."""
    import random
    if rng is None:
        rng = random
    avail = KINDS_BY_SUBJECT.get((grade, subject), ())
    if kinds is None:
        wanted = avail
    else:
        wanted = (kinds,) if isinstance(kinds, str) else kinds
    pool = tuple(k for k in dict.fromkeys(wanted) if k in avail and k in _RANDOM)
    if not pool:
        return None
    for _ in range(tries):
        task = _RANDOM[rng.choice(pool)](rng, grade)
        if task and task["id"] not in exclude:
            return task
    # Случайные попытки могли не попасть в оставшиеся карточки банка (литературное чтение):
    # тогда ищем нерешённую карточку перебором, чтобы не уйти из выбранной темы раньше времени.
    bank_kinds = [k for k in pool if k in LIT_BANKS]
    if bank_kinds:
        left = [_card(k, LIT_BANKS[k], (str(i),), subject="reading")
                for k in bank_kinds for i in range(len(LIT_BANKS[k]))]
        left = [t for t in left if t and t["id"] not in exclude]
        if left:
            return rng.choice(left)
    return None


def _check_curriculum_kinds():
    """Каждый вид темы из реестра должен собираться, уметь выпадать случайно и принадлежать генератору
    класса и предмета этой темы — виды 4 класса в 3 класс не попадают. Тема только из статики (kinds
    пустые) проверяется в curriculum._validate."""
    from . import curriculum
    missing = []
    for topic in curriculum.TOPICS:
        avail = KINDS_BY_SUBJECT.get((topic["grade"], topic["subject"]), ())
        for kind in topic["kinds"]:
            if kind not in GEN or kind not in _RANDOM or kind not in avail:
                missing.append("%s:%s" % (topic["id"], kind))
    if missing:
        raise RuntimeError("вид темы нет в генераторе: " + ", ".join(missing))


_check_curriculum_kinds()
