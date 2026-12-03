"""Входные проверки, подсказки и пояснения в школе и на ОГЭ."""
import ast
import json
import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app import auth, config, junior, learn_aid, primary, students
from app.db import connect, init_db
from test_app import client, login, sid_of  # noqa: F401
from test_junior import _umedu
from test_primary import _child


@pytest.fixture(autouse=True)
def enable_umedu(monkeypatch):
    _umedu(monkeypatch)


def _token(page):
    return re.search(r'name="csrf" (?:value|content)="([^"]+)"', page).group(1)


def _student(client, sid):
    # Ученик открывает собственную сессию.
    client.cookies.clear()
    with connect() as conn:
        client.cookies.set(auth.COOKIE, auth.create_session(conn, sid))
    return _token(client.get("/u2/subjects").text)


def _check_id(page):
    return int(re.search(r'name="check" value="(\d+)"', page).group(1))


def _tables(conn):
    names = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {name: [tuple(r) for r in conn.execute(f'PRAGMA table_info("{name}")')] for name, in names}


def test_migrate_production_schema(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    old = subprocess.check_output(["git", "show", "2b0235f:app/db.py"], cwd=root, text=True)
    ddl = {}
    for stmt in ast.parse(old).body:
        if isinstance(stmt, ast.Assign) and isinstance(stmt.targets[0], ast.Name):
            name = stmt.targets[0].id
            if name == "SCHEMA":
                # В старой версии SCHEMA склеена из двух строковых литералов.
                ddl[name] = "".join(n.value for n in ast.walk(stmt.value) if isinstance(n, ast.Constant))
            elif name in {"USER_COLUMNS", "PARENT_COLUMNS"}:
                ddl[name] = ast.literal_eval(stmt.value)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "old.db")
    with connect() as conn:
        conn.executescript(ddl["SCHEMA"])
        for table, columns in (("users", ddl["USER_COLUMNS"]), ("parents", ddl["PARENT_COLUMNS"])):
            have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            for name, definition in columns:
                if name not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
        sid = conn.execute("INSERT INTO users (username, password_hash, role, display_name) "
                           "VALUES ('old', '', 'student', 'Ученик')").lastrowid
        conn.execute("INSERT INTO primary_attempt (student_id, task_id, ok, given, created_at) "
                     "VALUES (?, 'old-task', 1, '12', '2026-01-01')", (sid,))
        before = _tables(conn)
        legacy_rows = [tuple(conn.execute(f"SELECT * FROM {t}").fetchone()) for t in ("users", "primary_attempt")]
    init_db()
    with connect() as conn:
        after = _tables(conn)
        assert after.keys() - before.keys() == {"entry_check", "hint_log", "thought_note"}
        assert {k: after[k] for k in before} == before
        assert [tuple(conn.execute(f"SELECT * FROM {t}").fetchone()) for t in ("users", "primary_attempt")] == legacy_rows
        snapshot = list(conn.iterdump())
    init_db()
    with connect() as conn:
        assert list(conn.iterdump()) == snapshot


