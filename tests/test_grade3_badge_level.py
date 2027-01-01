"""3 класс после QA 1.6.46 (два P2): звёздочка задания — SVG-значок с подписью вместо символа «★» в условии;
уровень темы (1–3) виден на карточках тем, а на экране ответа — строка только при реальном изменении уровня
именно этой темы. Хранимые данные (банк, итоги проверок, заметки) не менялись; 4 класс и младший путь как были."""
import html as html_mod
import json
import re
import sqlite3
from pathlib import Path

import pytest

from app import challenge, config, db, learn_aid, primary, primary_difficulty, try_pool, weekly_check
from test_app import client  # noqa: F401
from test_grade4 import _csrf, _student, _umedu

LABEL = "Задание со звёздочкой"
RAW_STAR = "★"
PICTOGRAPH = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF]")
TABLE = "Таблица умножения"
STAR, PLAIN, LEVEL2 = "m3-30", "m3-01", "m3-27"      # со звёздочкой / базовое / уровень 2 — все тема TABLE
UP2 = [("is-up", "Уровень темы повышен: 2 из 3")]
UP3 = [("is-up", "Уровень темы повышен: 3 из 3")]
DOWN = [("is-down", "Уровень темы: 1 из 3, потренируемся ещё")]
ROOT = Path(__file__).resolve().parents[1] / "app"


def _icons():
    from app.main import templates
    return templates.env.get_template("u2/_icons.html").module


def _badges(page):
    """Значки на странице: (подпись видна, svg значка) — в порядке появления."""
    return [(bool(text), svg) for text, svg in re.findall(
        r'<span class="jr-star( is-text)?" title="%s"(?: role="img" aria-label="%s")?>(<svg\b.*?</svg>)'
        r'<span class="jr-star-text">%s</span></span>' % (LABEL, LABEL, LABEL), page, re.S)]


def _level_lines(page):
    """Строки об изменении уровня темы на экране результата: (класс, текст)."""
    return re.findall(r'<p class="jr-level-note (is-up|is-down)" role="status">([^<]+)</p>', page)


def _answer(client, csrf, tid, given, why=""):
    return client.post("/u2/p/math/%s" % tid, data={"csrf": csrf, "answer": given, "why": why}).text


def _right(client, csrf, tid, why=""):
    return _answer(client, csrf, tid, primary.get_task(tid)["accept"][0], why)


def _wrong(client, csrf, tid):
    return _answer(client, csrf, tid, "совсем-не-так")


def _hidden(page, name):
    return html_mod.unescape(re.search(r'name="%s" value="([^"]*)"' % name, page).group(1))


def _as_parent(client, grade):
    """Войти родителем ребёнка, созданного _student (семейный кабинет mama<класс>), — страница ребёнка."""
    client.cookies.clear()
    assert client.post("/family/login", data={"username": "mama%d" % grade, "password": "dlinnyi-parol"},
                       follow_redirects=False).status_code == 303


def _as_child(client, name):
    client.cookies.clear()
    assert client.post("/login", data={"username": name, "password": "kot-luna-27"},
                       follow_redirects=False).status_code == 303


# ------------------------------------------------------------------ банк и проекция для показа
def test_star_is_exactly_the_task_marker_and_bank_is_untouched():
    stars = [t for t in primary.tasks_for(3) if t.get("level") == 3]
    assert len(stars) == 20
    assert {t["id"] for t in stars} == {t["id"] for t in primary.tasks_for(3) + primary.tasks_for(4) if primary.is_star(t)}
    for t in primary.tasks_for(3) + primary.tasks_for(4):
        shown = primary.public(t)
        assert primary.is_star(t) == (t in stars), t["id"]
        assert ("star" in shown) == (t in stars), t["id"]
        assert "star" not in shown or shown["star"] is True, t["id"]
        assert shown["prompt"] == (t["prompt"][2:] if t in stars else t["prompt"]), t["id"]
        assert not shown["prompt"].startswith(RAW_STAR), t["id"]
    # банк как был: маркер остался в хранимом условии, самого признака в задании нет
    assert all(t["prompt"].startswith("★ ") for t in stars)
    assert primary.BY_ID[STAR]["prompt"] == "★ " + primary.public(primary.BY_ID[STAR])["prompt"]
    assert primary.BY_ID[STAR]["level"] == 3 and "star" not in primary.BY_ID[STAR]
    assert primary.STAR_LABEL == LABEL and primary.STAR_MARK == "★ "
    # не звёздочка задания: другой класс или уровень, «☆», звезда не в начале или без пробела — текст как был
    base = primary.BY_ID[STAR]
    for task in ({**base, "grade": 4}, {**base, "level": 2}, {**base, "level": 1},
                 {**base, "prompt": "☆ " + base["prompt"][2:]}, {**base, "prompt": "Слово ★ в середине"},
                 {**base, "prompt": "★" + base["prompt"][2:]}, {**base, "prompt": ""},
                 {**primary.BY_ID[PLAIN], "prompt": "★ " + primary.BY_ID[PLAIN]["prompt"]}):
        assert not primary.is_star(task), task
        assert primary.public(task)["prompt"] == task["prompt"] and "star" not in primary.public(task), task
    for task in ({"grade": 3, "level": 3}, {"grade": 3, "level": 3, "prompt": None}, {}):
        assert not primary.is_star(task) and primary.shown_prompt(task) == "", task


