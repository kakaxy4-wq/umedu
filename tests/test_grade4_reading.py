"""Литературное чтение 4 класса: темы программы, выбор темы, план дня с четвёртым слотом, «Ещё» доходит
до чтения, пустой статический пул не мешает (задания даёт генератор, повтор — не подряд одно и то же),
строки стихов в условии — отдельным блоком-цитатой, в ленте родителя условие короткое."""
import random
import re
from datetime import date

from test_app import client, login  # noqa: F401
from test_grade4 import _csrf, _kind, _student, _umedu

from app.content import curriculum
from app.content.primary_lit_banks import BANKS, SECTION_TITLES


def _text(html):
    """Видимый текст страницы без тегов: с 1.6.9 «Цель дня: 0 из 4.» разбито на span (крупное число в панели десктопа)."""
    return re.sub(r"<[^>]+>", "", html)


TODAY = date(2026, 11, 30)                 # конец 2-й четверти, как в test_grade4
CARDS = sum(len(bank) for bank in BANKS.values())
# разделы учебника в его порядке: (id темы, четверть, вид генератора) — из спецификации предмета
TEXTBOOK = (
    ("r4chron", 1, "lchron"), ("r4clas", 1, "lclas"),
    ("r4poet1", 2, "lpoet1"), ("r4tales", 2, "ltales"),
    ("r4time", 3, "ltime"), ("r4child", 3, "lchild"), ("r4poet2", 3, "lpoet2"), ("r4nature", 3, "lnature"),
    ("r4poet3", 4, "lpoet3"), ("r4home", 4, "lhome"), ("r4fant", 4, "lfant"), ("r4world", 4, "lworld"),
    ("r4fable", 4, "lfable"),
)


def _all_ids():
    return ["gen-%s-%d" % (kind, i) for kind in BANKS for i in range(len(BANKS[kind]))]


def _reading(conn, sid):
    from app import primary
    return next(s for s in primary.summary(conn, sid, 4)["subjects"] if s["id"] == "reading")


def test_reading_topics_are_in_curriculum_by_quarters():
    assert "reading" in curriculum.SUBJECTS
    assert curriculum.PROGRAMS["school_russia"]["authors"]["reading"] == "Л. Ф. Климанова, В. Г. Горецкий"
    # темы — разделы учебника в его порядке; все 13 разделов уже с банками
    assert curriculum.READING_SECTIONS == TEXTBOOK
    assert set(BANKS) == {kind for _tid, _q, kind in TEXTBOOK}
    topics = curriculum.topics_for("school_russia", 4, "reading")
    assert [(t["id"], t["quarter"], t["kinds"]) for t in topics] == [
        (tid, quarter, (kind,)) for tid, quarter, kind in TEXTBOOK]
    for t in topics:
        assert (t["subject"], t["grade"], t["program"]) == ("reading", 4, "school_russia")
        assert t["title"] == SECTION_TITLES[t["kinds"][0]] and t["id"].isascii() and t["id"].isalnum()
    quarters = [t["quarter"] for t in topics]
    assert len(topics) == 13
    assert quarters.count(1) == 2 and quarters.count(2) == 2 and quarters.count(3) == 4 and quarters.count(4) == 5
    assert curriculum.topics_for("school_russia", 3, "reading") == []
    # каждый вид темы собирается генератором — с названием раздела
    from app import primary
    for t in topics:
        assert primary.get_task("gen-%s-0" % t["kinds"][0])["topic"] == t["title"]


def test_reading_default_topic_is_current_quarter_or_first_available():
    topics = curriculum.topics_for("school_russia", 4, "reading")
    assert curriculum.default_topic("school_russia", 4, "reading", TODAY)["id"] == "r4poet1"
    assert curriculum.default_topic("school_russia", 4, "reading", date(2026, 9, 1))["id"] == "r4chron"
    assert curriculum.default_topic("school_russia", 4, "reading", date(2027, 2, 10))["id"] == "r4time"
    assert curriculum.default_topic("school_russia", 4, "reading", date(2027, 5, 15))["id"] == "r4poet3"
    assert curriculum.default_topic("school_russia", 3, "reading", TODAY) is None
    assert curriculum.default_topic("school_russia", 4, "world", TODAY) is None
    assert curriculum.default_topic("school_russia", 4, "reading", TODAY) == topics[2]