@pytest.mark.parametrize("grade,mod,number", [(4, primary, 3), (8, junior, 2)])
def test_school_entry_and_plan(client, grade, mod, number):
    _child(client, grade, f"aid{grade}", "Ученик")
    sid = sid_of(f"aid{grade}")
    with connect() as conn:
        if grade == 8:
            conn.execute("UPDATE users SET subjects = 'junior' WHERE id = ?", (sid,))
    csrf = _student(client, sid)
    url = f"/u2/entry/math/{number}"
    scope = learn_aid.school_scope(grade, "math", mod is primary)
    topic = learn_aid.topics_of(mod, grade, "math")[number - 1]
    assert f'href="{url}"' in client.get("/u2/p/math").text
    if grade == 4:
        assert client.get("/u2/entry/russian/1").status_code == 404
        assert 'href="/u2/entry/russian/1"' not in client.get("/u2/p/russian").text
    if grade == 8:
        # План уже зафиксирован при заходе с главной до входной проверки.
        assert client.get("/u2/today").status_code == 200
    for status, wrong in (("know", 0), ("gap", 3)):
        page = client.get(url)
        assert page.status_code == 200 and f"Входная проверка: {topic}" in page.text
        check = _check_id(page.text)
        assert _check_id(client.get(url).text) == check
        row = learn_aid.entry_open(conn, sid, scope, topic)
        assert row["id"] == check
        tasks = [mod.get_task(tid) for tid in json.loads(row["tasks"])]
        assert 5 <= len(tasks) <= 7 and all(t["topic"] == topic for t in tasks)
        data = {"csrf": csrf, "check": check}
        for i, t in enumerate(tasks):
            assert f'name="a{i}"' in page.text
            if t["choices"]:
                assert f'type="radio" name="a{i}"' in page.text
            data[f"a{i}"] = "ошибка" if i < wrong else t["accept"][0]
        result = client.post(url, data=data)
        assert result.status_code == 200 and f"Верно {len(tasks) - wrong} из {len(tasks)}" in result.text
        assert result.text.count("Правильный ответ:") == wrong
        assert 'Тренировать тему' in result.text and ("Разобраться</a>" in result.text) == (grade == 8)
        row = dict(learn_aid.entry_row(conn, sid, check))
        assert (row["status"], row["right_count"], row["total"]) == (status, len(tasks) - wrong, len(tasks))
        assert f'entry-chip {status}' in client.get("/u2/p/math").text
        repeated = client.post(url, data={"csrf": csrf, "check": check}, follow_redirects=False)
        assert repeated.status_code == 303 and dict(learn_aid.entry_row(conn, sid, check)) == row
    if grade == 8:
        plan = junior.today_plan(conn, sid, grade)
        first = next(t for t in plan["items"] if t["subject"] == "math" and t["kind"] == "task")
        assert (first["topic"], first["why"]) == (topic, "пробел")


def test_entry_student_only(client):
    _child(client, 4, "four", "Ученик")
    for actor in ("parent", "teacher"):
        csrf = login(client, "teacher") if actor == "teacher" else _token(client.get("/family").text)
        for url in ("/u2/entry/math/1", "/u2/check/oge-math-2026/9"):
            assert client.get(url, follow_redirects=False).status_code == 403
            assert client.post(url, data={"csrf": csrf}, follow_redirects=False).status_code == 403


@pytest.mark.parametrize("mod,grade", [(primary, 4), (junior, 8)])
def test_school_bank_hints_never_contain_answer(mod, grade):
    for task in mod.tasks_for(grade):
        hints = learn_aid.school_hint_texts(mod, task)
        assert len(hints) == 2 and all(hints)
        for hint in hints:
            assert not learn_aid.leaks(hint, task["accept"]), task["id"]