def test_shown_item_converts_old_stored_rows_and_leaves_the_rest():
    old = {"id": STAR, "prompt": "★ Восемь команд…", "ok": True}
    assert primary.shown_item(old) == {"id": STAR, "prompt": "Восемь команд…", "ok": True, "star": True}
    assert old["prompt"].startswith("★ ")                                    # сохранённая запись не менялась
    new = {"id": STAR, "prompt": "Восемь команд…", "star": True}
    assert primary.shown_item(new) == new
    assert primary.shown_item({"task_id": STAR, "prompt": "★ Заметка"}, id_key="task_id") == {
        "task_id": STAR, "prompt": "Заметка", "star": True}
    for item in ({"id": PLAIN, "prompt": "★ Не уровень 3"},               # задание 3 класса без звёздочки
                 {"id": "m4-01", "prompt": "★ 47 × 23"},                   # другой класс
                 {"id": STAR, "prompt": "Звезда ★ в середине"},            # маркер не в начале
                 {"id": "m3-99", "prompt": "★ Нет такого задания"},        # id вне банка
                 {"prompt": "★ Без id"}, {"id": 5, "prompt": "★ Числовой id"},
                 {"id": None, "prompt": "★ Пустой id"}):
        assert primary.shown_item(item) == item, item
    assert primary.shown_item({"id": STAR, "prompt": "★ <script>x</script>"})["prompt"] == "<script>x</script>"


@pytest.fixture
def conn():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(db.SCHEMA)
    yield connection
    connection.close()


def _record(conn, tid, sid=1, ok=True, why=""):
    task = primary.get_task(tid)
    return primary.record(conn, sid, task, ok, task["accept"][0] if ok else "ошибка", why=why)


def test_views_carry_topic_levels_for_grade3_only(conn):
    for tid in (PLAIN, "m3-02", "m3-03", STAR):
        _record(conn, tid)
    _record(conn, STAR, why="Сначала посчитал все ленты")
    view = primary.subject_view(conn, 1, 3, "math")
    levels = {g["topic"]: (g["level"], g["level_text"]) for g in view["groups"]}
    assert len(levels) == 7 and levels[TABLE] == (2, "Уровень темы: 2 из 3")
    assert all(v == (1, "Уровень темы: 1 из 3") for topic, v in levels.items() if topic != TABLE)
    school = primary.school_view(conn, 1, 3)
    assert [s["level_text"] for s in school["subjects"]] == [
        "Уровень темы: 2 из 3", "Уровень темы: 1 из 3", "Уровень темы: 1 из 3"]
    # «Последние успехи» и заметка «как думал»: условие без маркера, с признаком star; в базе — как было
    recent = primary.summary(conn, 1, 3)["recent"]
    assert [(r["id"] if "id" in r else r["topic"], r["star"]) for r in recent][:2] == [(TABLE, True), (TABLE, True)]
    assert all(r["star"] and not r["prompt"].startswith("★ ") for r in recent[:2])
    assert all(r["star"] is False and r["prompt"] == primary.get_task(tid)["prompt"]
               for r, tid in zip(recent[2:], ("m3-03", "m3-02", PLAIN)))
    note = learn_aid.notes_recent(conn, 1)[0]
    assert (note["star"], note["prompt"]) == (True, primary.BY_ID[STAR]["prompt"][2:])
    assert conn.execute("SELECT prompt FROM thought_note").fetchone()[0] == primary.BY_ID[STAR]["prompt"][:160]
    # 4 класс: уровней тем нет — ни на карточках, ни под «Выбрано»
    _record(conn, "m4-01")
    fourth = primary.subject_view(conn, 1, 4, "math")
    assert fourth["groups"] and all("level" not in g and "level_text" not in g for g in fourth["groups"])
    assert all(s["level_text"] is None for s in primary.school_view(conn, 1, 4)["subjects"])
    assert primary.topic_level(conn, 1, 4, "math", "Умножение и деление") is None
    assert primary.level_change(conn, 1, 4, "math", "Умножение и деление", 1) is None


