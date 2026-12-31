"""Банк, адаптация и совместимость уже выданных заданий 3 класса."""

import hashlib
import json
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone

import pytest

from app import config, db, learn_aid, primary, primary_difficulty
from app.content import curriculum
from app.content.primary_grade3 import TASKS as NEW


@pytest.fixture
def conn():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(db.SCHEMA)
    yield connection
    connection.close()


def record(conn, tid, ok=True, sid=1):
    task = primary.get_task(tid)
    primary.record(conn, sid, task, ok, task["accept"][0] if ok else "ошибка")


def test_original_grade3_bank():
    old_ids = [f"{prefix}3-{n:02}" for prefix, count in (("m", 26), ("r", 26), ("w", 24))
               for n in range(1, count + 1)]
    old = [primary.get_task(tid) for tid in old_ids]
    # Отпечаток полных исходных словарей (включая варианты, разборы и подсказки) из 27711d9.
    contents = json.dumps(old, ensure_ascii=False, sort_keys=True).encode()
    assert hashlib.sha256(contents).hexdigest() == "f0273adb8bd664ee8ae27fb6d8018b2c0c2a843538547edb604a2fe779cfaad1"
    assert all(primary.check(t, t["accept"][0]) for t in old)
    assert set(old_ids).isdisjoint(t["id"] for t in NEW)


def test_all_topics_have_harder_tasks_and_working_hints():
    topics = curriculum.topics_for("school_russia", 3)
    assert len(topics) == 20
    counts = Counter((t["subject"], t["topic"], t["level"]) for t in NEW)
    assert counts == {(t["subject"], t["title"], level): count for t in topics for level, count in ((2, 3), (3, 1))}
    for t in NEW:
        assert primary.get_task(t["id"]) == t
        assert t["prompt"].startswith("★") == (t["level"] == 3)
        assert t["explain"] and primary.check(t, t["accept"][0])
        assert learn_aid.school_hint_texts(primary, t)[1] == t["hint"]
        assert not primary.hint_leaks(t["hint"], t)
        if t["choices"]:
            assert sum(primary.check(t, c) for c in t["choices"]) == 1
        else:
            assert len(t["accept"][0]) <= 40  # поле ввода на странице задания


def test_new_answers_recomputed_from_conditions():
    # Пересчёт по условиям, независимо от expr в банке. В обратных задачах —
    # прямой подсчёт или восстановление запаса, для остатка — divmod.
    math = [
        sum([7]*2 + [6]*3), 48-35, 7*4+7*3, 48+5-49,
        divmod(53, 6)[1], 96//12, (72-8)//4, len(range(0, 44, 5)),
        72-42//6, next(n for n in range(50) if n+15 == 4*12), 60-28, 90-56,
        380+145-68, 168+142, 4*100+3*10+2, 640-(85+215),
        54-(26+9), (48-16)//4, (96-12)//3, 2*(60//3+8),
        300-130, (12*60+10)-(10*60+45), (1000-350)//2, 70-(35+15),
        9*5, next(w for w in range(20) if 2*(w+6) == 34), 36//2, (32//2-10)*10,
    ]
    for n, value in enumerate(math, 27):
        t = primary.get_task(f"m3-{n}")
        assert t["accept"] == [str(value)] and primary._arith(t["expr"]) == value, t["id"]
    for tid, value in (("w3-26", 2*6*5), ("w3-39", 32-25), ("w3-41", 48*2-36*2), ("w3-48", 450-200)):
        assert primary.check(primary.get_task(tid), str(value))
    assert primary.get_task("r3-28")["accept"] == [", ".join(sorted(("карандаш", "капуста")))]
    assert primary.get_task("r3-34")["accept"] == ["по" + "сад" + "к" + "а"]


def test_legacy_history_then_promote_and_demote(conn):
    records = [(1, tid, 1, "2026-09-01T10:00:00+03:00") for tid in ("m3-01", "gen-mul-6-7", "m3-02")]
    conn.executemany("INSERT INTO primary_attempt(student_id, task_id, ok, created_at) VALUES (?, ?, ?, ?)", records)
    assert primary.set_focus(conn, 1, 3, "math", "m3table")
    assert primary.practice_task(conn, 1, 3, "math")["level"] == 2
    assert primary.practice_task(conn, 2, 3, "math").get("level", 1) == 1
    for tid in ("m3-27", "m3-28", "m3-29"):
        record(conn, tid)
    star = primary.practice_task(conn, 1, 3, "math")
    assert star["id"] == "m3-30"
    record(conn, star["id"], False)
    assert primary_difficulty.history(conn, 1, "math")[star["topic"]].level == 3
    record(conn, star["id"], False)
    assert primary.practice_task(conn, 1, 3, "math")["level"] == 2
    assert [tuple(r) for r in conn.execute(
        "SELECT student_id,task_id,ok,created_at FROM primary_attempt WHERE hint_level IS NULL ORDER BY id")] == records