def test_hints_notes_and_family_isolation(client):
    _child(client, 4, "childb", "Ребёнок Б")
    sid_b = sid_of("childb")
    family_b = dict(client.cookies)
    # Второй родитель начинает с отдельной учётной записи.
    _child(client, 6, "childa", "Ребёнок А")
    sid_a = sid_of("childa")
    with connect() as conn:
        conn.execute("UPDATE users SET grade = 4, subjects = 'primary' WHERE id = ?", (sid_a,))
        token_a = students.new_parent_token(conn, sid_a)
        token_b = students.new_parent_token(conn, sid_b)
    csrf = _student(client, sid_a)
    task = next(t for t in primary.tasks_for(4, "math") if t["choices"])
    url = f'/u2/p/math/{task["id"]}'
    hint_url = url + "/hint"
    scope = learn_aid.school_scope(4, "math", True)
    first, full = learn_aid.school_hint_texts(primary, task)
    page = client.get(url).text
    assert first not in page and full not in page
    assert page.index(f'action="{hint_url}"') < page.index(f'action="{url}"')
    assert 'name="why" maxlength="500"' in page and 'name="answer" value=' in page
    data = {"csrf": csrf, "level": 2}
    one = client.post(hint_url, data=data).text
    assert first in one and full not in one and "Подсказка 2 · полная" not in one
    for _ in range(2):
        two = client.post(hint_url, data=data).text
        assert first in two and full in two and "Ещё подсказка" not in two
        assert learn_aid.hint_used(conn, sid_a, scope, task["id"]) == 2
    hostile = "<script>текстА</script>" + "д" * 510
    result = client.post(url, data={"csrf": csrf, "answer": task["accept"][0], "why": hostile}).text
    assert "Пояснение сохранено — его увидит родитель" in result and 'id="hints"' not in result
    assert learn_aid.hint_used(conn, sid_a, scope, task["id"]) == 0
    assert learn_aid.hint_stats(conn, sid_a) == {"answers": 1, "minimal": 0, "full": 1, "right": 1, "days": 14}
    assert learn_aid.notes_recent(conn, sid_a)[0]["text"] == hostile[:500]
    result = client.post(url, data={"csrf": csrf, "answer": task["accept"][0], "why": "  "}).text
    assert "Пояснение сохранено" not in result and len(learn_aid.notes_recent(conn, sid_a)) == 1
    entry_url = "/u2/entry/math/1"
    check = _check_id(client.get(entry_url).text)
    client.post(entry_url, data={"csrf": csrf, "check": check})
    open_a = _check_id(client.get(entry_url).text)
    client.post(hint_url, data=data)
    assert learn_aid.hint_used(conn, sid_a, scope, task["id"]) == 1
    for path in ("/u2/progress", f"/parent/{token_a}"):
        page = client.get(path).text
        assert "&lt;script&gt;текстА&lt;/script&gt;" in page and "<script>текстА" not in page
    csrf_b = _student(client, sid_b)
    assert learn_aid.hint_used(conn, sid_b, scope, task["id"]) == 0
    assert first not in client.get(url).text
    assert "текстА" not in client.get("/u2/progress").text
    assert "entry-chip gap" not in client.get("/u2/p/math").text
    check_b = _check_id(client.get(entry_url).text)
    assert check_b != open_a
    foreign = client.post(entry_url, data={"check": open_a, "csrf": csrf_b}, follow_redirects=False)
    assert foreign.status_code == 303
    assert learn_aid.entry_row(conn, sid_a, open_a)["finished_at"] is None
    assert learn_aid.entry_row(conn, sid_b, check_b)["finished_at"] is None
    page = client.get(f"/parent/{token_b}").text
    assert all(t not in page for t in ("Входные проверки", "Как думал ребёнок", "Подсказки за 14 дней", "текстА"))
    client.post(url, data={"csrf": csrf_b, "answer": "нет", "why": "Заметка ученика Б"})
    client.cookies.clear()
    client.cookies.update(family_b)
    assert client.get(f"/family/child/{sid_a}").status_code == 404
    assert "Заметка ученика Б" in client.get(f"/family/child/{sid_b}").text
    page = client.get(f"/parent/{token_a}").text
    assert "Заметка ученика Б" not in page
    assert all(t in page for t in ("Входные проверки", "Как думал ребёнок", "Подсказки за 14 дней", "текстА"))
    assert page.index("Как думал ребёнок") < page.index("Последние успехи")


