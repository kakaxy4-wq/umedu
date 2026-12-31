"""Генераторы заданий начальной школы: вариант в id, подсказка до решения, разбор после."""
import random
import re

from test_app import client  # noqa: F401  (фикстура TestClient с временной базой)

from app import primary
from app.content import curriculum, primary_gen
from app.primary import check, get_task, next_open, public

# новые математические виды 4 класса (порядок как в KINDS_BY_SUBJECT)
NEW_MATH = ("add6", "sub6", "mul22", "div2", "motion", "units", "frac", "peri", "area")
# новые русские виды 4 класса — пересчёт по банкам отдельно, в test_primary_ru_gen.py
NEW_RU = ("nend", "aend", "conj", "pron", "syn")


def _new_math_variants():
    """По 120 случайных вариантов (не меньше 30 разных id) каждого нового вида 4 класса, seed фиксирован."""
    out = []
    for i, kind in enumerate(NEW_MATH):
        random.seed(700000 + i)
        out += [primary_gen.make_random(4, "math", kinds=(kind,)) for _ in range(120)]
    return out


def _all_variants():
    """По несколько случайных вариантов каждого вида для 3 и 4 класса."""
    out = []
    for grade in (3, 4):
        for seed in range(40):
            random.seed(grade * 1000 + seed)
            t = primary_gen.make_random(grade)
            assert t, (grade, seed)
            out.append(t)
        for seed in range(40):
            random.seed(500000 + grade * 1000 + seed)
            t = primary_gen.make_random(grade, "russian")
            assert t, (grade, seed)
            out.append(t)
    return out + _new_math_variants()


def _int(s):
    return int(s)


def _recompute(kind, parts):
    """Независимый пересчёт ответа по id: числа из id и школьная формула, заодно проверяем пределы."""
    n = [int(p) for p in parts if p.isdigit()]
    if kind == "add6":
        a, b = n
        assert 10000 <= a <= 899999 and 10000 <= b <= 999999 and a + b <= 1000000, parts
        return a + b
    if kind == "sub6":
        a, b = n
        assert 20000 <= a <= 1000000 and 10000 <= b < a, parts
        return a - b
    if kind == "mul22":
        assert 12 <= n[0] <= 99 and 12 <= n[1] <= 99, parts
        return n[0] * n[1]
    if kind == "div2":
        q, r = divmod(n[0], n[1])
        assert 12 <= n[1] <= 25 and r == 0 and 12 <= q <= 40, parts
        return q
    if kind == "motion":
        what, v, t = parts[0], n[0], n[1]
        assert what in ("s", "t", "v") and v in (40, 50, 60, 70, 80) and t in (2, 3, 4, 5), parts
        return {"s": v * t, "t": t, "v": v}[what]
    if kind == "units":
        unit = {"km2m": (1000, 2, 12), "kg2g": (1000, 2, 12), "t2kg": (1000, 1, 5), "h2min": (60, 2, 10),
                "m2dm": (100, 1, 5)}[parts[0]]
        assert unit[1] <= n[0] <= unit[2], parts
        return n[0] * unit[0]
    if kind == "frac":
        k, d, num = n
        assert d in (2, 3, 4, 5, 10) and 1 <= k < d and 12 <= num <= 120 and num % d == 0, parts
        return num // d * k
    assert kind in ("peri", "area"), kind
    length, width = n
    assert 3 <= width < length <= 20, parts
    return 2 * (length + width) if kind == "peri" else length * width


def _kind_of(task):
    return task["id"].split("-")[1]