def test_level_change_text_for_both_directions_and_limits(conn):
    for _ in range(3):
        _record(conn, PLAIN)
    assert primary.topic_level(conn, 1, 3, "math", TABLE) == 2
    assert primary.level_change(conn, 1, 3, "math", TABLE, 1) == {"text": "Уровень темы повышен: 2 из 3", "up": True}
    assert primary.level_change(conn, 1, 3, "math", TABLE, 2) is None            # уровень не изменился
    assert primary.level_change(conn, 1, 3, "math", TABLE, None) is None         # до ответа уровня не было
    assert primary.level_change(conn, 1, 3, "math", "Деление", 1) is None        # другая тема не менялась
    for _ in range(2):
        _record(conn, PLAIN, ok=False)
    assert primary.topic_level(conn, 1, 3, "math", TABLE) == 1
    assert primary.level_change(conn, 1, 3, "math", TABLE, 2) == {
        "text": "Уровень темы: 1 из 3, потренируемся ещё", "up": False}
    for _ in range(3):
        _record(conn, LEVEL2)
    for _ in range(3):
        _record(conn, "m3-28")
    assert primary.topic_level(conn, 1, 3, "math", TABLE) == 3
    assert primary.level_change(conn, 1, 3, "math", TABLE, 2) == {"text": "Уровень темы повышен: 3 из 3", "up": True}
    assert primary.level_text(2) == "Уровень темы: 2 из 3" and primary_difficulty.LEVEL_MAX == 3


# ------------------------------------------------------------------ страницы ученика: значок
def test_star_task_page_shows_svg_badge_with_visible_label(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "g3starp", grade=3)
    star_icon = str(_icons().star_icon())
    prompt = primary.BY_ID[STAR]["prompt"][2:]
    page = client.get("/u2/p/math/%s" % STAR).text
    body = page.split("<body", 1)[1].replace("✓", "")
    assert RAW_STAR not in page and not PICTOGRAPH.search(body), PICTOGRAPH.search(body) and PICTOGRAPH.search(body)[0]
    assert _badges(page) == [(True, star_icon)]
    heading = re.search(r'<h1 class="u2-h1 jr-prompt[^"]*">(.*?)</h1>', page, re.S).group(1)
    assert heading.startswith('<span class="jr-star is-text" title="%s">' % LABEL) and heading.endswith(prompt)
    assert '<svg class="ui-ico" viewBox="0 0 24 24" aria-hidden="true"' in heading
    assert 'title="%s"' % LABEL in page and 'role="img"' not in page           # подпись видна — role="img" не нужен
    # обычное задание той же темы — без значка и без маркера
    plain = client.get("/u2/p/math/%s" % LEVEL2).text
    assert not _badges(plain) and LABEL not in plain and RAW_STAR not in plain
    assert primary.BY_ID[LEVEL2]["prompt"] in plain
    # экраны результата («Почти!», «Пока не так», «Верно!»): значок при условии, сырого символа нет
    csrf = _csrf(client.get("/u2/subjects").text)
    wrong = _wrong(client, csrf, STAR)
    assert "Почти!" in wrong and _badges(wrong) == [(True, star_icon)] and RAW_STAR not in wrong
    again = _wrong(client, csrf, STAR)
    assert "Пока не так" in again and _badges(again) == [(True, star_icon)] and RAW_STAR not in again
    right = _right(client, csrf, STAR)
    assert "Верно!" in right and _badges(right) == [(True, star_icon)] and RAW_STAR not in right
    assert _level_lines(right) == [] and _level_lines(again) == [] and _level_lines(wrong) == []


def test_task_page_escapes_prompt_text_and_badge_holds_no_task_text(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "g3starx", grade=3)
    hostile = '★ <script>alert(1)</script> «x» & y'
    monkeypatch.setitem(primary.BY_ID[STAR], "prompt", hostile)
    page = client.get("/u2/p/math/%s" % STAR).text
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt; «x» &amp; y" in page
    text, svg = _badges(page)[0]
    assert text and svg == str(_icons().star_icon())                          # значок — только макрос
    opening = "".join(re.findall(r'<span class="jr-star(?: is-text)?"[^>]*>', page))
    assert opening == '<span class="jr-star is-text" title="%s">' % LABEL      # текст задания не попал в атрибуты
    assert primary.BY_ID[STAR]["prompt"] == hostile                            # банк не поменяли


