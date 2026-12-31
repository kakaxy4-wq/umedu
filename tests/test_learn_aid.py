"""Входные проверки, подсказки и пояснения в школе и на ОГЭ."""
import ast
import html
import json
import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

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


def _hidden(page, name):
    """Значение скрытого поля формы."""
    return html.unescape(re.search(r'name="%s" value="([^"]*)"' % name, page).group(1))


def _entry_form(page):
    """Скрытые поля формы входной проверки — как их отправит браузер вместе с ответами."""
    return {name: _hidden(page, name) for name in ("check", "items", "attempt")}


def _entry_items(page):
    return json.loads(_hidden(page, "items"))


def _entry_rows(conn, sid, scope=None, topic=None):
    """Строки entry_check ученика — все или одной области и темы — по порядку."""
    sql, args = "SELECT * FROM entry_check WHERE student_id = ?", [sid]
    if scope:
        sql += " AND scope = ? AND topic = ?"
        args += [scope, topic]
    return conn.execute(sql + " ORDER BY id", args).fetchall()


def _tables(conn):
    names = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {name: [tuple(r) for r in conn.execute(f'PRAGMA table_info("{name}")')] for name, in names}


SCHEMA_COMMIT = "2b0235f"          # схема, с которой обновляем рабочую базу (1.6.7)


def _has_commit(root, ref):
    """Есть ли коммит в локальном репозитории. Мелкий клон (clone --depth, checkout с fetch-depth: 1) его
    не приносит; в каталоге без .git git тоже ничего не найдёт."""
    probe = subprocess.run(["git", "cat-file", "-e", ref + "^{commit}"], cwd=root, capture_output=True)
    return probe.returncode == 0