def _check_new_math_task(t):
    """Всё, что должно выполняться для любого нового задания 4 класса: детерминизм, ответ, подсказка."""
    kind = _kind_of(t)
    assert primary_gen.task_by_id(t["id"]) == t and get_task(t["id"]) == t, t["id"]
    assert t["grade"] == 4 and t["subject"] == "math" and t["choices"] == [] and t["topic"] == primary_gen.TOPICS[kind]
    assert t["accept"] == [str(_recompute(kind, t["id"].split("-")[2:]))], t["id"]
    assert check(t, t["accept"][0]) and not check(t, "___нет___") and not check(t, ""), t["id"]
    assert primary.public(t)["numeric"] and public(t)["hint"] == t["hint"], t["id"]
    assert t["hint"] and primary._mentions(t["explain"], t["accept"][0]), t["id"]   # разбор с ответом (разряды через пробел)
    assert primary.norm(t["hint"]) != primary.norm(t["explain"]), t["id"]
    assert not re.search(r"(?<!\d)%s(?!\d)" % re.escape(t["accept"][0]), t["hint"]), "подсказка раскрывает ответ: " + t["id"]
    assert t["accept"][0] not in primary.hint_for(t), "подсказка после первой ошибки раскрывает ответ: " + t["id"]


def test_task_by_id_deterministic_and_consistent():
    for t in _all_variants():
        again = primary_gen.task_by_id(t["id"])
        assert again == t, t["id"]
        assert t["prompt"] and t["explain"] and t["hint"], t["id"]
        assert check(t, t["accept"][0]), t["id"]
        assert not check(t, "___нет___"), t["id"]
        assert public(t)["hint"] == t["hint"], t["id"]