def test_old_and_new_hints_interrupt_streak(conn):
    scope = learn_aid.school_scope(3, "math", True)
    local = datetime(2026, 9, 1, 9, 30)
    for i, tid in enumerate(("m3-01", "m3-02", "m3-03", "m3-04")):
        stamp = (local + timedelta(minutes=i)).astimezone(timezone.utc).isoformat()
        conn.execute("INSERT INTO primary_attempt(student_id,task_id,ok,created_at) VALUES (1,?,1,?)", (tid, stamp))
    for level in (1, 2):
        conn.execute("INSERT INTO hint_log(student_id,scope,task_id,level,created_at,closed_at,ok) "
                     "VALUES (1,?,'m3-02',?,?,?,1)", (scope, level, local.isoformat(),
                                                      (local + timedelta(minutes=1, microseconds=13)).isoformat()))
    title = "Таблица умножения"
    assert primary_difficulty.history(conn, 1, "math")[title].streak == 2
    learn_aid.hint_next(conn, 1, scope, "m3-01")
    task = primary.get_task("m3-01")
    assert primary.answer(conn, 1, task, task["accept"][0])[0]
    assert primary_difficulty.history(conn, 1, "math")[title].streak == 0
    assert conn.execute("SELECT hint_level FROM primary_attempt ORDER BY id DESC LIMIT 1").fetchone()[0] == 1
    record(conn, "m3-01")
    record(conn, "m4-01")
    record(conn, "m3-05")
    record(conn, "m3-02")
    assert primary_difficulty.history(conn, 1, "math")[title].level == 1
    record(conn, "m3-03")
    assert primary_difficulty.history(conn, 1, "math")[title].level == 2


def test_entry_check_applies_at_completion_and_allows_later_demotion(conn):
    scope = learn_aid.school_scope(3, "world", True)
    assert primary.set_focus(conn, 1, 3, "world", "w3water")
    base = primary.practice_task(conn, 1, 3, "world")
    for _ in range(2):
        record(conn, base["id"], False)
    batch = learn_aid.pick_entry_tasks(primary, 3, "world", base["topic"])
    result, _ = learn_aid.entry_submit(conn, 1, scope, base["topic"], [t["id"] for t in batch],
                                       [True]*len(batch), [t["accept"][0] for t in batch], 0)
    assert result["status"] == "know"
    harder = primary.practice_task(conn, 1, 3, "world")
    assert harder["level"] == 2
    for _ in range(2):
        record(conn, harder["id"], False)
    assert primary.practice_task(conn, 1, 3, "world").get("level", 1) == 1


def test_all_four_entry_points_and_frozen_day(conn):
    before = primary.today_plan(conn, 1, 3)["items"]
    for t in before:
        assert primary.get_task(t["id"]).get("level", 1) == 1
    for subject, topic in (("math", "m3units"), ("russian", "r3parts"), ("world", "w3water")):
        assert primary.set_focus(conn, 1, 3, subject, topic)
        for i in range(3):
            task = primary.practice_task(conn, 1, 3, subject)
            assert task.get("level", 1) == 1
            ok, nxt, _ = primary.answer(conn, 1, task, task["accept"][0])
            assert ok and nxt.get("level", 1) == (2 if i == 2 else 1)
        assert primary.practice_task(conn, 1, 3, subject)["level"] == 2
    today = primary.today_plan(conn, 1, 3, extra=3)["items"]
    assert [t["id"] for t in before] == [t["id"] for t in today[:3]]
    assert [t["subject"] for t in today[3:]] == ["math", "russian", "world"]
    assert all(primary.get_task(t["id"])["level"] == 2 for t in today[3:])
    tomorrow = primary.today_plan(conn, 1, 3, today=config.today()+timedelta(days=1), extra=3)["items"]
    assert len({t["id"] for t in tomorrow}) == 6
    assert all(primary.get_task(t["id"])["level"] == 2 for t in tomorrow)
    # В уже взятом пятом дополнительном слоте старой версии был другой предмет.
    conn.execute("INSERT INTO primary_day(student_id,day,slot,task_id) VALUES (1,?,7,'m3-01')",
                 (config.today().isoformat(),))
    assert primary.today_plan(conn, 1, 3, extra=5)["items"][7]["id"] == "m3-01"