def test_migrate_production_schema(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    if not _has_commit(root, SCHEMA_COMMIT):
        pytest.skip("в этом клоне нет коммита %s: нужна полная история (в CI — checkout с fetch-depth: 0)" % SCHEMA_COMMIT)
    old = subprocess.check_output(["git", "show", SCHEMA_COMMIT + ":app/db.py"], cwd=root, text=True)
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
        assert after.keys() - before.keys() == {
            "entry_check", "hint_log", "thought_note", "u2_star_award", "u2_xp_event", "u2_parent_prize", "sqlite_sequence",
            "user_recovery_code", "parent_recovery_code", "school_assignment", "school_weekly_check", "school_challenge",
        }
        unchanged = before.keys() - {"primary_attempt", "u2_prefs"}
        assert {k: after[k] for k in unchanged} == {k: before[k] for k in unchanged}
        assert after["primary_attempt"] == before["primary_attempt"] + [(6, "hint_level", "INTEGER", 0, None, 0)]
        assert after["u2_prefs"] == before["u2_prefs"] + [
            (2, "bg_theme", "TEXT", 1, "''", 0),
            (3, "reduce_motion", "INTEGER", 1, "0", 0),
        ]
        assert tuple(conn.execute("SELECT * FROM users").fetchone()) == legacy_rows[0]
        assert tuple(conn.execute("SELECT * FROM primary_attempt").fetchone()) == (*legacy_rows[1], None)
        snapshot = list(conn.iterdump())
    init_db()
    with connect() as conn:
        assert list(conn.iterdump()) == snapshot


@pytest.mark.parametrize("grade,mod,number", [(3, primary, 3), (4, primary, 3), (8, junior, 2)])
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
        before = len(_entry_rows(conn, sid, scope, topic))
        page = client.get(url).text
        assert f"Входная проверка: {topic}" in page
        assert _entry_items(client.get(url).text) == _entry_items(page)     # обновление страницы — тот же набор
        assert len(_entry_rows(conn, sid, scope, topic)) == before          # GET ничего не пишет
        items = _entry_items(page)
        tasks = [mod.get_task(tid) for tid in items]
        assert 5 <= len(tasks) <= 7 and all(t["topic"] == topic for t in tasks)
        data = {**_entry_form(page), "csrf": csrf}
        for i, t in enumerate(tasks):
            assert f'name="a{i}"' in page
            if t["choices"]:
                assert f'type="radio" name="a{i}"' in page
            data[f"a{i}"] = "ошибка" if i < wrong else t["accept"][0]
        result = client.post(url, data=data)
        assert result.status_code == 200 and f"Верно {len(tasks) - wrong} из {len(tasks)}" in result.text
        assert result.text.count("Правильный ответ:") == wrong
        assert 'Тренировать тему' in result.text and "Разобраться</a>" in result.text   # 4 класс — с 1.6.19
        rows = _entry_rows(conn, sid, scope, topic)
        assert len(rows) == before + 1                                    # ровно одна новая — и завершённая
        row = dict(rows[-1])
        assert row["finished_at"] and row["tasks"] == json.dumps(items)
        assert (row["status"], row["right_count"], row["total"]) == (status, len(tasks) - wrong, len(tasks))
        assert f'entry-chip {status}' in client.get("/u2/p/math").text
        repeated = client.post(url, data=data, follow_redirects=False)
        assert repeated.status_code == 303
        assert [dict(r) for r in _entry_rows(conn, sid, scope, topic)] == [dict(r) for r in rows]
    if grade == 8:
        plan = junior.today_plan(conn, sid, grade)
        first = next(t for t in plan["items"] if t["subject"] == "math" and t["kind"] == "task")
        assert (first["topic"], first["why"]) == (topic, "пробел")


@pytest.fixture(params=["school", "oge"])
def entry_case(client, request):
    """Страница входной проверки — тема начальной школы и номер ОГЭ: адрес и как ответить на всё верно."""
    if request.param == "school":
        _child(client, 4, "once4", "Ученик")
        sid = sid_of("once4")
        return SimpleNamespace(
            csrf=_student(client, sid), sid=sid, school=True, url="/u2/entry/math/3",
            scope=learn_aid.school_scope(4, "math", True), topic=learn_aid.topics_of(primary, 4, "math")[2],
            answers=lambda items: {f"a{i}": primary.get_task(tid)["accept"][0] for i, tid in enumerate(items)})
    from app import u2_web
    exam_id = "oge-math-2026"
    csrf = login(client, "student")
    client.post("/u2/start", data={"csrf": csrf, "exam_id": exam_id, "goal": 4})
    return SimpleNamespace(
        csrf=csrf, sid=sid_of(), school=False, url=f"/u2/check/{exam_id}/9", scope=exam_id, topic="9",
        answers=lambda seeds: {f"a{i}": u2_web._variant(exam_id, 9, s)["answer"] for i, s in enumerate(seeds)})


def test_entry_row_only_on_submit_and_one_per_form(client, entry_case):
    """GET страницы входной проверки ничего не пишет; POST создаёт ровно одну завершённую строку;
    повторный POST той же формы (двойное нажатие, обновление страницы результата) второй не создаёт."""
    conn = connect()
    page = client.get(entry_case.url).text
    assert _entry_items(client.get(entry_case.url).text) == _entry_items(page)   # два захода — один набор
    assert _entry_rows(conn, entry_case.sid) == []
    data = {**_entry_form(page), "csrf": entry_case.csrf, **entry_case.answers(_entry_items(page))}
    result = client.post(entry_case.url, data=data)
    items = _entry_items(page)
    assert result.status_code == 200 and f"Верно {len(items)} из {len(items)}" in result.text
    rows = _entry_rows(conn, entry_case.sid)
    assert len(rows) == 1
    assert (rows[0]["finished_at"] is not None, rows[0]["status"], rows[0]["tasks"]) == (True, "know", json.dumps(items))
    assert learn_aid.status_map(conn, entry_case.sid, entry_case.scope) == {entry_case.topic: "know"}
    repeated = client.post(entry_case.url, data=data, follow_redirects=False)
    assert repeated.status_code == 303
    assert [tuple(r) for r in _entry_rows(conn, entry_case.sid)] == [tuple(r) for r in rows]


def test_entry_retake_is_a_new_attempt(client, entry_case):
    """После сдачи новый заход — следующая попытка: пишется отдельной строкой, старая не трогается."""
    conn = connect()
    page = client.get(entry_case.url).text
    first = client.post(entry_case.url, data={**_entry_form(page), "csrf": entry_case.csrf,
                                              **entry_case.answers(_entry_items(page))})
    assert first.status_code == 200
    page = client.get(entry_case.url).text
    assert _hidden(page, "attempt") == "1" and len(_entry_rows(conn, entry_case.sid)) == 1   # и снова без записи
    result = client.post(entry_case.url, data={**_entry_form(page), "csrf": entry_case.csrf,
                                               **entry_case.answers(_entry_items(page))})
    assert result.status_code == 200
    assert len(_entry_rows(conn, entry_case.sid, entry_case.scope, entry_case.topic)) == 2


def test_entry_post_without_valid_form_writes_nothing(client, entry_case):
    """POST без набора, с битым набором, с заданиями другой темы, с чужим № попытки или чужой проверкой
    запись не создаёт — форма возвращается на страницу."""
    conn = connect()
    page = client.get(entry_case.url).text
    items = _entry_items(page)
    data = {**_entry_form(page), "csrf": entry_case.csrf, **entry_case.answers(items)}
    forged = [{"csrf": entry_case.csrf},                                   # совсем без набора
              {k: v for k, v in data.items() if k != "items"},
              {**data, "items": "не json"},
              {**data, "items": json.dumps(items[:2])},                    # меньше пяти вопросов
              {**data, "items": json.dumps(items[:1] * len(items))},       # повторы
              {**data, "attempt": "3"},                                    # № попытки не тот, что на странице
              {**data, "check": "99999"}]                                  # чужая или несуществующая проверка
    if entry_case.school:
        other = [t["id"] for t in primary.tasks_for(4, "math") if t["topic"] != entry_case.topic]
        assert len(other) >= len(items)
        forged.append({**data, "items": json.dumps(other[:len(items)])})   # задания другой темы
    for form in forged:
        assert client.post(entry_case.url, data=form, follow_redirects=False).status_code == 303, form
    assert _entry_rows(conn, entry_case.sid) == []


def _stale_flags_off():
    """База, какой она была до первого старта 1.6.10: флаг закрытия «хвостов» entry_check ещё не ставился."""
    with connect() as c:
        c.execute("DELETE FROM settings WHERE key = 'entry_stale_closed'")


def _entry_open(client, entry_case):
    """Открытая строка entry_check — как её оставил заход старой версии (GET до 1.6.8 писал в базу)."""
    items = _entry_items(client.get(entry_case.url).text)
    with connect() as writer:
        cid = learn_aid.entry_create(writer, entry_case.sid, entry_case.scope, entry_case.topic, items)
    return cid, items


def _entry_state(rows):
    return [(r["id"], r["status"], bool(r["finished_at"])) for r in rows]


def test_entry_opened_before_update_is_closed_not_finished(client, entry_case):
    """Открытая строка, созданная при заходе старой версией, — брошенный «хвост», а не начатая попытка (1.6.10).
    При старте её закрывают статусом 'stale': GET больше не возвращает старый check id (набор — по № попытки,
    который хвост не увеличивает), POST со старым check id не принимается. Строка и её данные на месте, finished_at
    пуст. Обычная сдача — первая попытка новой строкой; хвост не стал «знаю», в историю и прогноз ОГЭ не попал."""
    conn = connect()
    cid, items = _entry_open(client, entry_case)
    before = [dict(r) for r in _entry_rows(conn, entry_case.sid)]     # dict, не tuple: ниже берём поля по имени
    keep = ("student_id", "scope", "topic", "tasks", "created_at", "right_count", "total", "answers")
    _stale_flags_off()
    init_db()                                                   # старт сервера после обновления
    rows = _entry_rows(conn, entry_case.sid)
    assert _entry_state(rows) == [(cid, "stale", False)]
    assert [rows[0][k] for k in keep] == [before[0][k] for k in keep]       # данные строки на месте
    assert learn_aid.entry_count(conn, entry_case.sid, entry_case.scope, entry_case.topic) == 0
    assert learn_aid.status_map(conn, entry_case.sid, entry_case.scope) == {}
    assert learn_aid.results(conn, entry_case.sid) == []
    page = client.get(entry_case.url).text
    assert _hidden(page, "check") == "0" and _hidden(page, "attempt") == "0"   # не старый check id, № попытки не вырос
    assert _entry_items(page) == items
    assert _entry_state(_entry_rows(conn, entry_case.sid)) == [(cid, "stale", False)]      # GET ничего не пишет
    old = {**_entry_form(page), "check": str(cid), "csrf": entry_case.csrf, **entry_case.answers(items)}
    assert client.post(entry_case.url, data=old, follow_redirects=False).status_code == 303  # вкладка, открытая до обновления
    assert _entry_state(_entry_rows(conn, entry_case.sid)) == [(cid, "stale", False)]
    if not entry_case.school:
        from app import knowledge
        states = knowledge.load_states(conn, entry_case.sid, entry_case.scope)
        assert states.get(9, {}).get("self_source") != "know"      # «хвост» не поднимает прогноз ОГЭ
    assert client.post(entry_case.url, data={**_entry_form(page), "csrf": entry_case.csrf,
                                             **entry_case.answers(items)}).status_code == 200
    rows = _entry_rows(conn, entry_case.sid)
    assert _entry_state(rows) == [(cid, "stale", False), (rows[1]["id"], "know", True)] and rows[1]["id"] != cid
    assert learn_aid.entry_count(conn, entry_case.sid, entry_case.scope, entry_case.topic) == 1
    assert learn_aid.status_map(conn, entry_case.sid, entry_case.scope) == {entry_case.topic: "know"}
    assert [r["id"] for r in learn_aid.results(conn, entry_case.sid)] == [rows[1]["id"]]   # в истории только сданные
    if not entry_case.school:
        assert knowledge.load_states(conn, entry_case.sid, entry_case.scope)[9]["self_source"] == "know"


def test_entry_stale_closed_at_startup_once(client, entry_case):
    """Старт после обновления: открытые строки закрываются статусом 'stale', сданные не меняются, повторный старт —
    no-op (флаг в settings, снимок базы тот же). Схема не меняется — только статус у существующих строк."""
    conn = connect()
    items = _entry_items(client.get(entry_case.url).text)
    with connect() as writer:
        _, done = learn_aid.entry_submit(writer, entry_case.sid, entry_case.scope, entry_case.topic, items,
                                         [True] * len(items), ["ok"] * len(items), 0)          # сданная проверка
    # «хвосты» — вне блока writer: он держит транзакцию, а _entry_open пишет через своё соединение (иначе locked)
    tails = [_entry_open(client, entry_case)[0] for _ in range(2)]
    before = {r["id"]: dict(r) for r in _entry_rows(conn, entry_case.sid)}
    _stale_flags_off()
    init_db()
    rows = _entry_rows(conn, entry_case.sid)
    assert _entry_state(rows) == [(done, "know", True)] + [(i, "stale", False) for i in tails]
    assert dict(rows[0]) == before[done]                                # сданную не трогали
    for r in rows[1:]:
        assert [k for k in r.keys() if r[k] != before[r["id"]][k]] == ["status"]   # у «хвоста» поменялось только это
    assert conn.execute("SELECT value FROM settings WHERE key = 'entry_stale_closed'").fetchone()[0] == "1"
    with connect() as c:
        dump = list(c.iterdump())
    init_db()
    with connect() as c:
        assert list(c.iterdump()) == dump                               # повторный прогон — ничего не меняется
    with connect() as writer:
        assert learn_aid.close_stale(writer) == 0                       # и вручную повторно — no-op
    assert _entry_state(_entry_rows(conn, entry_case.sid)) == _entry_state(rows)


def test_entry_left_open_after_startup_is_closed_on_next_submit(client, entry_case):
    """Строка, оставшаяся открытой уже после старта (сбой между созданием и сдачей), в счёт не попадает
    (№ попытки, отметки, история) и закрывается лениво при следующей отправке ответов."""
    conn = connect()
    cid, items = _entry_open(client, entry_case)
    assert learn_aid.entry_count(conn, entry_case.sid, entry_case.scope, entry_case.topic) == 0
    assert learn_aid.status_map(conn, entry_case.sid, entry_case.scope) == {}
    assert learn_aid.results(conn, entry_case.sid) == []
    assert client.post(entry_case.url, data={**_entry_form(client.get(entry_case.url).text), "csrf": entry_case.csrf,
                                             **entry_case.answers(items)}).status_code == 200
    rows = _entry_rows(conn, entry_case.sid)
    assert _entry_state(rows) == [(cid, "stale", False), (rows[1]["id"], "know", True)]
    assert rows[1]["total"] == len(items)
    assert learn_aid.entry_count(conn, entry_case.sid, entry_case.scope, entry_case.topic) == 1
    assert [r["id"] for r in learn_aid.results(conn, entry_case.sid)] == [rows[1]["id"]]


def test_entry_finish_refuses_stale_row(client, entry_case):
    """Закрытый «хвост» нельзя досдать даже напрямую: он не «знаю» и не «пробел»."""
    conn = connect()
    cid, items = _entry_open(client, entry_case)
    with connect() as writer:
        assert learn_aid.close_stale(writer) == 1 and learn_aid.close_stale(writer) == 0
        assert learn_aid.entry_finish(writer, entry_case.sid, cid, [True] * len(items), ["да"] * len(items)) is None
        assert learn_aid.close_stale(writer, entry_case.sid) == 0
    row = _entry_rows(conn, entry_case.sid)[0]
    assert (row["status"], row["finished_at"], row["right_count"], row["total"]) == ("stale", None, None, None)


def _entry_set(sid, scope, mod, grade, topic, attempt):
    return [t["id"] for t in learn_aid.pick_entry_tasks(mod, grade, "math", topic,
                                                        rng=learn_aid.entry_rng(sid, scope, topic, attempt))]


def test_entry_set_is_deterministic_and_submit_checks_attempt(client):
    """Набор темы (вместе с добором генератором) повторяется по (ученик, тема, № попытки) и меняется
    с попыткой; entry_submit пишет только при совпавшем № попытки — пересдача даже с тем же набором
    отдельная, повторный POST — нет."""
    sid = sid_of()
    with connect() as conn:
        for mod, grade, number in ((primary, 4, 3), (junior, 8, 2)):
            topic = learn_aid.topics_of(mod, grade, "math")[number - 1]
            scope = learn_aid.school_scope(grade, "math", mod is primary)
            first = _entry_set(sid, scope, mod, grade, topic, 0)
            assert first == _entry_set(sid, scope, mod, grade, topic, 0) and 5 <= len(first) <= 7
            assert first != _entry_set(sid, scope, mod, grade, topic, 1)
            right = [True] * len(first)
            assert learn_aid.entry_submit(conn, sid, scope, topic, first, right, ["да"] * len(first), 1) == (None, None)
            assert learn_aid.entry_submit(conn, sid, scope, topic, first, right, ["да"] * len(first), None) == (None, None)
            assert _entry_rows(conn, sid, scope, topic) == []
            out, cid = learn_aid.entry_submit(conn, sid, scope, topic, first, right, ["да"] * len(first), 0)
            assert out == {"right": len(first), "total": len(first), "status": "know"} and cid
            assert learn_aid.entry_submit(conn, sid, scope, topic, first, right, ["да"] * len(first), 0) == (None, None)
            assert len(_entry_rows(conn, sid, scope, topic)) == 1
            out, _ = learn_aid.entry_submit(conn, sid, scope, topic, first, [False] * len(first), [""] * len(first), 1)
            assert out == {"right": 0, "total": len(first), "status": "gap"}
            assert [r["status"] for r in _entry_rows(conn, sid, scope, topic)] == ["know", "gap"]
            assert learn_aid.status_map(conn, sid, scope) == {topic: "gap"}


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
    entry_page = client.get(entry_url).text
    entry_items = _entry_items(entry_page)
    client.post(entry_url, data={**_entry_form(entry_page), "csrf": csrf})
    rows_a = _entry_rows(conn, sid_a)
    assert len(rows_a) == 1 and rows_a[0]["finished_at"]
    row_a = dict(rows_a[0])
    assert row_a["tasks"] == json.dumps(entry_items)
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
    assert client.get(entry_url).status_code == 200
    assert conn.execute("SELECT COUNT(*) FROM entry_check WHERE student_id = ?", (sid_b,)).fetchone()[0] == 0
    foreign = client.post(entry_url, data={"check": row_a["id"], "csrf": csrf_b}, follow_redirects=False)
    assert foreign.status_code == 303
    assert dict(learn_aid.entry_row(conn, sid_a, row_a["id"])) == row_a
    assert conn.execute("SELECT COUNT(*) FROM entry_check WHERE student_id = ?", (sid_b,)).fetchone()[0] == 0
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
    page = client.get(check_url).text
    seeds = _entry_items(page)
    assert len(set(seeds)) == len(seeds) == 5
    data = {f"a{i}": u2_web._variant(exam_id, 9, s)["answer"] for i, s in enumerate(seeds)}
    data.update(a0="нет", a1="нет", a2="нет")
    res = client.post(check_url, data={**data, "csrf": csrf, **_entry_form(page)})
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