def test_arithmetic_independent():
    for t in _all_variants():
        parts = t["id"].split("-")
        kind, nums = parts[1], [_int(p) for p in parts[2:] if p.isdigit()]
        if kind == "rud" or kind in NEW_RU:
            continue  # словарные слова и новые русские виды проверяются отдельными тестами
        if kind in NEW_MATH:
            assert t["accept"][0] == str(_recompute(kind, parts[2:])), t["id"]
            continue
        a = nums[0]
        if kind == "mul":
            assert t["accept"][0] == str(a * nums[1])
        elif kind == "div":
            assert a % nums[1] == 0 and t["accept"][0] == str(a // nums[1])
        elif kind == "ord":
            assert t["accept"][0] == str(a - nums[1] * nums[2])
        elif kind == "add4":
            assert t["accept"][0] == str(a + nums[1])
        elif kind == "sub4":
            assert t["accept"][0] == str(a - nums[1])
        elif kind == "mul2":
            assert t["accept"][0] == str(a * nums[1])
        elif kind == "rem":
            r = a % nums[1]
            assert t["accept"][0] == str(r) and 0 < r < nums[1]
        else:
            raise AssertionError("непроверенный вид: " + kind)


def test_bad_ids_return_none():
    for bad in ["gen-", "gen-mul", "gen-mul-x-y", "gen-mul-6", "gen-nope-1-2", "gen-div-7-0",
                "gen-mul-99-99", "gen-rem-6-9", "gen-ord-3-2-9", "gen-add4-9999-9999", "m3-01", ""]:
        assert primary_gen.task_by_id(bad) is None, bad
    assert get_task("m3-01")["id"] == "m3-01"          # статика на месте
    assert get_task("gen-mul-6-7")["accept"][0] == "42"


def test_hint_is_teaching_not_answer():
    for t in _all_variants():
        assert t["hint"], t["id"]
        assert primary.norm(t["hint"]) != primary.norm(t["explain"]), t["id"]
        if not str(t["accept"][0]).isdigit():
            continue  # у выбора буквы обе кнопки и так видны, проверяем только числа
        # ответ не упоминается в подсказке как отдельное число (45 содержит «5», но 5 — не ответ)
        hit = re.search(r"(?<!\d)%s(?!\d)" % re.escape(str(t["accept"][0])), t["hint"])
        assert not hit, "подсказка не должна раскрывать ответ: " + t["id"]


# ---------------------------------------------------------------------- новые математические виды 4 класса

def test_new_math_kinds_random_variants():
    """Не меньше 30 случайных вариантов каждого нового вида (seed фиксирован): пересчёт по id,
    детерминизм, hint без ответа, explain с ответом."""
    per_kind = {}
    for t in _new_math_variants():
        assert _kind_of(t) in NEW_MATH
        per_kind.setdefault(_kind_of(t), set()).add(t["id"])
        _check_new_math_task(t)
    assert set(per_kind) == set(NEW_MATH)
    for kind, ids in per_kind.items():
        assert len(ids) >= 30, (kind, len(ids))


def test_new_math_kinds_exhaustive_small_kinds():
    """Полный перебор видов с небольшим числом вариантов: ни в одном подсказка не раскрывает ответ."""
    ids = ["gen-motion-%s-%d-%d" % (k, v, t) for k in ("s", "t", "v")
           for v in (40, 50, 60, 70, 80) for t in (2, 3, 4, 5)]
    ids += ["gen-units-%s-%d" % (unit, n) for unit, lo, hi in (("km2m", 2, 12), ("kg2g", 2, 12), ("t2kg", 1, 5),
                                                                 ("h2min", 2, 10), ("m2dm", 1, 5))
            for n in range(lo, hi + 1)]
    ids += ["gen-frac-%d-%d-%d" % (k, d, num) for d in (2, 3, 4, 5, 10) for k in range(1, d)
            for num in range(12, 121) if num % d == 0]
    ids += ["gen-%s-%d-%d" % (kind, length, width) for kind in ("peri", "area")
            for length in range(4, 21) for width in range(3, length)]
    assert (len(ids), len(set(ids))) == (807, 807)
    for task_id in ids:
        t = get_task(task_id)
        assert t and t["id"] == task_id, task_id
        _check_new_math_task(t)


def test_new_math_boundary_ids():
    """Границы диапазонов из SPEC: крайние id проходят, за границей — None (маршрут даст 404)."""
    good = {
        "gen-add6-10000-10000": "20000", "gen-add6-899999-100001": "1000000",
        "gen-sub6-20000-10000": "10000", "gen-sub6-1000000-999999": "1",
        "gen-mul22-12-12": "144", "gen-mul22-99-99": "9801",
        "gen-div2-144-12": "12", "gen-div2-1000-25": "40", "gen-div2-600-20": "30",
        "gen-motion-s-40-2": "80", "gen-motion-s-80-5": "400", "gen-motion-t-80-5": "5", "gen-motion-v-50-2": "50",
        "gen-units-km2m-2": "2000", "gen-units-km2m-12": "12000", "gen-units-kg2g-2": "2000", "gen-units-kg2g-12": "12000",
        "gen-units-t2kg-1": "1000", "gen-units-t2kg-5": "5000", "gen-units-h2min-2": "120", "gen-units-h2min-10": "600",
        "gen-units-m2dm-1": "100", "gen-units-m2dm-5": "500",
        "gen-frac-1-2-12": "6", "gen-frac-9-10-120": "108", "gen-frac-4-5-100": "80", "gen-frac-1-3-12": "4",
        "gen-peri-4-3": "14", "gen-peri-20-19": "78", "gen-area-4-3": "12", "gen-area-20-19": "380",
    }
    for task_id, answer in good.items():
        _check_new_math_task(get_task(task_id))
        assert get_task(task_id)["accept"] == [answer], task_id
    bad = [
        "gen-add6-9999-9999", "gen-add6-10000-9999", "gen-add6-900000-10000", "gen-add6-10000-1000000",
        "gen-add6-899999-999999", "gen-add6-10000-10000-1", "gen-add6-10000", "gen-add6-10000-x",
        "gen-sub6-19999-10000", "gen-sub6-1000001-10000", "gen-sub6-20000-9999", "gen-sub6-20000-20000",
        "gen-sub6-20000-20001", "gen-sub6-20000",
        "gen-mul22-11-20", "gen-mul22-100-20", "gen-mul22-20-11", "gen-mul22-20-100", "gen-mul22-20-9", "gen-mul22-101-101",
        "gen-div2-144-11", "gen-div2-144-26", "gen-div2-132-12", "gen-div2-1025-25", "gen-div2-143-13", "gen-div2-0-12",
        "gen-div2-144-0", "gen-div2-144", "gen-div2-144-12-1",
        "gen-motion-s-45-3", "gen-motion-s-30-3", "gen-motion-s-90-3", "gen-motion-s-60-1", "gen-motion-s-60-6",
        "gen-motion-x-60-3", "gen-motion-s-60", "gen-motion-s-60-3-1", "gen-motion-s-60-3-",
        "gen-units-km2m-1", "gen-units-km2m-13", "gen-units-kg2g-1", "gen-units-kg2g-13", "gen-units-t2kg-0", "gen-units-t2kg-6",
        "gen-units-h2min-1", "gen-units-h2min-11", "gen-units-m2dm-0", "gen-units-m2dm-6", "gen-units-m2dm", "gen-units-m2dm-3-4",
        "gen-units-dm2cm-3", "gen-units-km2m-x", "gen-units-km2m-03",
        "gen-frac-0-2-10", "gen-frac-2-2-10", "gen-frac-3-2-10", "gen-frac-1-7-14", "gen-frac-1-1-10", "gen-frac-1-11-22",
        "gen-frac-1-2-11", "gen-frac-1-2-10", "gen-frac-1-2-122", "gen-frac-1-10-15", "gen-frac-1-2-10-3", "gen-frac-1-2",
        "gen-frac-1-0-10", "gen-frac-a-2-10",
        "gen-peri-3-3", "gen-peri-3-4", "gen-peri-4-21", "gen-peri-2-1", "gen-peri-21-20", "gen-peri-4", "gen-peri-4-3-1",
        "gen-peri-4-x",
        "gen-area-5-5", "gen-area-5-6", "gen-area-5-0", "gen-area-0-0", "gen-area-25-5", "gen-area-4-3-1",
        "gen-add6", "gen-sub6", "gen-mul22", "gen-div2", "gen-motion", "gen-units", "gen-frac", "gen-peri", "gen-area",
        "gen-nope-10000-10000",
    ]
    for task_id in bad:
        assert primary_gen.task_by_id(task_id) is None, task_id
        assert get_task(task_id) is None, task_id


def test_new_math_texts_are_child_friendly():
    """Тексты как в статике, разбор — по разрядам, «часа/часов» и падежи единиц согласованы."""
    t = get_task("gen-mul22-47-23")
    assert t["prompt"] == "Сколько будет 47 × 23? Напиши число."          # как m4-01
    assert "47 × 20 = 940" in t["explain"] and "47 × 3 = 141" in t["explain"] and "940 + 141 = 1081" in t["explain"]
    assert get_task("gen-frac-3-4-28")["prompt"] == "Найди 3/4 от 28. Напиши число."   # как m4-12
    assert get_task("gen-units-km2m-5")["prompt"] == "Сколько метров в 5 километрах? Напиши число."   # как m4-18
    assert get_task("gen-units-t2kg-1")["prompt"] == "Сколько килограммов в 1 тонне? Напиши число."   # как m4-22
    assert get_task("gen-units-m2dm-3")["prompt"] == "Сколько квадратных дециметров в 3 квадратных метрах? Напиши число."
    assert "в 1 квадратном метре?" in get_task("gen-units-m2dm-1")["prompt"]
    assert "в 2 тоннах?" in get_task("gen-units-t2kg-2")["prompt"] and "в 5 часах?" in get_task("gen-units-h2min-5")["prompt"]
    t = get_task("gen-motion-s-60-3")
    assert "со скоростью 60 км/ч 3 часа" in t["prompt"] and "Какое расстояние в километрах" in t["prompt"]
    t = get_task("gen-motion-t-50-2")
    assert "со скоростью 50 км/ч и проехал 100 км" in t["prompt"] and "Сколько часов" in t["prompt"]
    assert get_task("gen-motion-v-80-5")["prompt"].endswith("за 5 часов. С какой скоростью в км/ч он ехал? Напиши число.")
    assert get_task("gen-peri-4-3")["prompt"] == (
        "Длина прямоугольника 4 см, ширина 3 см. Чему равен периметр в сантиметрах? Напиши число.")
    assert get_task("gen-area-4-3")["prompt"] == (
        "Длина прямоугольника 4 см, ширина 3 см. Чему равна площадь в квадратных сантиметрах? Напиши число.")
    for task_id in ("gen-units-km2m-2", "gen-units-m2dm-1", "gen-motion-t-50-2", "gen-frac-3-4-28", "gen-peri-4-3"):
        assert not re.search(r"\d", get_task(task_id)["hint"]), task_id     # подсказки новых видов — без цифр


def test_math_answer_is_verified_inside_generator(monkeypatch):
    """accept[0] обязан совпасть с примером (как expr у статики); не совпал — задание не отдаём."""
    for t in _all_variants():
        if t["subject"] == "math":
            assert primary._arith(t["expr"]) == int(t["accept"][0]), t["id"]
            assert "expr" not in primary.public(t)
    monkeypatch.setattr(primary_gen, "_arith", lambda expr: 0)
    assert primary_gen.task_by_id("gen-add6-10000-10000") is None
    assert primary_gen.task_by_id("gen-mul-6-7") is None and get_task("gen-motion-s-60-3") is None
    assert primary_gen.make_random(3, "math", tries=3) is None
    assert primary_gen.make_random(4, "math", kinds=("div2",), tries=3) is None


def test_make_random_filters_by_kinds():
    random.seed(4242)
    only = {_kind_of(primary_gen.make_random(4, "math", kinds=("mul22",))) for _ in range(40)}
    assert only == {"mul22"}
    assert _kind_of(primary_gen.make_random(4, "math", kinds="div2")) == "div2"      # строка — как один вид
    topic_kinds = curriculum.kinds_for("m4muldiv")                                   # выбранная тема
    seen = {_kind_of(primary_gen.make_random(4, "math", kinds=topic_kinds)) for _ in range(150)}
    assert seen == set(topic_kinds) == {"mul2", "mul22", "div2", "rem"}
    # пересечение с доступным для класса и предмета: чужие виды отсеиваются, пусто — None
    seen = {_kind_of(primary_gen.make_random(4, "math", kinds=("mul22", "nope", "mul"))) for _ in range(20)}
    assert seen == {"mul22"}
    seen = {_kind_of(primary_gen.make_random(3, "math", kinds=("mul", "div", "add6"))) for _ in range(40)}
    assert seen == {"mul", "div"}
    assert primary_gen.make_random(3, "math", kinds=("add6",)) is None               # вид 4 класса не для 3-го
    assert primary_gen.make_random(4, "math", kinds=()) is None
    assert primary_gen.make_random(4, "math", kinds=("nope",)) is None
    assert primary_gen.make_random(4, "russian", kinds=("mul22",)) is None
    assert _kind_of(primary_gen.make_random(4, "russian", kinds=("rud",))) == "rud"
    # без kinds — случай по всему списку видов 4 класса; exclude работает и с kinds
    random.seed(777)
    seen = {_kind_of(primary_gen.make_random(4, "math")) for _ in range(300)}
    assert seen == set(primary_gen.KINDS_BY_SUBJECT[(4, "math")])
    first = primary_gen.make_random(4, "math", kinds=("div2",))
    second = primary_gen.make_random(4, "math", kinds=("div2",), exclude={first["id"]})
    assert _kind_of(second) == "div2" and second["id"] != first["id"]


def test_grade4_math_kinds_follow_curriculum():
    kinds = tuple(k for topic in curriculum.topics_for("school_russia", 4, "math") for k in topic["kinds"])
    expected = ("add4", "sub4", "add6", "sub6", "mul2", "mul22", "div2", "rem",
                "units", "motion", "frac", "peri", "area")
    assert primary_gen.KINDS_BY_SUBJECT[(4, "math")] == kinds == expected
    assert set(NEW_MATH) <= set(expected) and len(expected) == 13
    assert primary_gen.KINDS_BY_SUBJECT[(3, "math")] == ("mul", "div", "ord")     # старые виды на месте
    assert primary_gen.has_kinds(4, "math") and not primary_gen.has_kinds(4, "world")
    done = {"gen-%s-x" % k for k in kinds} | {"gen-mul-6-7", "gen-rud-берег", "m4-01"}
    assert primary_gen.count_solved(done, 4, "math") == len(kinds)
    assert primary_gen.count_solved(done, 3, "math") == 1 and primary_gen.count_solved(done, 4, "russian") == 1
    first = get_task("gen-mul22-47-23")
    nxt = next_open(4, "math", first["id"], {first["id"]})
    assert _kind_of(nxt) in kinds and nxt["id"] != first["id"]


def test_russian_words():
    from app.primary import norm
    for grade, words in primary_gen.RU_WORDS.items():
        assert len(words) >= 30, grade
        ids = [primary_gen._rud(w)["id"] for w, i, b in words]
        assert len(set(ids)) == len(ids), "слова повторяются: %s" % grade
        for word, idx, bad in words:
            t = primary_gen.task_by_id("gen-rud-%s" % word)
            assert t and t["id"] == "gen-rud-%s" % word
            assert t["grade"] == grade and t["subject"] == "russian"
            masked = word[:idx] + "?" + word[idx + 1:]
            assert masked in t["prompt"], word
            assert t["choices"] == [word[idx], bad] and word[idx] != bad
            assert check(t, word[idx]) and not check(t, bad)
            assert word[idx] not in bad  # ловушка не совпадает с ответом
            assert t["hint"] and t["explain"] and word.capitalize() in t["explain"]
            assert norm(t["hint"]) != norm(t["explain"])
    for bad_id in ["gen-rud-неттакого", "gen-rud-б?рег", "gen-rud-", "gen-rud-берег-лишний"]:
        assert primary_gen.task_by_id(bad_id) is None, bad_id


def test_russian_in_plan_balance(client, monkeypatch):
    from app import config, students
    from app.db import connect
    from app.primary import get_task, record, today_plan
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    conn = connect()
    with conn:
        sid = students.create_student(conn, "qa-gen-ru", "Тест Русский", "parol-6", grade=3)
        conn.execute("UPDATE users SET grade = 3, subjects = 'primary', minor = 1 WHERE id = ?", (sid,))
    from datetime import date, timedelta
    seen_gen = seen_static = 0
    start = date.today() + timedelta(days=500)
    for i in range(30):
        day = today_plan(conn, sid, 3, start + timedelta(days=i))
        ru = [x for x in day["items"] if x["subject"] == "russian"][0]
        if ru["id"].startswith("gen-rud-"):
            seen_gen += 1
            assert ru["choices"], "у словарных слов кнопки"
        else:
            seen_static += 1
        task = get_task(ru["id"])
        with conn:
            record(conn, sid, task, True, task["accept"][0])
    assert seen_gen == 3 and seen_static == 27, "после трёх словарных слов открывается сложная статика"


def test_today_plan_alternates_gen_and_static(client, monkeypatch):
    from datetime import date, timedelta

    from app import config, students
    from app.db import connect
    from app.primary import get_task, record, today_plan

    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    conn = connect()
    with conn:
        sid = students.create_student(conn, "qa-gen-3", "Тест Третий", "parol-6", grade=3)
        conn.execute("UPDATE users SET grade = 3, subjects = 'primary', minor = 1 WHERE id = ?", (sid,))
    seen_gen, seen_static = 0, 0
    start = date.today() + timedelta(days=400)
    for i in range(40):
        day = today_plan(conn, sid, 3, start + timedelta(days=i))
        math = [x for x in day["items"] if x["subject"] == "math"][0]
        if math["id"].startswith("gen-"):
            seen_gen += 1
            assert math["hint"], "у генератора есть подсказка"
        else:
            seen_static += 1
        task = get_task(math["id"])
        with conn:
            record(conn, sid, task, True, task["accept"][0])
    assert seen_gen >= 5 and seen_static >= 5, "чередование генератора и статики по дням"


def test_next_open_for_gen_returns_other_variant():
    solved = set()
    first = primary_gen.make_random(3)
    solved.add(first["id"])
    for _ in range(20):
        nxt = next_open(3, "math", first["id"], solved)
        assert nxt is not None
        assert nxt["id"] != first["id"] and nxt["id"] not in solved
        if nxt["id"].startswith("gen-"):
            assert primary_gen.task_by_id(nxt["id"])["id"] == nxt["id"]
            return
        solved.add(nxt["id"])
