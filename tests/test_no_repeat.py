"""Один и тот же вопрос не идёт подряд: ни в тренажёре ОГЭ/ЕГЭ, ни в начальной школе.

Повтор после ошибки допустим только через несколько других вопросов.
В банках нет точных дублей условия.
"""
import random
import re
from collections import Counter

import pytest

from test_app import client, login  # noqa: F401  — добавляет корень в sys.path

from app import pick, primary, u2_onsite
from app.content import chem_tasks, inf_gen, math_gen, oge16_gen, oge_gen, oge_u2, onsite_extra, phys_gen
from app.content import robot as robot_content
from app.content import tasks as py_tasks
from app.content.extra_quiz import POOLS
from app.content.primary_tasks import TASKS
from app.content.ru import ITEMS

# те же банки, что в u2_web, без импорта u2_web: он тянет main и даёт циклический импорт.
_BANKS = {"oge-math-2026": math_gen.OGE, "ege-math-profile-2026": math_gen.EGE_PROFILE,
          "ege-inf-2026": inf_gen.EGE, "ege-math-base-2026": math_gen.EGE_BASE,
          "oge-phys-2026": phys_gen.OGE, "ege-phys-2026": phys_gen.EGE}


def _make(exam_id, key, seed):
    if onsite_extra.has(exam_id, key):
        return onsite_extra.make(exam_id, key, seed)
    if exam_id == "oge-inf-2026" and key in oge_u2.GENERATORS:
        return oge_u2.make(key, seed)
    bank = _BANKS.get(exam_id)
    if bank:
        return bank.make(key, seed)
    return oge_gen.make(key, seed)


def _fp(exam_id, key, seed):
    mode = u2_onsite.mode_of(exam_id, key)
    if mode == "gen":
        return pick.fingerprint(_make(exam_id, key, seed))
    if mode == "ru":
        return pick.fingerprint({"id": u2_onsite.ru_item(exam_id, key, seed)["id"]})
    if mode == "robot":
        return pick.fingerprint({"id": robot_content.TASKS[seed % len(robot_content.TASKS)]["id"]})
    if mode == "code":
        return pick.fingerprint(oge16_gen.make(seed))
    return pick.fingerprint(_make(exam_id, key, seed))


def _keys(exam_id):
    return sorted(u2_onsite.onsite(exam_id), key=lambda x: (str(type(x).__name__), str(x)))


def _has_other(exam_id, key, fp):
    for s in range(1, 80):
        try:
            if _fp(exam_id, key, s) != fp:
                return True
        except Exception:
            continue
    return False


EXAMS = sorted({eid for eid, keys in [(e, u2_onsite.onsite(e)) for e in (set(u2_onsite.SHORT) | set(u2_onsite.RU) | {ex for ex, _ in onsite_extra.FUNCS})] if keys})


@pytest.mark.parametrize("exam_id", EXAMS)
def test_no_consecutive_repeat_per_exam(exam_id):
    """Как «Дальше по плану» и «Ещё вариант»: новый сид не повторяет свежий вопрос, если есть другой."""
    keys = _keys(exam_id)
    assert keys
    avoid, rng = [], random.Random(20261129)
    last = None
    for i in range(24):
        key = keys[i % len(keys)]
        seed = pick.choose_seed(lambda s, k=key: _fp(exam_id, k, s), avoid, rng=rng)
        fp = _fp(exam_id, key, seed)
        if last and _has_other(exam_id, key, last):
            assert fp != last, (exam_id, key, last, fp)
        avoid = ([fp] + avoid)[: pick.WINDOW]
        last = fp


def test_english_shared_pool_no_triple_repeat():
    """Баг на проде: номера 19–21 ОГЭ английского делят пул из 10 вопросов, сид был случайный."""
    rng = random.Random(0)
    avoid = []
    fps = []
    for key in [19, 20, 21] * 8:
        seed = pick.choose_seed(lambda s, k=key: _fp("oge-eng-2026", k, s), avoid, rng=rng)
        fp = _fp("oge-eng-2026", key, seed)
        fps.append(fp)
        if avoid:
            assert fp != avoid[0]
        if len(avoid) >= 3:
            assert fp not in avoid[:3]
        avoid = ([fp] + avoid)[: pick.WINDOW]
    assert len(set(fps)) >= 4


def test_missed_question_has_cooldown():
    missed = _fp("oge-eng-2026", 19, 1)
    avoid = [missed]
    rng = random.Random(7)
    for key in (20, 21, 22):
        seed = pick.choose_seed(lambda s, k=key: _fp("oge-eng-2026", k, s), avoid, rng=rng)
        fp = _fp("oge-eng-2026", key, seed)
        assert fp != missed
        avoid = ([fp] + avoid)[: pick.WINDOW]