def test_today_and_subject_pages_show_star_badge_without_raw_star(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    sid = _student(client, "g3startoday", grade=3)
    from app.db import connect
    with connect() as conn:   # задание со звёздочкой — первым слотом сегодняшнего плана (математика)
        conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, 0, ?)",
                     (sid, config.today().isoformat(), STAR))
    star_icon = str(_icons().star_icon())
    prompt = primary.BY_ID[STAR]["prompt"][2:]
    icon = '<span class="jr-star" title="%s" role="img" aria-label="%s">' % (LABEL, LABEL)
    badge = icon + star_icon + '<span class="jr-star-text">%s</span></span>' % LABEL
    today = client.get("/u2/today").text
    assert RAW_STAR not in today
    assert _badges(today) == [(False, star_icon), (False, star_icon)]         # главное задание дня и карточка плана
    assert '<h2>%s %s</h2>' % (badge, prompt) in today
    assert '<p class="jr-prompt">%s %s</p>' % (badge, prompt) in today
    assert today.count('<span class="jr-star-text">%s</span>' % LABEL) == 2    # подпись скрыта визуально, но есть
    subject = client.get("/u2/p/math").text                        # семь тем — в каждой одно задание со звёздочкой
    assert RAW_STAR not in subject and _badges(subject) == [(False, star_icon)] * 7 and LABEL in subject
    row = re.search(r'<li><a href="/u2/p/math/%s">(.*?)</a></li>' % STAR, subject, re.S).group(1)
    assert row == "%s %s" % (badge, prompt)
    assert 'href="/u2/p/math/%s">%s</a>' % (LEVEL2, primary.BY_ID[LEVEL2]["prompt"]) in subject   # сосед без значка