def test_explicit_and_implicit_topic_after_exhaustion(conn):
    topic = curriculum.topic_by_id("w3earth")
    for t in primary.tasks_for(3, "world"):
        if t["topic"] == topic["title"]:
            record(conn, t["id"])
    other = primary.practice_task(conn, 1, 3, "world")
    assert other["topic"] == curriculum.topic_by_id("w3living")["title"]
    assert primary.get_focus_topic(conn, 1, 3, "world")["title"] == other["topic"]
    assert primary.set_focus(conn, 1, 3, "world", topic["id"])
    prev = None
    for _ in range(8):
        t = primary.practice_task(conn, 1, 3, "world")
        assert t["topic"] == topic["title"] and t["id"] != prev
        record(conn, t["id"])
        prev = t["id"]


def test_repeat_uses_attempt_order_including_misses_not_bank_order(conn):
    primary.set_focus(conn, 1, 3, "world", "w3water")
    cards = [t["id"] for t in primary.tasks_for(3, "world") if t["topic"] == "Вода и воздух" and "level" not in t]
    for tid in (cards[1], cards[2], cards[0]):
        record(conn, tid, False)
    for _ in range(8):  # все попытки темы уже за пределами последних шести
        record(conn, "r3-01")
    for expected in (cards[1], cards[2], cards[0], cards[1]):
        t = primary.practice_task(conn, 1, 3, "world")
        assert t["id"] == expected
        record(conn, t["id"], False)


def test_grade4_uses_original_picker_after_successes(conn, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("подбор 3 класса вызван для четвероклассника")
    monkeypatch.setattr(primary_difficulty, "pick", unexpected)
    for _ in range(7):
        task = primary.practice_task(conn, 1, 4, "math")
        ok, nxt, _ = primary.answer(conn, 1, task, task["accept"][0])
        assert ok and nxt["grade"] == 4 and "level" not in nxt
    assert all(t["grade"] == 4 for t in primary.today_plan(conn, 1, 4, extra=1)["items"])


def test_upgrade_preserves_legacy_rows_and_completed_topics(tmp_path, monkeypatch):
    from app import u2_gamification

    monkeypatch.setattr(config, "DB_PATH", tmp_path / "old.db")
    db.init_db()
    with db.connect() as conn:
        conn.execute("ALTER TABLE primary_attempt DROP COLUMN hint_level")
        sid = conn.execute("INSERT INTO users(username,password_hash,role,display_name) "
                           "VALUES ('old','','student','Ученик')").lastrowid
        for tid in ("m3-01", "gen-mul-2-2", "m3-02"):
            conn.execute("INSERT INTO primary_attempt(student_id,task_id,ok,created_at) VALUES (?,?,1,?)",
                         (sid, tid, "2026-09-01T10:00:00+03:00"))
        original = [tuple(r) for r in conn.execute("SELECT * FROM primary_attempt ORDER BY id")]
    for _ in range(2):
        db.init_db()
        with db.connect() as conn:
            assert [tuple(r) for r in conn.execute("SELECT * FROM primary_attempt ORDER BY id")] == [
                (*row, None) for row in original]
            assert primary.practice_task(conn, sid, 3, "math")["level"] == 2
    assert u2_gamification._school_topic_total(3, "world", "Человек") == 2
    assert u2_gamification._school_topic_total(3, "russian", "Словарные слова") == 1


@pytest.mark.parametrize("topic", curriculum.topics_for("school_russia", 3), ids=lambda t: t["id"])
def test_each_selected_topic_reaches_its_star(conn, topic):
    subject = topic["subject"]
    assert primary.set_focus(conn, 1, 3, subject, topic["id"])
    task = primary.practice_task(conn, 1, 3, subject)
    for expected in (1, 1, 1, 2, 2, 2, 3):
        assert task.get("level", 1) == expected
        assert task["topic"] == topic["title"]
        ok, nxt, _ = primary.answer(conn, 1, task, task["accept"][0])
        assert ok and nxt["id"] != task["id"]
        task = nxt


def test_scheduled_review_respects_chosen_topic_and_frozen_slot(conn):
    tomorrow = config.today() + timedelta(days=1)
    record(conn, "w3-01", False)
    conn.execute("UPDATE primary_review SET due = '2000-01-01'")
    assert primary.set_focus(conn, 1, 3, "world", "w3water")
    frozen = primary.today_plan(conn, 1, 3)["items"][2]
    assert frozen["topic"] == "Вода и воздух"
    assert primary.set_focus(conn, 1, 3, "world", "w3earth")
    assert primary.today_plan(conn, 1, 3)["items"][2]["id"] == frozen["id"]
    review = primary.today_plan(conn, 1, 3, today=tomorrow)["items"][2]
    assert (review["id"], review["why"]) == ("w3-01", "повтори")
