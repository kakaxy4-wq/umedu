"""Генераторы младшего пути: старые виды не меняются, алгебра 8 класса — три новых вида."""
import re

from app.content.junior_gen import KINDS, KINDS_BY_SUBJECT, make_random


def test_kinds_by_subject():
    assert KINDS_BY_SUBJECT[(7, "math")] == ("jeq",)
    assert KINDS_BY_SUBJECT[(8, "math")] == ("jqeq", "jinq", "jpow")


def test_old_kinds_fixed_seeds():
    """jpct/jeq/jord/jint на фиксированных seed — id и accept как раньше."""
    expected = {
        "jpct": {1: ["47"], 7: ["13"], 99: ["16"], 1234: ["5"]},
        "jeq": {1: ["4"], 7: ["8"], 99: ["10"], 1234: ["9"]},
        "jord": {1: ["25"], 7: ["27"], 99: ["45"], 1234: ["85"]},
        "jint": {1: ["7"], 7: ["-8", "−8"], 99: ["-10", "−10"], 1234: ["-5", "−5"]},
    }
    for kind, rows in expected.items():
        for n, acc in rows.items():
            t = KINDS[kind](n)
            assert t["id"] == "gen-j-%s-%d" % (kind, n), (kind, n)
            assert t["accept"] == acc, (kind, n)


def _num(a):
    """accept-строка → float: запятая и типографский минус, дробь через слэш."""
    s = str(a).replace(",", ".").replace("−", "-").replace("–", "-")
    if "/" in s:
        num, den = s.split("/")
        return float(num) / float(den)
    return float(s)


def test_grade8_generators():
    """jqeq/jinq/jpow: seed 0..79 и несколько больших — expr сходится с accept, hint без ответа."""
    from app import junior
    topics = {"jqeq": "Квадратные уравнения", "jinq": "Неравенства", "jpow": "Степень с целым показателем"}
    seeds = list(range(80)) + [400, 1234, 3999, 4000, 12345]
    for kind, topic in topics.items():
        for n in seeds:
            t = KINDS[kind](n)
            assert t["id"] == "gen-j-%s-%d" % (kind, n), (kind, n)
            assert t["grade"] == 8 and t["subject"] == "math" and t["topic"] == topic, (kind, n)
            assert t["prompt"] and t["explain"], (kind, n)
            # expr обязателен: только числа, + - * / // % ** и скобки
            assert "expr" in t and re.fullmatch(r"[\d()+\-*/%. ]*", t["expr"]), (kind, n, t.get("expr"))
            acc = t["accept"]
            # expr сходится хотя бы с одним вариантом ответа
            val = float(junior._arith(t["expr"]))
            assert any(abs(val - _num(a)) < 1e-9 for a in acc), (kind, n, t["expr"], acc)
            # каждый вариант accept принимается
            for a in acc:
                assert junior.check(t, a), (kind, n, a)
            # подсказка — метод, без готового ответа; разбор — с ответом
            for a in acc:
                assert str(a) not in t["hint"], (kind, n, a, t["hint"])
            assert any(str(a) in t["explain"] for a in acc), (kind, n, acc, t["explain"])


def test_make_random_uses_grade_kinds():
    seen, exclude = set(), set()
    for _ in range(60):
        t = make_random(8, "math", exclude=exclude)
        assert t is not None
        kind = t["id"].split("-")[2]
        assert kind in ("jqeq", "jinq", "jpow"), t["id"]
        seen.add(kind)
        exclude.add(t["id"])
    assert seen == {"jqeq", "jinq", "jpow"}          # только новые виды алгебры
    for _ in range(10):
        t = make_random(7, "math")
        assert t is not None and t["id"].startswith("gen-j-jeq-"), t["id"]
