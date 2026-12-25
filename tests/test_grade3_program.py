"""3 класс по программе «Школа России»: темы одним списком без четвертей, выбор темы учеником и родителем,
план дня, «Ещё», «Тренировать эту тему» и «Дальше» у темы только из статики. 4 класс при этом не изменился."""
import re
from datetime import date

from test_app import _fam_csrf, client  # noqa: F401
from test_grade4 import _csrf, _kind, _student, _umedu
from test_primary import _child

from app.content import curriculum

# id тем 3 класса по предметам — в порядке реестра; литературного чтения в 3 классе нет
_GRADE3 = {
    "math": ["m3table", "m3div", "m3order", "m3numbers", "m3tasks", "m3units", "m3measure"],
    "russian": ["r3dict", "r3parts", "r3speech", "r3vowel", "r3pair", "r3zhishi", "r3sep"],
    "world": ["w3earth", "w3living", "w3animals", "w3water", "w3human", "w3safety"],
}
_GRADE3_IDS = [tid for ids in _GRADE3.values() for tid in ids]
# темы только из статики (без генератора): (предмет, id темы, название)
_STATIC_ONLY = (("math", "m3units", "Единицы измерения"), ("russian", "r3vowel", "Безударные гласные"),
                ("world", "w3water", "Вода и воздух"))


def _text(html):
    return re.sub(r"<[^>]+>", "", html)


def _school_block(html):
    """Блок «Что сейчас проходим в школе?» — от заголовка до конца секции."""
    start = html.index("Что сейчас проходим в школе?")
    return html[start:html.index("</section>", start)]


def _subjects_of(block):
    return [s for s in ("math", "russian", "reading", "world") if 'name="subject" value="%s"' % s in block]


_CHIP = re.compile(r'<button class="jr-chip(?: on)?" name="topic" value="([^"]+)"\s+aria-pressed="(true|false)">'
                   r'([^<]+)</button>')


def _chips(html):
    """Темы-чипы в порядке страницы: (id темы, выбрана ли, подпись)."""
    return [(tid, pressed == "true", title) for tid, pressed, title in _CHIP.findall(html)]


def _view_chips(entry):
    """Те же тройки по данным school_view: открытая четверть, затем свёрнутые."""
    later = [t for q in entry["later"] for t in q["topics"]]
    return [(t["id"], t["focus"], t["title"]) for t in list(entry["now"]) + later]


def _chip_ids(html):
    return [tid for tid, _pressed, _title in _chips(html)]


def _grade3_chips(subject=None, focus=None):
    """Как выглядят чипы 3 класса на странице: темы предмета (или всех трёх по порядку); выбрана тема
    focus[предмет], без выбора — первая в списке."""
    out = []
    for subj, ids in _GRADE3.items():
        if subject in (None, subj):
            chosen = (focus or {}).get(subj, ids[0])
            out += [(tid, tid == chosen, curriculum.topic_by_id(tid)["title"]) for tid in ids]
    return out


def _sid_of(login_name):
    from app.db import connect
    return connect().execute("SELECT id FROM users WHERE username = ?", (login_name,)).fetchone()[0]


def test_grade3_topics_by_subject_in_order_without_quarters():
    third = curriculum.topics_for("school_russia", 3)
    assert [t["id"] for t in third] == _GRADE3_IDS
    for subject, ids in _GRADE3.items():
        topics = curriculum.topics_for("school_russia", 3, subject)
        assert [t["id"] for t in topics] == ids, subject
        assert {t["subject"] for t in topics} == {subject} and {t["grade"] for t in topics} == {3}
        assert all(t["program"] == "school_russia" for t in topics)
    assert all(t["quarter"] is None for t in third)
    assert all(t["quarter"] in (1, 2, 3, 4) for t in curriculum.topics_for("school_russia", 4))
    assert curriculum.topics_for("school_russia", 3, "reading") == []
    assert "reading" not in {t["subject"] for t in third}
    fourth = {t["id"] for t in curriculum.topics_for("school_russia", 4)}
    assert not fourth & set(_GRADE3_IDS) and len(set(_GRADE3_IDS)) == len(_GRADE3_IDS)
    # тема по умолчанию — первая в списке в любой день: четвертей, а с ними и «текущей» темы нет
    for subject, ids in _GRADE3.items():
        for day in (date(2026, 9, 1), date(2026, 11, 30), date(2027, 2, 10), date(2027, 5, 15), date(2027, 7, 20)):
            assert curriculum.default_topic("school_russia", 3, subject, day)["id"] == ids[0], (subject, day)