def test_progress_five_latest_notes_and_fourteen_day_stats(client):
    sid = sid_of()
    with connect() as conn:
        conn.execute("UPDATE users SET grade = 8, subjects = 'junior' WHERE id = ?", (sid,))
        scope, task_id = "jr-math-8", junior.tasks_for(8, "math")[0]["id"]
        for i in range(6):
            learn_aid.note_save(conn, sid, scope, task_id, f"Мысль номер {i}", True, 0)
        # Три независимых ответа на одно задание, в том числе два подряд сегодня.
        learn_aid.hint_next(conn, sid, scope, task_id)
        learn_aid.hint_close(conn, sid, scope, task_id, True)
        old = (datetime.now() - timedelta(days=15)).isoformat()
        conn.execute("UPDATE hint_log SET closed_at = ? WHERE student_id = ?", (old, sid))
        for ok, levels in ((False, 1), (True, 2)):
            for _ in range(levels):
                learn_aid.hint_next(conn, sid, scope, task_id)
            learn_aid.hint_close(conn, sid, scope, task_id, ok)
        assert learn_aid.hint_stats(conn, sid) == {"answers": 2, "minimal": 1, "full": 1, "right": 1, "days": 14}
    _student(client, sid)
    page = client.get("/u2/progress").text
    assert "За 14 дней подсказка была в 2 ответах" in page
    assert re.findall(r"Мысль номер (\d+)", page) == ["5", "4", "3", "2", "1"]


def test_oge_entry_plan_and_seeded_hints(client):
    from app import exam_model, u2_web
    exam_id = "oge-math-2026"
    csrf = login(client, "student")
    client.post("/u2/start", data={"csrf": csrf, "exam_id": exam_id, "goal": 4})
    sid = sid_of()
    conn = connect()
    url = f"/u2/train/{exam_id}/9"
    check_url = f"/u2/check/{exam_id}/9"
    seed = 11
    ref = f"9:{seed}"
    assert "Входная проверка: 5 вопросов по этому номеру" in client.get(url, params={"seed": seed}).text
    check = _check_id(client.get(check_url).text)
    seeds = json.loads(learn_aid.entry_row(conn, sid, check)["tasks"])
    assert len(set(seeds)) == len(seeds) == 5
    data = {f"a{i}": u2_web._variant(exam_id, 9, s)["answer"] for i, s in enumerate(seeds)}
    data.update(a0="нет", a1="нет", a2="нет")
    res = client.post(check_url, data={**data, "csrf": csrf, "check": check})
    assert res.status_code == 200 and "Верно 2 из 5" in res.text and "Правильный ответ:" in res.text
    assert "пробел по входной проверке" in client.get("/u2/today").text
    exam = exam_model.load(exam_id)
    items = [{"n": n, "minutes": 3, "times": 1, "why": "тренировка"} for n in (6, 9, 8)]
    status = learn_aid.status_map(conn, sid, exam_id)
    for plan, marks in ((items, status), (items[:1], status), (items, {**status, "7": "gap", "8": "gap"})):
        boosted = u2_web._gap_boost(exam, plan, 6, marks)
        assert marks[str(boosted[0]["n"])] == "gap" and boosted[0]["why"] == "пробел"
        assert sum(it["minutes"] for it in boosted) <= 6
    data = {"csrf": csrf, "seed": seed}
    pending = client.post(url, data={**data, "answer": "нет"}).text
    assert "Пройти заново" in pending and 'name="retry" value="1"' in pending
    for level in (1, 2):
        hint = client.post(url + "/hint", data={**data, "retry": 1}).text
        assert f"Подсказка {level} ·" in hint and 'name="hint" value="1"' in hint
        assert learn_aid.hint_used(conn, sid, exam_id, ref) == level
        assert learn_aid.hint_used(conn, sid, exam_id, "9:12") == 0
    answer = u2_web._variant(exam_id, 9, seed)["answer"]
    res = client.post(url, data={**data, "answer": answer, "hint": 1, "why": "Проверил по формуле"}).text
    assert "Пояснение сохранено" in res and 'id="hints"' not in res
    assert learn_aid.hint_used(conn, sid, exam_id, ref) == 0
    assert learn_aid.hint_stats(conn, sid)["full"] == 1
    assert learn_aid.notes_recent(conn, sid)[0]["hints"] == 2