def test_weekly_check_and_challenge_items_show_star_badge(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    sid = _student(client, "g3starcheck", grade=3)
    math = primary.SUBJECT_BY_ID["math"]
    items = [weekly_check._item_for_task(primary.get_task(tid), math) for tid in (STAR, PLAIN)]
    assert items[0]["star"] is True and items[0]["prompt"] == primary.BY_ID[STAR]["prompt"][2:]
    assert "star" not in items[1] and items[1]["prompt"] == primary.BY_ID[PLAIN]["prompt"]
    assert challenge._item_for_task(primary.get_task(STAR), "math", "Математика")["star"] is True
    monkeypatch.setattr(weekly_check, "pick_items", lambda conn, sid_, st, today: [dict(it) for it in items])
    monkeypatch.setattr(challenge, "pick_items", lambda grade, today: ([dict(items[0])], "Умножение и деление"))
    star_icon = str(_icons().star_icon())
    icon = '<span class="jr-star" title="%s" role="img" aria-label="%s">' % (LABEL, LABEL)
    week = weekly_check.monday(config.today()).isoformat()
    csrf = _csrf(client.get("/u2/subjects").text)
    form = client.get("/u2/weekly-check/mock").text
    assert _badges(form) == [(False, star_icon)] and form.count(icon) == 1 and RAW_STAR not in form
    done = client.post("/u2/weekly-check/mock", data={"csrf": csrf, "week": week, "a0": "4", "a1": "неверно"}).text
    assert "1 из 2 верно" in done and _badges(done) == [(False, star_icon)] and RAW_STAR not in done
    run = client.get("/u2/challenge/run").text
    assert _badges(run) == [(False, star_icon)] and run.count(icon) == 1 and RAW_STAR not in run
    result = client.post("/u2/challenge/run", data={"csrf": csrf, "week": week, "a0": "неверно"}).text
    assert "Твой результат: 0 из 1" in result and _badges(result) == [(False, star_icon)] and RAW_STAR not in result
    # новые итоги хранятся уже без маркера и с признаком star; старые (с «★ » в тексте) приводятся при чтении
    from app.db import connect
    with connect() as conn:
        stored = [json.loads(r[0]) for r in conn.execute(
            "SELECT items FROM school_weekly_check WHERE student_id = ? UNION ALL "
            "SELECT items FROM school_challenge WHERE student_id = ?", (sid, sid))]
    assert [[(it["id"], it["prompt"] == primary.get_task(it["id"])["prompt"][2:] if it["id"] == STAR else
              it["prompt"] == primary.get_task(it["id"])["prompt"], it.get("star")) for it in rows] for rows in stored] == [
        [(STAR, True, True), (PLAIN, True, None)], [(STAR, True, True)]]
    assert all("★" not in json.dumps(rows, ensure_ascii=False) for rows in stored)
    old = [{"id": STAR, "prompt": "★ Старый итог", "ok": True}]
    row = {"items": json.dumps(old, ensure_ascii=False), "created_at": "2000-01-05T12:00:00", "week": "2000-01-03",
           "grade": 3, "theme": "Тема", "right_count": 1, "total": 1, "passed": 1}
    shown = [{"id": STAR, "prompt": "Старый итог", "ok": True, "star": True}]
    assert challenge._row_to_result(row)["items"] == shown
    assert weekly_check._row_to_result({k: v for k, v in row.items() if k not in ("theme", "passed")})["items"] == shown
    assert old[0]["prompt"] == "★ Старый итог"


def test_entry_check_pages_show_star_badge_and_level_line(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "g3starentry", grade=3)
    batches = {TABLE: [primary.get_task(tid) for tid in (STAR, PLAIN, "m3-02", "m3-03", "m3-04")]}
    monkeypatch.setattr(learn_aid, "pick_entry_tasks", lambda mod, grade, subject, topic, rng=None: list(
        batches.get(topic) or [t for t in primary.tasks_for(grade, subject) if t["topic"] == topic][:5]))
    url = "/u2/entry/math/1"
    star_icon = str(_icons().star_icon())
    page = client.get(url).text
    batch = batches[TABLE]
    assert _badges(page) == [(False, star_icon)] and RAW_STAR not in page
    assert re.search(r'<p><span class="jr-star"[^>]*>.*?</span></span> %s</p>' % re.escape(batch[0]["prompt"][2:]), page, re.S)

    def submit(answers, url=url):
        page = client.get(url).text
        form = {"csrf": _csrf(page), "check": "", "items": _hidden(page, "items"), "attempt": _hidden(page, "attempt")}
        return client.post(url, data={**form, **{"a%d" % i: a for i, a in enumerate(answers)}}).text

    all_right = [t["accept"][0] for t in batch]
    right = submit(all_right)
    assert "Верно 5 из 5" in right and _badges(right) == [(False, star_icon)] and RAW_STAR not in right
    assert _level_lines(right) == UP2                                     # проверка «знаю» подняла уровень темы 1 → 2
    assert re.search(r'<section class="u2-card entry-result know">\s*<h2>знаю</h2>\s*<p>Верно 5 из 5</p>\s*'
                     r'<p class="jr-level-note is-up" role="status">Уровень темы повышен: 2 из 3</p>', right)
    assert "Уровень темы" not in re.sub(r'<p class="jr-level-note[^>]*>[^<]*</p>', "", right)
    again = submit(all_right)                                             # вторая попытка: уровень уже 2 — строки нет
    assert "Верно 5 из 5" in again and _level_lines(again) == [] and "Уровень темы" not in again
    division = [t for t in primary.tasks_for(3, "math") if t["topic"] == "Деление"][:5]   # тема без звёздочки в наборе
    gap = submit(["неверно"] * 3 + [t["accept"][0] for t in division[3:]], "/u2/entry/math/2")
    assert "нужно разобраться" in gap and _level_lines(gap) == [] and "Уровень темы" not in gap   # уровень не меняла
    assert _badges(gap) == [] and RAW_STAR not in gap


def test_try_page_and_parent_cabinet_show_star_badge(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    sid = _student(client, "g3starparent", grade=3)
    star_icon = str(_icons().star_icon())
    prompt = primary.BY_ID[STAR]["prompt"][2:]
    # /try: в наборе пробных — задание со звёздочкой (в реальном наборе его нет — первые задания базы)
    monkeypatch.setitem(try_pool._pools, (3, "math"), [{"kind": "school", "grade": 3, "subject": "math", "id": STAR}])
    response = client.get("/try?grade=3&subject=math&n=0")
    assert response.status_code == 200
    page = response.text
    icon = '<span class="jr-star" title="%s" role="img" aria-label="%s">' % (LABEL, LABEL)
    badge = icon + star_icon + '<span class="jr-star-text">%s</span></span>' % LABEL
    assert _badges(page) == [(False, star_icon)] and RAW_STAR not in page
    assert '<h1 class="try-h1" id="try-task-h">%s %s</h1>' % (badge, prompt) in page
    shown = try_pool.public({"kind": "school", "grade": 3, "subject": "math", "id": STAR})
    assert shown["star"] is True and shown["heading"] == prompt and shown["lines"] == [prompt]
    # родитель: «Как думал ребёнок» и «Последние успехи» — условие без маркера, со значком; в базе заметка как была
    csrf = _csrf(client.get("/u2/subjects").text)
    assert "Верно!" in _right(client, csrf, STAR, why="Сначала посчитал все ленты")
    _as_parent(client, 3)
    card = client.get("/family/child/%d" % sid).text
    assert _badges(card) == [(False, star_icon), (False, star_icon)] and RAW_STAR not in card
    assert '<li><b>%s %s</b><p>Сначала посчитал все ленты</p>' % (badge, prompt) in card
    assert '<small class="muted">%s %s' % (badge, prompt[:40]) in card
    from app.db import connect
    with connect() as conn:
        assert conn.execute("SELECT prompt FROM thought_note WHERE student_id = ?", (sid,)).fetchone()[0] == (
            primary.BY_ID[STAR]["prompt"])


# ------------------------------------------------------------------ уровень темы: карточки и «Сегодня»
def test_topic_level_shown_on_cards_grade3_only(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    sid = _student(client, "g3level", grade=3)
    chip = '<span class="u2-chip jr-level-chip">Уровень темы: %d из 3</span>'
    line = '<p class="jr-topic-level">Уровень темы: %d из 3</p>'
    subject = client.get("/u2/p/math").text
    assert subject.count(chip % 1) == 7 and "Уровень темы: 2 из 3" not in subject        # семь тем — семь карточек
    today = client.get("/u2/today").text
    assert today.count(line % 1) == 3                                                     # три предмета — три текущие темы
    assert re.search(r'Уровень 1</span>\s*<span class="u2-gamif-label">\d+ из \d+ XP', today)   # уровень опыта — как был
    _as_parent(client, 3)
    card = client.get("/family/child/%d" % sid).text
    assert card.count(line % 1) == 3
    assert "Уровень темы" not in card.replace(line % 1, "")
    # после трёх верных подряд: на карточке темы, под «Выбрано» у ученика и у родителя — «Уровень темы: 2 из 3»
    _as_child(client, "g3level")
    csrf = _csrf(client.get("/u2/today").text)
    for tid in (PLAIN, "m3-02", "m3-03"):
        _right(client, csrf, tid)
    math = client.get("/u2/p/math").text
    assert math.count(chip % 2) == 1 and math.count(chip % 1) == 6
    assert ('<h2 class="u2-h2">%s <span class="u2-chip">эту тему</span> %s</h2>' % (TABLE, chip % 2)) in math
    assert re.search(r'<summary>[^<]+%s</summary>' % chip % 1, math)
    today = client.get("/u2/today").text
    assert re.search(r'<p class="jr-chosen">Выбрано: %s</p>\s*%s' % (TABLE, line % 2), today)
    assert today.count(line % 1) == 2 and "Уровень темы: 2 из 3" in today
    _as_parent(client, 3)
    card = client.get("/family/child/%d" % sid).text
    assert re.search(r'<p class="jr-chosen">Выбрано: %s</p>\s*%s' % (TABLE, line % 2), card)
    # 4 класс и младший путь: уровней тем и значка нет ни на одной странице
    fourth = _student(client, "g4level", grade=4)
    for page in ("/u2/today", "/u2/p/math", "/u2/p/russian", "/u2/p/reading", "/u2/progress", "/u2/subjects", "/u2/me"):
        html = client.get(page).text
        assert "Уровень темы" not in html and "jr-level" not in html and LABEL not in html and "jr-star" not in html, page
    _as_parent(client, 4)
    html = client.get("/family/child/%d" % fourth).text
    assert "Уровень темы" not in html and LABEL not in html
    from app.db import connect
    with connect() as conn:
        conn.execute("UPDATE users SET grade = 8, subjects = 'junior' WHERE id = ?", (fourth,))
    _as_child(client, "g4level")
    for page in ("/u2/today", "/u2/p/math", "/u2/progress"):
        html = client.get(page).text
        assert "Уровень темы" not in html and LABEL not in html and "jr-level" not in html, page


def test_answer_screen_shows_level_line_only_when_this_topic_level_changes(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "g3answer", grade=3)
    csrf = _csrf(client.get("/u2/subjects").text)
    assert _level_lines(_right(client, csrf, PLAIN)) == []                 # 1-е верное: серия 1
    assert _level_lines(_right(client, csrf, "m3-02")) == []               # 2-е верное: серия 2
    assert _level_lines(_right(client, csrf, "m3-03")) == UP2              # 3-е верное подряд: уровень 2
    assert _level_lines(_right(client, csrf, "m3-03")) == []               # повторная отправка того же ответа
    assert _level_lines(_right(client, csrf, "m3-05")) == []               # верно, но в другой теме («Деление»)
    client.post("/u2/p/math/m3-04/hint", data={"csrf": csrf})
    assert _level_lines(_right(client, csrf, "m3-04")) == []               # верно с подсказкой: серия сброшена
    first = _wrong(client, csrf, "m3-02")                                  # первая ошибка темы
    assert "Почти!" in first and _level_lines(first) == []
    second = _wrong(client, csrf, "m3-03")                                 # первая ошибка этого задания, вторая в теме
    assert "Почти!" in second and _level_lines(second) == DOWN
    assert re.search(r'<h2>Почти! Попробуй ещё раз</h2><p class="jr-level-note is-down" role="status">', second)
    for i, tid in enumerate((PLAIN, "m3-02", "m3-04")):
        page = _right(client, csrf, tid)
        assert _level_lines(page) == (UP2 if i == 2 else [])                # третье верное подряд — снова уровень 2
    assert re.search(r'<h2>Верно!</h2><p class="jr-level-note is-up" role="status">Уровень темы повышен: 2 из 3</p>\s*'
                     r'<p>', page)
    first = _wrong(client, csrf, PLAIN)
    assert "Почти!" in first and _level_lines(first) == []
    reveal = _wrong(client, csrf, PLAIN)                                   # вторая ошибка задания: «Пока не так»
    assert "Пока не так" in reveal and _level_lines(reveal) == DOWN
    assert re.search(r'</p><p class="jr-level-note is-down" role="status">Уровень темы: 1 из 3, потренируемся ещё</p>',
                     reveal)
    assert _level_lines(_wrong(client, csrf, "m3-03")) == []               # уровень 1 ниже не падает — строки нет
    assert _level_lines(_wrong(client, csrf, "m3-02")) == []
    for i, tid in enumerate(("m3-03", "m3-04", PLAIN, "m3-02", "m3-03", "m3-04", PLAIN, "m3-02", "m3-03")):
        expected = UP2 if i == 2 else UP3 if i == 5 else []
        assert _level_lines(_right(client, csrf, tid)) == expected, (i, tid)
    assert _level_lines(client.get("/u2/p/math/%s" % STAR).text) == []     # GET после ответа строки не показывает
    assert client.get("/u2/p/math").text.count('<span class="u2-chip jr-level-chip">Уровень темы: 3 из 3</span>') == 1


def test_grade4_answers_never_show_level_lines(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    sid = _student(client, "g4answer", grade=4)
    csrf = _csrf(client.get("/u2/today").text)
    tasks = primary.tasks_for(4, "math")[:7]
    assert len(tasks) == 7 and all(t["topic"] == tasks[0]["topic"] for t in tasks[:5])   # 5 подряд одной темы + 2 другой
    for t in tasks:
        page = _right(client, csrf, t["id"])
        assert "Верно!" in page and "Уровень темы" not in page and "jr-level-note" not in page, t["id"]
    for tid in ("m4-01", "m4-02", "m4-03"):
        for _ in range(2):
            assert "Уровень темы" not in _wrong(client, csrf, tid)
    from app.db import connect
    with connect() as conn:
        assert primary.topic_level(conn, sid, 4, "math", "Умножение и деление") is None
        assert primary.level_change(conn, sid, 4, "math", "Умножение и деление", 1) is None


# ------------------------------------------------------------------ стили и вёрстка
def test_badge_and_level_styles_use_theme_tokens_in_both_skins():
    u2 = (ROOT / "static/css/u2.css").read_text(encoding="utf-8")
    auth = (ROOT / "static/css/umedu-auth.css").read_text(encoding="utf-8")
    head = u2.partition("/* ===== 1.6.33:")[0]
    block = head[head.index("/* ===== 1.6.47:"):]
    for rule in (".jr-star {", ".jr-star .ui-ico {", ".jr-star:not(.is-text) {", ".jr-star:not(.is-text) .jr-star-text {",
                 "html.u2.junior .jr-topic-level {", "html.u2 .u2-main :is(.u2-card, .jr-try) p.jr-level-note {",
                 "html.u2 .u2-main :is(.u2-card, .jr-try) p.jr-level-note.is-up {",
                 "html.u2 .u2-main :is(.u2-card, .jr-try) p.jr-level-note.is-down {"):
        assert rule in block, rule
    assert "var(--mid-fg)" in block and "var(--color-warn-bg)" in block and "var(--good-fg)" in block
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", re.sub(r"/\*.*?\*/", "", block, flags=re.S))   # только токены темы
    assert ".jr-retry" not in head                                                   # компактная раскладка 1.6.33 не тронута
    assert "clip-path: inset(50%)" in block and "display: none" not in block         # подпись скрыта визуально
    assert "max-width: 100%" in block
    for rule in ("body.umedu-auth .jr-star {", "body.umedu-auth .jr-star:not(.is-text) {",
                 "body.umedu-auth .jr-star:not(.is-text) .jr-star-text {", "body.umedu-auth .jr-topic-level {"):
        assert rule in auth, rule
    assert "var(--wait-fg)" in auth
    # сырой символ не печатает ни один шаблон: только значок-макрос
    for path in (ROOT / "templates").rglob("*.html"):
        if "guides" in path.parts or "chem" in path.parts:
            continue
        assert RAW_STAR not in path.read_text(encoding="utf-8"), path


def test_star_badge_layout_in_browser(client, monkeypatch):  # noqa: F811
    """В браузере 375×812 и 1280: значок «Задание со звёздочкой» — SVG с видимой подписью в начале условия,
    горизонтальной прокрутки нет; после первой ошибки с двумя подсказками «Подсказка 2» по-прежнему целиком
    выше прилипшей строки ответа (1.6.33). Нужны playwright и Chrome; без них тест пропускается."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright не установлен")
    import socket
    import threading
    import time
    _umedu(monkeypatch)
    _student(client, "g3starlayout", grade=3)
    import uvicorn
    from app.main import app
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.time() + 8
        while not server.started:
            if time.time() > deadline:
                pytest.skip("локальный сервер не поднялся")
            time.sleep(0.05)
        base = "http://127.0.0.1:%d" % port
        token = client.cookies.get("cq_session")
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(channel="chrome", headless=True)
            except Exception as exc:                                        # нет Chrome — не валит прогон вслепую
                pytest.skip("Chrome недоступен: %s" % exc)
            context = browser.new_context(viewport={"width": 375, "height": 812})
            context.add_cookies([{"name": "cq_session", "value": token, "url": base}])
            page = context.new_page()
            page.goto(base + "/u2/p/math/%s" % STAR)
            page.evaluate("document.fonts.ready")
            measure = """() => { const r = (el) => el.getBoundingClientRect();
              const badge = document.querySelector('h1 .jr-star'), h1 = document.querySelector('h1.jr-prompt');
              const svg = badge.querySelector('svg'), text = badge.querySelector('.jr-star-text');
              const cs = getComputedStyle(text);
              return { scrollWidth: document.documentElement.scrollWidth, innerWidth,
                       badgeLeft: r(badge).left, badgeRight: r(badge).right, badgeHeight: r(badge).height,
                       h1Left: r(h1).left, h1Right: r(h1).right, lineHeight: parseFloat(getComputedStyle(h1).lineHeight),
                       label: text.textContent, labelSize: parseFloat(cs.fontSize), labelClip: cs.clipPath,
                       labelWidth: r(text).width, svgHidden: svg.getAttribute('aria-hidden'), svgBox: r(svg).width,
                       raw: document.body.innerText.includes('\\u2605'), title: badge.getAttribute('title'),
                       role: badge.getAttribute('role'), heading: h1.textContent.trim() }; }"""
            phone = page.evaluate(measure)
            assert (phone["scrollWidth"], phone["innerWidth"]) == (375, 375)
            assert (phone["label"], phone["title"], phone["raw"], phone["role"]) == (LABEL, LABEL, False, None)
            assert phone["h1Left"] <= phone["badgeLeft"] and phone["badgeRight"] <= phone["innerWidth"]
            assert phone["badgeHeight"] <= phone["lineHeight"] + 1 and phone["svgHidden"] == "true"
            assert phone["svgBox"] >= 14 and phone["labelSize"] >= 13 and phone["labelWidth"] > 100   # подпись видна
            assert phone["labelClip"] == "none" and phone["heading"] == "%s %s" % (LABEL, primary.BY_ID[STAR]["prompt"][2:])
            page.set_viewport_size({"width": 1280, "height": 800})
            page.evaluate("document.fonts.ready")
            desk = page.evaluate(measure)
            assert (desk["scrollWidth"], desk["innerWidth"]) == (1280, 1280) and desk["badgeRight"] <= desk["h1Right"]
            page.set_viewport_size({"width": 375, "height": 812})
            from test_grade3_theory import _phone_after_first_error
            m = _phone_after_first_error(page, base, "math", STAR)
            assert m["retry"] and m["hints"] == 2 and m["scrollY"] == 0, m
            assert m["hintBottom"] <= m["answerTop"] - m["grad"], m                  # подсказка 2 целиком над строкой
            assert m["answerBottom"] <= m["tabsTop"] and m["inputHit"] and m["buttonHit"], m
            assert m["scrollWidth"] == m["innerWidth"] == 375, m
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