def test_every_grade3_topic_has_tasks():
    from app import primary
    from app.content import primary_gen
    for subject in _GRADE3:
        static = primary.tasks_for(3, subject)
        gen_kinds = set(primary_gen.KINDS_BY_SUBJECT.get((3, subject), ()))
        for topic in curriculum.topics_for("school_russia", 3, subject):
            if topic["kinds"]:
                assert set(topic["kinds"]) <= gen_kinds, topic["id"]          # виды — генераторы 3 класса предмета
                for kind in topic["kinds"]:
                    task = primary_gen.make_random(3, subject, kinds=kind)
                    assert task and (task["grade"], task["subject"], task["topic"]) == (3, subject, topic["title"])
                    assert task["id"].startswith("gen-%s-" % kind) and primary.check(task, task["accept"][0])
            else:                                                               # тема только из статики
                assert len([t for t in static if t["topic"] == topic["title"]]) >= 2, topic["id"]
    assert all(not curriculum.topic_by_id(tid)["kinds"] for _s, tid, _title in _STATIC_ONLY)


def test_grade3_today_shows_program_without_quarters(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir3", grade=3)
    page = client.get("/u2/today")
    assert page.status_code == 200
    today = page.text
    assert "Сегодня, 3 класс" in today and "Цель дня: 0 из 3" in _text(today)
    assert "Три задания на сегодня" in today
    assert "Что сейчас проходим в школе?" in today
    block = _school_block(today)
    assert "Школа России</p>" in block                                  # после программы четверти нет
    assert "четверть" not in today and "Другие четверти" not in today
    assert "Литературное чтение" not in today
    assert _subjects_of(block) == ["math", "russian", "world"]
    assert _chips(block) == _grade3_chips()                             # все темы трёх предметов, подписи и выбор
    assert "Земля и страна" in block and "Выбрано: Земля и страна" in block
    assert "Выбрано: Таблица умножения" in block and "Выбрано: Словарные слова" in block
    with connect() as conn:
        school = primary.school_view(conn, sid, 3)
        plan = primary.today_plan(conn, sid, 3)
    assert school["quarter"] is None and school["quarter_title"] == ""
    assert [s["id"] for s in school["subjects"]] == ["math", "russian", "world"]
    for s in school["subjects"]:
        assert [t["id"] for t in s["now"]] == _GRADE3[s["id"]] and s["later"] == []
        assert s["focus"]["id"] == _GRADE3[s["id"]][0]                  # пока не выбрали — первая в списке
        assert len(s["quarters"]) == 1 and s["quarters"][0]["title"] == "" and not s["quarters"][0]["current"]
    assert [(it["subject"], it["extra"]) for it in plan["items"]] == [("math", False), ("russian", False), ("world", False)]
    assert plan["goal"] == 3


def test_grade3_parent_cabinet_has_the_same_block(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 3, "yaromir3p", "Яромир")
    sid = _sid_of("yaromir3p")
    page = client.get("/family/child/%d" % sid)
    assert page.status_code == 200
    card = page.text
    assert "Что сейчас проходим в школе?" in card
    block = _school_block(card)
    assert "Школа России" in block and "четверть" not in block and "Другие четверти" not in block
    assert _subjects_of(block) == ["math", "russian", "world"]
    assert _chips(block) == _grade3_chips() and "Выбрано: Земля и страна" in block
    assert "Литературное чтение" not in card
    assert block.count('action="/family/child/%d/topic"' % sid) == 3


def test_grade3_world_page_opens_and_reading_is_404(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "yaromir3world", grade=3)
    page = client.get("/u2/p/world")
    assert page.status_code == 200
    html = page.text
    assert "Окружающий мир" in html and "Школа России" in html
    assert "Тренировать эту тему" in html and "Выбрано: Земля и страна" in html
    assert 'action="/u2/today/focus"' in html and 'name="practice" value="1"' in html
    assert _chips(html) == _grade3_chips("world")
    assert "четверть" not in html and "Другие четверти" not in html and "сейчас проходим" not in html
    assert 'aria-label="Темы предмета"' in html
    assert "Литературное чтение" not in html
    assert client.get("/u2/p/reading").status_code == 404
    assert client.get("/u2/p/reading/practice").status_code == 404
    for subject in ("math", "russian"):
        other = client.get("/u2/p/%s" % subject)
        assert other.status_code == 200 and "Тренировать эту тему" in other.text and "четверть" not in other.text


def test_grade3_student_selects_topics_and_plan_follows(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir3topic", grade=3)
    csrf = _csrf(client.get("/u2/today").text)

    def plan_and_practice(subject):
        with connect() as conn:
            return primary.today_plan(conn, sid, 3), primary.practice_task(conn, sid, 3, subject)

    plan, _ = plan_and_practice("math")
    assert [(it["subject"], it["extra"]) for it in plan["items"]] == [("math", False), ("russian", False), ("world", False)]
    before = {it["subject"]: it["id"] for it in plan["items"]}
    assert before["math"] == "m3-01" and not any(i.startswith("gen-") for i in before.values())   # без выбора — как раньше

    # тема с генератором: «Деление»
    r = client.post("/u2/today/focus", data={"csrf": csrf, "subject": "math", "topic": "m3div"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/u2/today"
    assert primary.get_pref(connect(), sid, "topic_math") == "m3div"
    plan, task = plan_and_practice("math")
    math = next(it for it in plan["items"] if it["subject"] == "math")
    assert _kind(math["id"]) == "div" and math["id"] != before["math"]        # нерешённое задание заменено
    assert _kind(task["id"]) == "div" and (task["grade"], task["subject"]) == (3, "math")
    assert primary.check(task, task["accept"][0])
    assert {it["subject"]: it["id"] for it in plan["items"] if it["subject"] != "math"} == {
        "russian": before["russian"], "world": before["world"]}             # остальные предметы на месте
    redirect = client.get("/u2/p/math/practice", follow_redirects=False)
    assert redirect.status_code == 303
    assert re.fullmatch(r"/u2/p/math/gen-div-.+", redirect.headers["location"])
    assert client.get(redirect.headers["location"]).status_code == 200
    subject = client.get("/u2/p/math").text
    assert "Тренировать эту тему" in subject and "Выбрано: Деление" in subject and "четверть" not in subject
    r = client.post("/u2/today/focus", data={"csrf": csrf, "subject": "math", "topic": "m3div", "practice": "1"},
                    follow_redirects=False)                                 # кнопка на странице предмета
    assert r.status_code == 303 and r.headers["location"] == "/u2/p/math/practice"

    # темы только из статики
    for subject, tid, title in _STATIC_ONLY:
        r = client.post("/u2/today/focus", data={"csrf": csrf, "subject": subject, "topic": tid},
                        follow_redirects=False)
        assert r.status_code == 303, (subject, tid)
        assert primary.get_pref(connect(), sid, "topic_" + subject) == tid
        plan, task = plan_and_practice(subject)
        slot = next(it for it in plan["items"] if it["subject"] == subject)
        assert slot["id"] != before[subject] and slot["topic"] == title, subject   # задание плана заменено
        assert not slot["id"].startswith("gen-")
        assert task["id"] in primary.BY_ID and (task["topic"], task["grade"], task["subject"]) == (title, 3, subject)
        assert primary.check(task, task["accept"][0])
        redirect = client.get("/u2/p/%s/practice" % subject, follow_redirects=False)
        assert redirect.status_code == 303 and redirect.headers["location"].startswith("/u2/p/%s/" % subject)
        given = primary.get_task(redirect.headers["location"].rsplit("/", 1)[-1])
        assert given["id"] in primary.BY_ID and given["topic"] == title and given["grade"] == 3

    # «Ещё» — математика и русский, оба из выбранных тем
    for _ in range(2):
        assert client.post("/u2/today/more", data={"csrf": csrf}, follow_redirects=False).status_code == 303
    with connect() as conn:
        assert primary.day_extra(conn, sid, grade=3) == 2
        plan = primary.today_plan(conn, sid, 3, extra=2)
    assert [(it["subject"], it["extra"]) for it in plan["items"]] == [
        ("math", False), ("russian", False), ("world", False), ("math", True), ("russian", True)]
    assert plan["items"][3]["topic"] == "Единицы измерения" and plan["items"][3]["id"] != plan["items"][0]["id"]
    assert plan["items"][4]["topic"] == "Безударные гласные" and plan["items"][4]["id"] != plan["items"][1]["id"]
    page = client.get("/u2/today").text
    chosen = {"math": "m3units", "russian": "r3vowel", "world": "w3water"}
    assert _chips(_school_block(page)) == _grade3_chips(focus=chosen)   # выбор виден и нажат на чипах
    assert "Цель дня: 0 из 3" in _text(page) and "четверть" not in page


def test_grade3_next_after_answer_stays_in_static_topic(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir3next", grade=3)
    csrf = _csrf(client.get("/u2/today").text)
    r = client.post("/u2/today/focus", data={"csrf": csrf, "subject": "world", "topic": "w3water"},
                    follow_redirects=False)
    assert r.status_code == 303
    pool = [t for t in primary.tasks_for(3, "world") if t["topic"] == "Вода и воздух"]
    assert len(pool) >= 3
    # через primary.answer: после каждого верного ответа «Дальше» — следующее задание той же темы
    with connect() as conn:
        task = primary.practice_task(conn, sid, 3, "world")
        assert task["id"] == pool[0]["id"]
        for expected in pool[1:]:
            ok, nxt, _note = primary.answer(conn, sid, task, task["accept"][0])
            assert ok and nxt["id"] == expected["id"] and nxt["topic"] == "Вода и воздух"
            task = nxt
        ok, nxt, _note = primary.answer(conn, sid, task, task["accept"][0])   # всё решено — повтор внутри темы
        assert ok and nxt["topic"] == "Вода и воздух" and nxt["id"] in {t["id"] for t in pool}
        assert conn.execute("SELECT COUNT(*) FROM primary_attempt WHERE student_id = ? AND ok = 1",
                            (sid,)).fetchone()[0] == len(pool)
    # через маршрут ответа: ссылка «Дальше» ведёт на задание той же темы
    r = client.post("/u2/p/world/%s" % pool[0]["id"], data={"csrf": csrf, "answer": pool[0]["accept"][0]})
    assert r.status_code == 200 and "Верно" in r.text
    href = re.search(r'<a class="u2-btn" href="(/u2/p/world/[^"]+)">Дальше</a>', r.text)
    assert href and primary.get_task(href.group(1).rsplit("/", 1)[-1])["topic"] == "Вода и воздух"
    # всё решено — «Тренировать эту тему» остаётся в теме (повтор), а не уходит в соседние
    for _ in range(3):
        redirect = client.get("/u2/p/world/practice", follow_redirects=False)
        assert redirect.status_code == 303
        assert primary.get_task(redirect.headers["location"].rsplit("/", 1)[-1])["topic"] == "Вода и воздух"
    # «Дальше» напрямую: после последнего задания темы — не соседняя тема, у темы с генератором — её генератор
    solved = {t["id"] for t in pool}
    nxt = primary.next_open(3, "world", pool[-1]["id"], solved, focus=curriculum.topic_by_id("w3water"))
    assert nxt["topic"] == "Вода и воздух"
    nxt = primary.next_open(3, "math", "m3-01", set(), focus=curriculum.topic_by_id("m3div"))
    assert _kind(nxt["id"]) == "div" and nxt["topic"] == "Деление"
    plain = primary.tasks_for(3, "world")                                # без выбранной темы — как раньше
    assert primary.next_open(3, "world", plain[0]["id"], set())["id"] == plain[1]["id"]


def test_grade3_parent_chooses_topic_and_student_sees_it(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    _child(client, 3, "yaromir3ptopic", "Яромир")
    sid = _sid_of("yaromir3ptopic")
    card = client.get("/family/child/%d" % sid).text
    assert "Выбрано: Земля и страна" in card and "Выбрано: Вода и воздух" not in card
    r = client.post("/family/child/%d/topic" % sid,
                    data={"csrf": _fam_csrf(card), "subject": "world", "topic": "w3water"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/family/child/%d" % sid
    assert primary.get_pref(connect(), sid, "topic_world") == "w3water"
    card = client.get("/family/child/%d" % sid).text
    assert "Выбрано: Вода и воздух" in card and "Выбрано: Земля и страна" not in card
    r = client.post("/family/child/%d/topic" % sid,
                    data={"csrf": _fam_csrf(card), "subject": "math", "topic": "m3div"}, follow_redirects=False)
    assert r.status_code == 303 and primary.get_pref(connect(), sid, "topic_math") == "m3div"
    chosen = {"math": "m3div", "world": "w3water"}
    card = client.get("/family/child/%d" % sid).text
    assert _chips(_school_block(card)) == _grade3_chips(focus=chosen)   # на чипах родителя выбор нажат
    # тема 4 класса и тема другого предмета ребёнку 3 класса не записываются; без CSRF — 403
    for subject, topic in (("math", "m4muldiv"), ("russian", "m3div"), ("reading", "r4chron")):
        r = client.post("/family/child/%d/topic" % sid, data={"csrf": _fam_csrf(card), "subject": subject, "topic": topic},
                        follow_redirects=False)
        assert r.status_code == 400, (subject, topic)
    assert client.post("/family/child/%d/topic" % sid, data={"subject": "math", "topic": "m3units"},
                       follow_redirects=False).status_code == 403
    with connect() as conn:
        assert [r[0] for r in conn.execute("SELECT key FROM primary_pref WHERE student_id = ? ORDER BY key",
                                           (sid,))] == ["topic_math", "topic_world"]

    # выбор родителя виден ученику
    client.cookies.clear()
    assert client.post("/login", data={"username": "yaromir3ptopic", "password": "kot-luna-27"},
                       follow_redirects=False).status_code == 303
    today = client.get("/u2/today").text
    assert _chips(_school_block(today)) == _grade3_chips(focus=chosen)
    assert "Выбрано: Вода и воздух" in today and "Выбрано: Земля и страна" not in today
    assert "Выбрано: Деление" in today and "Выбрано: Таблица умножения" not in today
    assert "Выбрано: Словарные слова" in today                            # русский родитель не трогал
    assert "четверть" not in today
    for subject, expected in (("world", "Вода и воздух"), ("math", "Деление")):
        redirect = client.get("/u2/p/%s/practice" % subject, follow_redirects=False)
        assert redirect.status_code == 303
        task = primary.get_task(redirect.headers["location"].rsplit("/", 1)[-1])
        assert task["topic"] == expected and task["grade"] == 3
    with connect() as conn:
        plan = primary.today_plan(conn, sid, 3)
    assert [(it["subject"], it["topic"]) for it in plan["items"]] == [
        ("math", "Деление"), ("russian", "Состав слова"), ("world", "Вода и воздух")]


def test_grade3_rejects_foreign_topics_and_keeps_csrf(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir3x", grade=3)
    csrf = _csrf(client.get("/u2/today").text)
    for subject, topic in (("math", "m4muldiv"),          # тема 4 класса
                           ("math", "m4frac"),
                           ("russian", "m3div"),           # тема другого предмета
                           ("world", "m3units"),
                           ("math", "w3earth"),
                           ("reading", "r4chron"),        # литературного чтения в 3 классе нет
                           ("reading", "m3div"),
                           ("math", "m3div-1"), ("math", "nope"), ("math", "")):
        r = client.post("/u2/today/focus", data={"csrf": csrf, "subject": subject, "topic": topic},
                        follow_redirects=False)
        assert r.status_code == 400, (subject, topic, r.status_code)
    assert client.post("/u2/today/focus", data={"subject": "math", "topic": "m3div"},
                       follow_redirects=False).status_code == 403
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM primary_pref WHERE student_id = ?", (sid,)).fetchone()[0] == 0
        assert primary.get_focus_topic(conn, sid, 3, "math")["id"] == "m3table"
        assert primary.set_focus(conn, sid, 3, "math", "m4muldiv") is False   # напрямую — те же правила
        assert primary.set_focus(conn, sid, 3, "russian", "m3div") is False
        assert primary.set_pref(conn, sid, "topic_math", "m4muldiv", grade=3) is False
        assert primary.get_pref(conn, sid, "topic_math") is None


def test_grade4_rejects_grade3_topics(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir4x3")
    csrf = _csrf(client.get("/u2/today").text)
    for subject, topic in (("math", "m3div"),                      # тема 3 класса
                           ("russian", "m3div"),                   # тема другого предмета
                           ("world", "w3water"),                   # у окружающего мира 4 класса тем нет
                           ("reading", "r3dict"),
                           ("math", "m3table")):
        r = client.post("/u2/today/focus", data={"csrf": csrf, "subject": subject, "topic": topic},
                        follow_redirects=False)
        assert r.status_code == 400, (subject, topic, r.status_code)
    assert connect().execute("SELECT COUNT(*) FROM primary_pref WHERE student_id = ?", (sid,)).fetchone()[0] == 0
    with connect() as conn:
        assert primary.get_focus_topic(conn, sid, 4, "math")["id"] == "m4muldiv"
        assert primary.set_focus(conn, sid, 4, "math", "m3div") is False
        assert primary.set_pref(conn, sid, "topic_math", "m3div", grade=4) is False
    assert client.get("/u2/p/world/practice", follow_redirects=False).status_code == 303   # предмет 4 класса на месте


def test_grade4_program_block_and_four_slots_are_unchanged(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir4same")
    page = client.get("/u2/today")
    assert page.status_code == 200
    html = page.text
    assert "Что сейчас проходим в школе?" in html and "Цель дня: 0 из 4" in _text(html)
    block = _school_block(html)
    assert "Школа России · 2-я четверть" in block and "Другие четверти" in block
    assert _subjects_of(block) == ["math", "russian", "reading"]
    assert not set(_chip_ids(block)) & set(_GRADE3_IDS)                  # тем 3 класса в блоке нет
    with connect() as conn:
        school = primary.school_view(conn, sid, 4)
        plan = primary.today_plan(conn, sid, 4)
    assert school["quarter"] == 2 and school["quarter_title"] == "2-я четверть"
    assert [s["id"] for s in school["subjects"]] == ["math", "russian", "reading"]   # окружающего мира в блоке нет
    assert _chips(block) == [c for s in school["subjects"] for c in _view_chips(s)]
    assert [(it["subject"], it["extra"]) for it in plan["items"]] == [
        ("math", False), ("russian", False), ("reading", False), ("world", False)]
    assert plan["goal"] == 4
    assert all(t["quarter"] in (1, 2, 3, 4) for t in curriculum.topics_for("school_russia", 4))