def test_reading_focus_rejects_foreign_topics(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir4r")
    own = curriculum.topics_for("school_russia", 4, "reading")[0]["id"]
    with connect() as conn:
        for key, foreign in (("topic_reading", "m4muldiv"), ("topic_reading", "m4ncase"),     # темы математики и русского
                             ("topic_reading", "no-such"), ("topic_reading", ""),              # не из реестра
                             ("topic_math", own), ("topic_russian", own)):                    # тема чтения — не им
            assert primary.set_pref(conn, sid, key, foreign, grade=4, program="school_russia") is False, (key, foreign)
        assert primary.set_focus(conn, sid, 4, "reading", "m4muldiv") is False
        assert primary.set_focus(conn, sid, 4, "reading", "m4ncase") is False
        assert primary.set_focus(conn, sid, 4, "math", own) is False
        assert primary.set_focus(conn, sid, 3, "reading", own) is False                       # чтения в 3 классе нет
        assert primary.get_pref(conn, sid, "topic_reading") is None
        assert primary.get_focus_topic(conn, sid, 3, "reading", TODAY) is None
        assert [s["id"] for s in primary.school_view(conn, sid, 3)["subjects"]] == ["math", "russian", "world"]
        # своя тема выбирается, чужому классу не записывается
        assert primary.set_focus(conn, sid, 4, "reading", own) is True
        assert primary.get_focus_topic(conn, sid, 4, "reading", TODAY)["id"] == own
        assert primary.set_pref(conn, sid, "topic_reading", own, grade=3) is False
        assert primary.get_pref(conn, sid, "topic_reading") == own
        # смена программы сбрасывает и тему чтения
        assert primary.switch_program(conn, sid, 4, "school_russia") is True
        assert primary.get_pref(conn, sid, "topic_reading") is None
        assert primary.get_focus_topic(conn, sid, 4, "reading", TODAY)["id"] == curriculum.default_topic(
            "school_russia", 4, "reading", TODAY)["id"]
    # те же правила через маршрут ученика: чужая тема — 400 и в базе пусто, своя — записывается
    page = client.get("/u2/today").text
    assert "Литературное чтение" in page
    csrf = _csrf(page)
    bad = client.post("/u2/today/focus", data={"csrf": csrf, "subject": "reading", "topic": "m4muldiv"},
                      follow_redirects=False)
    assert bad.status_code == 400 and primary.get_pref(connect(), sid, "topic_reading") is None
    good = client.post("/u2/today/focus", data={"csrf": csrf, "subject": "reading", "topic": own},
                       follow_redirects=False)
    assert good.status_code == 303 and primary.get_pref(connect(), sid, "topic_reading") == own
    practice = client.get("/u2/p/reading/practice", follow_redirects=False)
    assert practice.status_code == 303 and "/u2/p/reading/gen-" in practice.headers["location"]


def test_grade4_day_plan_has_four_slots_with_reading_and_grade3_three(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    assert primary.day_goal(3) == 3 and primary.day_goal(4) == 4 == len(primary.subjects_for(4))
    assert [s["id"] for s in primary.subjects_for(3)] == ["math", "russian", "world"]
    assert [s["id"] for s in primary.subjects_for(4)] == ["math", "russian", "reading", "world"]
    sid4 = _student(client, "yaromir4plan")
    with connect() as conn:
        plan = primary.today_plan(conn, sid4, 4)
        focus = primary.get_focus_topic(conn, sid4, 4, "reading", TODAY)
    assert plan["goal"] == 4 and plan["done"] == 0 and plan["extra"] == 0 and not plan["finished"]
    assert [it["subject"] for it in plan["items"]] == ["math", "russian", "reading", "world"]
    assert [it["extra"] for it in plan["items"]] == [False] * 4
    reading = plan["items"][2]
    assert reading["subject_title"] == "Литературное чтение" and reading["emoji"] == "📚"
    assert _kind(reading["id"]) in BANKS and len(reading["choices"]) == 3 and not reading["numeric"]
    assert _kind(reading["id"]) in curriculum.kinds_for(focus)       # базовый слот — по теме, которую сейчас проходим
    page = client.get("/u2/today").text
    assert "Цель дня: 0 из 4" in _text(page) and 'class="u2-sub-ico reading"' in page and "Литературное чтение" in page
    # 3 класс: три слота, без литературного чтения — и в плане, и в блоке программы
    sid3 = _student(client, "yaromir3plan", grade=3)
    with connect() as conn:
        plan3 = primary.today_plan(conn, sid3, 3)
        subjects = [s["id"] for s in primary.summary(conn, sid3, 3)["subjects"]]
        school = primary.school_view(conn, sid3, 3)
    assert plan3["goal"] == 3 and len(plan3["items"]) == 3
    assert [it["subject"] for it in plan3["items"]] == ["math", "russian", "world"]
    assert subjects == ["math", "russian", "world"]
    assert [s["id"] for s in school["subjects"]] == ["math", "russian", "world"] and school["quarter_title"] == ""
    page3 = client.get("/u2/today").text
    assert "Цель дня: 0 из 3" in _text(page3) and "Литературное чтение" not in page3


def test_grade4_more_reaches_reading_on_third_extra_slot(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    assert [primary._slot_subject(s, 4) for s in range(10)] == [
        "math", "russian", "reading", "world", "math", "russian", "reading", "math", "russian", "reading"]
    # В «Ещё» 3 класса теперь участвуют все три предмета: математика → русский → окружающий мир
    assert [primary._slot_subject(s, 3) for s in range(7)] == [
        "math", "russian", "world", "math", "russian", "world", "math"]
    sid = _student(client, "yaromir4more")
    # кнопка «Ещё» трижды: счётчик дополнительных слотов знает про четвёртый базовый слот 4 класса
    csrf = _csrf(client.get("/u2/today").text)
    for n in (1, 2, 3):
        assert client.post("/u2/today/more", data={"csrf": csrf}, follow_redirects=False).status_code == 303
        with connect() as conn:
            assert primary.day_extra(conn, sid, grade=4) == n
            assert len(primary.today_plan(conn, sid, 4, extra=n)["items"]) == 4 + n
    with connect() as conn:
        plan = primary.today_plan(conn, sid, 4, extra=3)
    assert plan["goal"] == 4 and plan["extra"] == 3 and len(plan["items"]) == 7
    assert [it["subject"] for it in plan["items"]] == ["math", "russian", "reading", "world", "math", "russian", "reading"]
    assert [it["extra"] for it in plan["items"]] == [False] * 4 + [True] * 3
    assert _kind(plan["items"][6]["id"]) in BANKS


def test_reading_more_and_practice_never_repeat_same_card_in_a_row(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir4gen")
    random.seed(20261130)
    # 20 «Ещё» подряд: слоты чтения — 2-й базовый и каждый третий дополнительный, все с разными карточками
    with connect() as conn:
        plan = primary.today_plan(conn, sid, 4, extra=20)
    reading = [it["id"] for it in plan["items"] if it["subject"] == "reading"]
    assert len(reading) == 7 and len(set(reading)) == 7            # слоты 2, 6, 9, 12, 15, 18, 21
    assert all(_kind(i) in BANKS for i in reading)
    # 20 подряд «Тренировать эту тему» с верным ответом после каждого: пока есть нерешённые — без повторов,
    # «Дальше» после ответа — другая карточка чтения
    with connect() as conn:
        ids = []
        for _ in range(20):
            task = primary.practice_task(conn, sid, 4, "reading")
            assert task is not None and task["subject"] == "reading" and task["grade"] == 4
            assert not ids or task["id"] != ids[-1]
            ids.append(task["id"])
            ok, nxt, _note = primary.answer(conn, sid, task, task["accept"][0])
            assert ok and nxt is not None and nxt["subject"] == "reading" and nxt["id"] != task["id"]
        assert len(set(ids)) == len(ids)
    # всё решено — повтор допустим, но не подряд один id: любая карточка предмета, кроме последних попыток
    with connect() as conn:
        for task_id in _all_ids():
            primary.record(conn, sid, primary.get_task(task_id), True, "ок")
        assert _reading(conn, sid)["done"] == CARDS
        repeats = []
        for _ in range(20):
            task = primary.practice_task(conn, sid, 4, "reading")
            assert task is not None and task["subject"] == "reading"
            assert task["id"] not in repeats[-primary.RECENT_LIMIT:]                # не из последних попыток
            repeats.append(task["id"])
            nxt = primary.next_open(4, "reading", task["id"], set(_all_ids()), exclude=repeats[-primary.RECENT_LIMIT:])
            assert nxt is not None and nxt["subject"] == "reading" and nxt["id"] != task["id"]
            primary.record(conn, sid, task, True, task["accept"][0])
        assert len(set(repeats)) > 1


def test_reading_progress_counts_generator_cards(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    _umedu(monkeypatch)
    sid = _student(client, "yaromir4sum")
    quarters = {t["quarter"] for t in curriculum.topics_for("school_russia", 4, "reading")}
    with connect() as conn:
        assert primary.tasks_for(4, "reading") == []
        subj = _reading(conn, sid)
        assert (subj["done"], subj["total"], subj["title"], subj["emoji"]) == (0, CARDS, "Литературное чтение", "📚")
        assert [s["id"] for s in primary.summary(conn, sid, 4)["subjects"]] == ["math", "russian", "reading", "world"]
        view = primary.subject_view(conn, sid, 4, "reading")
        assert (view["done"], view["total"]) == (0, CARDS)
        assert {t["id"] for group in view["groups"] for t in group["tasks"]} == set(_all_ids())
        assert view["program"]["authors"]["reading"] == "Л. Ф. Климанова, В. Г. Горецкий"
        assert view["focus"] and len(view["quarters"]) == len(quarters)
        assert [s["id"] for s in primary.school_view(conn, sid, 4)["subjects"]] == ["math", "russian", "reading"]
    task = primary.get_task(_all_ids()[0])
    with connect() as conn:
        assert primary.answer(conn, sid, task, task["accept"][0])[0] is True
        assert (_reading(conn, sid)["done"], primary.subject_view(conn, sid, 4, "reading")["done"]) == (1, 1)
        assert [r["title"] for r in primary.summary(conn, sid, 4)["recent"]] == ["Литературное чтение"]
    # страница предмета, «Уроки» и «Успехи» открываются с чтением — пустой пул статики не мешает
    page = client.get("/u2/p/reading")
    assert page.status_code == 200 and "Литературное чтение" in page.text and "Л. Ф. Климанова" in page.text
    assert "Верно 1 из %d" % CARDS in page.text
    for url in ("/u2/subjects", "/u2/progress"):
        html = client.get(url).text
        assert 'class="u2-sub-ico reading"' in html and "Литературное чтение" in html


def test_grade4_today_has_reading_card_and_four_cards(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "yaromir4today")
    page = client.get("/u2/today").text
    assert "Литературное чтение" in page
    assert "Цель дня: 0 из 4" in _text(page)
    assert page.count('class="u2-card u2-link jr-card') >= 4


def test_grade3_today_has_no_reading(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "yaromir3noread", grade=3)
    page = client.get("/u2/today").text
    assert "Литературное чтение" not in page
    assert "Цель дня: 0 из 3" in _text(page)
    assert page.count('class="u2-card u2-link jr-card') == 3


def test_reading_subject_page_no_zero_of_zero(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "yaromir4subj")
    page = client.get("/u2/p/reading")
    assert page.status_code == 200
    assert "Литературное чтение" in page.text
    assert "0 из 0" not in page.text
    assert "Верно 0 из 0" not in page.text


def test_reading_topic_choice_student_and_parent_and_rejects(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect
    from test_app import _fam_csrf
    from test_primary import _child

    _umedu(monkeypatch)
    sid = _student(client, "yaromir4topic")
    topics = curriculum.topics_for("school_russia", 4, "reading")
    own = topics[1]["id"] if len(topics) > 1 else topics[0]["id"]

    # ученик меняет тему чтения (с CSRF)
    page = client.get("/u2/today").text
    csrf = _csrf(page)
    r = client.post("/u2/today/focus", data={"csrf": csrf, "subject": "reading", "topic": own},
                    follow_redirects=False)
    assert r.status_code == 303
    assert primary.get_pref(connect(), sid, "topic_reading") == own

    # чужая тема / чужой предмет — отказ
    for bad_topic in ("m4muldiv", "m4ncase", "no-such"):
        r = client.post("/u2/today/focus", data={"csrf": csrf, "subject": "reading", "topic": bad_topic},
                        follow_redirects=False)
        assert r.status_code == 400
    r = client.post("/u2/today/focus", data={"subject": "reading", "topic": own})
    assert r.status_code == 403  # без CSRF

    # родитель меняет тему чтения (с CSRF)
    client.cookies.clear()
    from app import students
    students._signups.clear()
    form = {"pname": "Мама", "plogin": "mama4r", "ppassword": "dlinnyi-parol", "name": "Яромир",
            "grade": 4, "login": "yaromir4ptopic", "password": "kot-luna-27", "consent": "1"}
    r = client.post("/family/new-child", data=form, follow_redirects=False)
    assert r.status_code == 303, r.text
    sid2 = connect().execute("SELECT id FROM users WHERE username = 'yaromir4ptopic'").fetchone()[0]
    card = client.get("/family/child/%d" % sid2).text
    assert "Литературное чтение" in card
    r = client.post("/family/child/%d/topic" % sid2,
                    data={"csrf": _fam_csrf(card), "subject": "reading", "topic": own},
                    follow_redirects=False)
    assert r.status_code == 303
    assert primary.get_pref(connect(), sid2, "topic_reading") == own
    # чужая тема/предмет для родителя — отказ
    for bad_subject, bad_topic in (("reading", "m4muldiv"), ("math", own), ("world", own)):
        r = client.post("/family/child/%d/topic" % sid2,
                        data={"csrf": _fam_csrf(card), "subject": bad_subject, "topic": bad_topic},
                        follow_redirects=False)
        assert r.status_code in (400, 404)


def test_fable_task_opens_from_its_topic(client, monkeypatch):
    from app import primary
    from app.db import connect

    _umedu(monkeypatch)
    sid = _student(client, "fable4")
    with connect() as db:
        assert primary.set_focus(db, sid, 4, "reading", "r4fable")
    page = client.get("/u2/p/reading")
    assert "Тренировать эту тему" in page.text
    group = next(group for group in page.context["view"]["groups"] if group["current"])
    assert group["topic"] == "Басни Крылова (повторение)"
    tid = "gen-lfable-20"
    url = f"/u2/p/reading/{tid}"
    section = page.text.split(f'<h2 class="u2-h2">{group["topic"]}', 1)[1].split("</ul>", 1)[0]
    assert f'href="{url}"' in section
    task_page = client.get(url)
    assert task_page.status_code == 200 and "Найди лишнее" in task_page.text
    assert client.get("/u2/p/math/" + tid).status_code == 404
    assert url not in client.get("/u2/p/math").text


def test_reading_answer_route_counts(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect

    _umedu(monkeypatch)
    sid = _student(client, "yaromir4ans")
    page = client.get("/u2/today").text
    csrf = _csrf(page)
    with connect() as conn:
        plan = primary.today_plan(conn, sid, 4)
    reading = next(it for it in plan["items"] if it["subject"] == "reading")
    task = primary.get_task(reading["id"])
    assert task and task["subject"] == "reading"
    r = client.post("/u2/p/reading/%s" % reading["id"],
                    data={"csrf": csrf, "answer": task["accept"][0]})
    assert r.status_code == 200
    assert "Верно" in r.text
    with connect() as conn:
        done = conn.execute(
            "SELECT ok FROM primary_attempt WHERE student_id=? AND task_id=? ORDER BY id DESC LIMIT 1",
            (sid, reading["id"])).fetchone()
    assert done and done[0] == 1


def test_split_quote_breaks_verse_prompt_into_lead_lines_question():
    from app import primary

    split = primary.split_quote
    # цитата со « / »: вводная часть, строки стихов и вопрос после цитаты
    assert split("Прочитай строки: «Подруга дней моих суровых, / Голубка дряхлая моя!» Кому они обращены?") == {
        "lead": "Прочитай строки:", "lines": ["Подруга дней моих суровых,", "Голубка дряхлая моя!"],
        "question": "Кому они обращены?"}
    # название в «ёлочках» — не цитата: берём ту, где есть « / »; точку после неё пропускаем, вопрос — с заглавной
    assert split("Прочитай строки из стихотворения А. С. Пушкина «Туча»: «Последняя туча рассеянной бури! / "
                 "Одна ты несёшься по ясной лазури…». Что такое лазурь?") == {
        "lead": "Прочитай строки из стихотворения А. С. Пушкина «Туча»:",
        "lines": ["Последняя туча рассеянной бури!", "Одна ты несёшься по ясной лазури…"],
        "question": "Что такое лазурь?"}
    assert split("В строках «Ещё земли печален вид, / А воздух уж весну дышит» что происходит раньше: земля "
                 "красивее или воздух весенний?") == {
        "lead": "В строках", "lines": ["Ещё земли печален вид,", "А воздух уж весну дышит"],
        "question": "Что происходит раньше: земля красивее или воздух весенний?"}
    # вопрос стоит перед цитатой («…»?) — заголовком идёт он, вводной части нет
    assert split("Кто написал строки «Есть в осени первоначальной / Короткая, но дивная пора…»?") == {
        "lead": "", "lines": ["Есть в осени первоначальной", "Короткая, но дивная пора…"],
        "question": "Кто написал строки?"}
    # без цитаты, цитата без « / », пустая строка — None: задание показываем как раньше
    assert split("Сколько будет 2 + 2?") is None
    assert split("Прочитай строку летописи: «И повесил Олег щит свой на вратах Царьграда». Что означал щит?") is None
    assert split("") is None and split(None) is None
    assert split("«строка / »") is None                             # одна строка — не стихи
    # все карточки чтения с « / » внутри цитаты разбираются: строки без разделителя, вопрос есть
    quoted = [i for i in _all_ids() if split(primary.get_task(i)["prompt"])]
    assert len(quoted) >= 10
    for i in quoted:
        q = split(primary.get_task(i)["prompt"])
        assert len(q["lines"]) >= 2 and all(" / " not in ln for ln in q["lines"]) and q["question"], i


def test_reading_task_page_shows_verse_quote_as_block(client, monkeypatch):  # noqa: F811
    from app import primary
    _umedu(monkeypatch)
    _student(client, "yaromir4quote")
    task = primary.get_task("gen-lclas-1")                           # Ершов: три строки, «О ком они?»
    q = primary.split_quote(task["prompt"])
    assert q and len(q["lines"]) == 3 and " / " in task["prompt"]
    html = client.get("/u2/p/reading/gen-lclas-1").text
    assert '<p class="jr-quote-lead">%s</p>' % q["lead"] in html
    assert '<blockquote class="jr-quote">' in html
    for n, line in enumerate(q["lines"]):                            # каждая строка отдельно, без « / »
        shown = ("«" if n == 0 else "") + line + ("»" if n == len(q["lines"]) - 1 else "")
        assert '<span class="jr-quote-line">%s</span>' % shown in html
    assert '<h1 class="u2-h1 jr-prompt after-quote">%s</h1>' % q["question"] in html
    assert task["prompt"] not in html and " / " not in html
    # страница после верного ответа — с той же шапкой условия
    csrf = _csrf(client.get("/u2/today").text)
    r = client.post("/u2/p/reading/gen-lclas-1", data={"csrf": csrf, "answer": task["accept"][0]})
    assert r.status_code == 200 and "Верно" in r.text and '<blockquote class="jr-quote">' in r.text
    # цитата без « / » и задание математики — как раньше: один заголовок с условием, блока цитаты нет
    single = next(primary.get_task(i) for i in _all_ids()
                  if "«" in primary.get_task(i)["prompt"] and not primary.split_quote(primary.get_task(i)["prompt"]))
    math = primary.tasks_for(4, "math")[0]
    for other in (single, math):
        html = client.get("/u2/p/%s/%s" % (other["subject"], other["id"])).text
        assert "jr-quote" not in html and '<h1 class="u2-h1 jr-prompt' in html and other["prompt"] in html
    # вывод экранирован: разметки в частях условия на странице нет
    monkeypatch.setattr(primary, "split_quote", lambda _p: {
        "lead": "<b>вести</b>", "lines": ["<i>строка</i>", "строка 2"], "question": "<s>вопрос?</s>"})
    html = client.get("/u2/p/reading/gen-lclas-1").text
    for raw, escaped in (("<b>вести</b>", "&lt;b&gt;вести&lt;/b&gt;"), ("<i>строка</i>", "&lt;i&gt;строка&lt;/i&gt;"),
                         ("<s>вопрос?</s>", "&lt;s&gt;вопрос?&lt;/s&gt;")):
        assert raw not in html and escaped in html


def test_parent_feed_shortens_long_prompt(client, monkeypatch):  # noqa: F811
    from app import primary
    from app.db import connect

    _umedu(monkeypatch)
    sid = _student(client, "yaromir4feed")
    # самое длинное задание чтения с цитатой (Пушкин, «Свет мой, зеркальце!»): верный ответ
    task = max((primary.get_task(i) for i in _all_ids() if primary.split_quote(primary.get_task(i)["prompt"])),
               key=lambda t: len(t["prompt"]))
    assert len(task["prompt"]) > 100
    with connect() as conn:
        assert primary.answer(conn, sid, task, task["accept"][0])[0] is True
    client.cookies.clear()
    r = client.post("/family/login", data={"username": "mama4", "password": "dlinnyi-parol"}, follow_redirects=False)
    assert r.status_code == 303
    page = client.get("/family/child/%d" % sid).text
    feed = re.search(r'<b class="plus">Верно</b> ([^<]*?) <small class="muted">([^<]*)</small>', page)
    assert feed and "Литературное чтение" in feed.group(1) and task["topic"] in feed.group(1)
    short = feed.group(2)
    assert task["prompt"] not in page                            # целиком условие в ленте нет
    assert short.endswith("…") and len(short) <= 70 and task["prompt"].startswith(short[:-1])