def test_english_http_another_variant_not_consecutive(client, monkeypatch):  # noqa: F811
    from app import config
    monkeypatch.setattr(config, "UMEDU2", True)
    csrf = login(client, "student")
    client.post("/u2/start", data={"csrf": csrf, "exam_id": "oge-eng-2026", "goal": 4})
    fps = []
    for _ in range(8):
        r = client.get("/u2/train/oge-eng-2026/19", follow_redirects=False)
        assert r.status_code == 303
        loc = r.headers["location"]
        seed = int(re.search(r"seed=(\d+)", loc).group(1))
        fps.append(_fp("oge-eng-2026", 19, seed))
        page = client.post("/u2/train/oge-eng-2026/19",
                           data={"csrf": csrf, "seed": seed, "answer": "нет", "hint": 1}).text
        assert "Неверно" in page or "верный" in page.lower() or "верный:" in page
    for a, b in zip(fps, fps[1:]):
        assert a != b, fps


def test_mock_english_has_unique_texts(client, monkeypatch):  # noqa: F811
    from app import config, exam_model as em
    from app.u2_web import _mock_items
    monkeypatch.setattr(config, "UMEDU2", True)
    exam = em.load("oge-eng-2026")
    for seed in (1, 2, 7, 11, 40, 99, 1234):
        items = _mock_items(exam, seed)
        fps = [_fp("oge-eng-2026", n, s) for n, s in items]
        assert len(fps) == len(set(fps)), (seed, fps)


def test_fresh_seed_fallback_without_context(client, monkeypatch):  # noqa: F811
    from app import config
    from app.u2_web import _fresh_seed
    monkeypatch.setattr(config, "UMEDU2", True)
    s = _fresh_seed()
    assert 0 < s < 10 ** 6


@pytest.mark.parametrize("name", sorted(POOLS))
def test_quiz_pool_has_no_exact_duplicates(name):
    items = POOLS[name]
    keys = [pick.fingerprint({"text": p, "data": {"kind": "choice", "right": c}}) for p, c, _ in items]
    dups = [k for k, n in Counter(keys).items() if n > 1]
    assert not dups, dups


@pytest.mark.parametrize("grade,subject", sorted({(t["grade"], t["subject"]) for t in TASKS}))
def test_primary_bank_has_no_exact_duplicates(grade, subject):
    prompts = [pick._norm(t["prompt"]) for t in TASKS if t["grade"] == grade and t["subject"] == subject]
    dups = [p for p, n in Counter(prompts).items() if n > 1]
    assert not dups, dups


@pytest.mark.parametrize("kind", sorted({i["kind"] for i in ITEMS.values()}))
def test_russian_bank_has_no_exact_duplicates(kind):
    texts = []
    for it in ITEMS.values():
        if it["kind"] != kind:
            continue
        texts.append(pick._norm(it.get("text") or " ".join(it.get("words") or [])))
    dups = [p for p, n in Counter(texts).items() if n > 1]
    assert not dups, dups


def test_python_and_chem_banks_have_no_exact_duplicates():
    py = [pick._norm(t["text"]) for t in py_tasks.TASKS]
    assert len(py) == len(set(py))
    chem = [pick._norm(t["text"]) for t in chem_tasks.TASKS]
    assert len(chem) == len(set(chem))


def test_primary_repeat_does_not_always_return_first(kid_all_done, monkeypatch):
    conn, sid = kid_all_done
    monkeypatch.setattr(primary, "_gen_has", lambda *a: False)
    first = primary.tasks_for(3, "math")[0]
    # все статичные решены — «повтори» не должно вечно возвращать первое
    seen = set()
    for _ in range(8):
        task, why = primary._pick_subject(conn, sid, 3, primary.SUBJECT_BY_ID["math"],
                                          {t["id"] for t in primary.tasks_for(3, "math")}, [])
        assert why == "повтори"
        seen.add(task["id"])
        with conn:
            primary.record(conn, sid, task, True, "1")
    assert len(seen) >= 2
    assert not all(i == first["id"] for i in seen)


@pytest.fixture()
def kid_all_done(client, monkeypatch):  # noqa: F811
    from app import config, students
    from app.db import connect
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    conn = connect()
    with conn:
        sid = students.create_student(conn, "qa-norepeat-3", "Тест Повтор", "parol-6", grade=3)
        conn.execute("UPDATE users SET grade = 3, subjects = 'primary', minor = 1 WHERE id = ?", (sid,))
        now = "2026-11-29T00:00:00"
        for t in primary.tasks_for(3, "math"):
            conn.execute(
                "INSERT INTO primary_attempt (student_id, task_id, ok, given, created_at) VALUES (?, ?, 1, 'ok', ?)",
                (sid, t["id"], now))
    return conn, sid
