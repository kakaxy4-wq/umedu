"""1.6.35: слабые темы для родителя — блок на странице ребёнка 3–8 класса и строки в воскресном отчёте.

Подход к заданию — до верного ответа или второй ошибки (правило 1.6.34): первая ошибка подхода ещё не провал,
поэтому одна ошибка на задании темой «для повторения» не считается. Слабая тема — задания с двумя и более
ошибками (за подход или на разных повторах), стоящие в расписании повторения, либо последняя входная проверка
темы с итогом «нужно разобраться» (app/weak_topics.py). Отправка в Telegram не запускается: проверяем только текст.
"""
import re
from contextlib import closing

import pytest

from app import config, family, junior, parent_bot, primary, students, weak_topics
from app.db import connect
from test_app import _fam_csrf, client  # noqa: F401
from test_primary import _child


@pytest.fixture
def umedu(monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)


def _sid(login):
    return connect().execute("SELECT id FROM users WHERE username = ?", (login,)).fetchone()[0]


def _student(sid):
    return dict(connect().execute("SELECT * FROM users WHERE id = ?", (sid,)).fetchone())


def _answers(sid, task_id, oks, day="2026-12-01", due="2026-12-02"):
    """Ответы на задание по очереди (1 — верно, 0 — ошибка) и, как в primary.record, строка расписания повтора
    после ошибки (повтор — завтра; due — срок повтора)."""
    with closing(connect()) as conn, conn:
        for i, ok in enumerate(oks):
            conn.execute("INSERT INTO primary_attempt (student_id, task_id, ok, given, created_at) "
                         "VALUES (?, ?, ?, '', ?)", (sid, task_id, ok, "%sT10:%02d:00" % (day, i)))
        if 0 in oks:
            conn.execute("INSERT INTO primary_review (student_id, task_id, box, due) VALUES (?, ?, 0, ?) "
                         "ON CONFLICT(student_id, task_id) DO UPDATE SET box = 0, due = excluded.due",
                         (sid, task_id, due))


def _entry(sid, scope, topic, status="gap", day="2026-12-01"):
    """Сданная входная проверка темы (day задаёт порядок: позже — новее)."""
    with closing(connect()) as conn, conn:
        conn.execute("INSERT INTO entry_check (student_id, scope, topic, tasks, created_at, finished_at, "
                     "right_count, total, status) VALUES (?, ?, ?, '[]', ?, ?, 2, 6, ?)",
                     (sid, scope, topic, day + "T09:00:00", day + "T09:05:00", status))


def _add_child(client, grade, login, name):
    """Ещё один ребёнок в кабинете того же родителя (родитель вошёл после _child)."""
    students._signups.clear()
    page = client.get("/family/new-child").text
    r = client.post("/family/new-child", data={"name": name, "grade": grade, "login": login,
                                               "password": "kot-luna-27", "consent": "1", "csrf": _fam_csrf(page)},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return _sid(login)


def _block(html):
    """Блок «Что стоит повторить» целиком или пустая строка, если блока нет."""
    m = re.search(r'<section class="card parent-weak".*?</section>', html, re.S)
    return m.group() if m else ""


def _group(mod, sid, grade, subject, topic):
    """Карточка темы на странице предмета: done/total — все задания темы, новых форматов (пары, «лишнее», картинка) в том числе."""
    return next(g for g in mod.subject_view(connect(), sid, grade, subject)["groups"] if g["topic"] == topic)


# строка блока про задания в расписании повторения — только при weak.waiting > 0. Говорит о заданиях, которые ждут
# повторения (не о всех темах списка), и в будущем времени: план дня берёт задания с пришедшим сроком, а после
# ошибки срок — завтра, после верного повтора — не раньше чем через день (primary.record), так что «уже входят» ложно.
DAY_PLAN_LINE = "Задания, которые ждут повторения, придут в плане дня"
OLD_DAY_PLAN_LINE = "уже входят в план дня"


def _pid(username):
    return connect().execute("SELECT id FROM parents WHERE username = ?", (username,)).fetchone()[0]


# ------------------------------------------------------------------ страница ребёнка: одна ошибка не в счёт, две — слабая тема
def test_one_miss_is_not_a_weak_topic_and_two_are(client, umedu):  # noqa: F811
    _child(client, 3, "vasja3", "Вася")
    sid = _sid("vasja3")
    assert weak_topics.view(connect(), _student(sid)) is None               # данных нет — блока не будет
    assert "Что стоит повторить" not in client.get("/family/child/%d" % sid).text

    _answers(sid, "m3-01", [0])                                           # первая ошибка подхода: вторая попытка на месте
    assert weak_topics.view(connect(), _student(sid)) == {"topics": [], "waiting": 0}
    page = client.get("/family/child/%d" % sid).text
    block = _block(page)
    assert "Что стоит повторить" in block and "Тем, где ошибки повторяются, сейчас нет." in block
    assert DAY_PLAN_LINE not in page and OLD_DAY_PLAN_LINE not in page    # ошибка одна — повтор не ждёт, строки нет
    assert "Таблица умножения" not in block

    _answers(sid, "m3-01", [1], day="2026-12-02")                         # исправился на второй попытке
    assert weak_topics.view(connect(), _student(sid))["topics"] == []

    _answers(sid, "m3-05", [0, 0], day="2026-12-03", due="2026-12-05")    # две ошибки за один подход
    _answers(sid, "m3-09", [0, 1], day="2026-12-04")                      # ошибка, потом верно…
    _answers(sid, "m3-09", [0], day="2026-12-10")                         # …и снова ошибка на повторе
    for tid in ("r3-01", "r3-02"):                                        # два задания одной темы — одна строка
        _answers(sid, tid, [0, 0], day="2026-12-05")
    _answers(sid, "m3-14", [1], day="2026-12-06")                         # решено без ошибок
    view = weak_topics.view(connect(), _student(sid))
    assert [(t["subject"], t["topic"], t["waiting"], t["gap"], t["due"], t["note"]) for t in view["topics"]] == [
        # у кого срок повтора раньше, тот первым; при одном сроке — порядок предметов и тем в банке
        ("math", "Многозначные числа", 1, False, "2026-12-02", "1 задание ждёт повторения"),
        ("russian", "Состав слова", 2, False, "2026-12-02", "2 задания ждут повторения"),
        ("math", "Деление", 1, False, "2026-12-05", "1 задание ждёт повторения")]
    assert view["waiting"] == 4
    page = client.get("/family/child/%d" % sid).text
    block = _block(page)
    assert "Что стоит повторить" in block and DAY_PLAN_LINE in block        # задания ждут повторения — строка на месте
    assert OLD_DAY_PLAN_LINE not in page                                   # в плане дня повтор не сегодня: «уже входят» — нет
    for line in ("Русский язык · Состав слова — 2 задания ждут повторения",
                 "Математика · Деление — 1 задание ждёт повторения",
                 "Математика · Многозначные числа — 1 задание ждёт повторения"):
        assert line in block, line
    assert "Таблица умножения" not in block and "Задачи" not in block and "Тем, где" not in block
    assert "Последние успехи" in page and "Пока не так" not in page       # остальная страница как была

    with closing(connect()) as conn, conn:                                # повтор пройден — тема ушла сама
        conn.execute("DELETE FROM primary_review WHERE student_id = ? AND task_id = 'm3-05'", (sid,))
    assert [t["topic"] for t in weak_topics.view(connect(), _student(sid))["topics"]] == \
        ["Многозначные числа", "Состав слова"]


def test_page_without_answers_shows_nothing_and_after_a_clean_answer_a_calm_line(client, umedu):  # noqa: F811
    _child(client, 4, "nina4", "Нина")
    sid = _sid("nina4")
    page = client.get("/family/child/%d" % sid).text
    assert "Что стоит повторить" not in page and "parent-weak" not in page
    _answers(sid, "m4-01", [1])
    page = client.get("/family/child/%d" % sid).text
    block = _block(page)
    assert "Что стоит повторить" in block and "Тем, где ошибки повторяются, сейчас нет." in block
    assert "ждут повторения" not in block and "входной проверке" not in block


# ------------------------------------------------------------------ входная проверка «нужно разобраться»
def test_entry_check_gap_until_retaken_or_worked_through(client, umedu):  # noqa: F811
    _child(client, 4, "gena4", "Гена")
    sid = _sid("gena4")
    _entry(sid, "pr-math-4", "Доли")
    _entry(sid, "pr-math-4", "Задачи", status="know")
    _entry(sid, "pr-russian-4", "Падежи", day="2026-12-02")
    _entry(sid, "pr-russian-4", "Падежи", status="know", day="2026-12-05")   # пересдал — итог «знаю»
    _entry(sid, "pr-math-4", "Единицы измерения")
    _entry(sid, "oge-inf-2026", "16", day="2026-12-02")                      # номер экзамена — не школьная тема
    _entry(sid, "pr-math-5", "Обыкновенные дроби", day="2026-12-02")         # чужой класс
    _entry(sid, "pr-world-4", "Такой темы нет")                              # темы нет в банке
    view = weak_topics.view(connect(), _student(sid))
    assert [(t["subject"], t["topic"], t["waiting"], t["gap"], t["note"]) for t in view["topics"]] == [
        ("math", "Доли", 0, True, "по входной проверке нужно разобраться"),
        ("math", "Единицы измерения", 0, True, "по входной проверке нужно разобраться")]
    page = client.get("/family/child/%d" % sid).text
    block = _block(page)
    assert "Математика · Доли — по входной проверке нужно разобраться" in block
    assert "Падежи" not in block and "Задачи" not in block and "Обыкновенные дроби" not in block
    assert DAY_PLAN_LINE not in page and OLD_DAY_PLAN_LINE not in page     # только входная проверка — повторов нет
    assert block.count("<li>") == 2                                         # обе темы на месте
    assert "Входные проверки" in page                                       # прежний блок входных проверок на месте

    for tid in ("m4-18", "m4-19", "m4-20", "m4-21", "m4-22"):               # тема отработана — обычные задания решены
        _answers(sid, tid, [1])
    assert [t["topic"] for t in weak_topics.view(connect(), _student(sid))["topics"]] == ["Доли"]
    page = client.get("/family/child/%d" % sid).text
    assert "Единицы измерения" not in _block(page)                          # тема ушла из блока (в чипах школы она остаётся)
    assert DAY_PLAN_LINE not in page and OLD_DAY_PLAN_LINE not in page     # осталась тема только по входной проверке
    # с 1.6.48 в теме есть пары и «лишнее»: счётчик на странице предмета считает их вместе с обычными,
    # а слабую тему они не держат — решили и их, тема по-прежнему закрыта
    units = _group(primary, sid, 4, "math", "Единицы измерения")
    assert (units["done"], units["total"]) == (5, 7)
    for tid in ("match4-01", "odd4-01"):
        _answers(sid, tid, [1])
    units = _group(primary, sid, 4, "math", "Единицы измерения")
    assert (units["done"], units["total"], units["state"]) == (7, 7, "done")
    assert "Единицы измерения" not in [t["topic"] for t in weak_topics.view(connect(), _student(sid))["topics"]]

    _answers(sid, "m4-10", [0, 0])                                         # и повтор: оба признака в одной строке
    view = weak_topics.view(connect(), _student(sid))
    assert [(t["topic"], t["waiting"], t["note"]) for t in view["topics"]] == [
        ("Доли", 1, "1 задание ждёт повторения · по входной проверке нужно разобраться")]
    page = client.get("/family/child/%d" % sid).text
    assert "Математика · Доли — 1 задание ждёт повторения · по входной проверке нужно разобраться" in page
    assert DAY_PLAN_LINE in page and OLD_DAY_PLAN_LINE not in page         # у темы есть повтор — строка на месте

    _entry(sid, "pr-math-4", "Доли", status="know", day="2026-12-08")       # пересдал входную — остался только повтор
    view = weak_topics.view(connect(), _student(sid))
    assert [(t["topic"], t["waiting"], t["gap"]) for t in view["topics"]] == [("Доли", 1, False)]


def test_new_format_tasks_alone_do_not_close_a_gap_topic(client, umedu):  # noqa: F811
    """Задания новых форматов (пары, «лишнее», картинка) — дополнительные: тема с итогом «нужно разобраться»
    остаётся слабой, пока не решены её обычные задания, даже если все новые форматы решены. Условие закрытия то же,
    что до 1.6.48: у 4 класса задания генератора темы идут в счёт вместе с обычными, у 5–8 классов — нет."""
    _child(client, 4, "dima4", "Дима")
    sid = _sid("dima4")
    _entry(sid, "pr-math-4", "Единицы измерения")
    for tid in ("match4-01", "odd4-01"):                                   # решены оба задания новых форматов темы
        _answers(sid, tid, [1])
    units = _group(primary, sid, 4, "math", "Единицы измерения")
    assert (units["done"], units["total"], units["state"]) == (2, 7, "progress")   # счётчик страницы — все задания
    assert [(t["topic"], t["gap"]) for t in weak_topics.view(connect(), _student(sid))["topics"]] == [
        ("Единицы измерения", True)]
    for tid in ("m4-18", "m4-19", "m4-20"):                                # три обычных из пяти — мало
        _answers(sid, tid, [1])
    assert [t["topic"] for t in weak_topics.view(connect(), _student(sid))["topics"]] == ["Единицы измерения"]
    for tid in ("gen-units-km2m-2", "gen-units-kg2g-2"):                   # и два генератора темы — как до 1.6.48
        _answers(sid, tid, [1])
    assert weak_topics.view(connect(), _student(sid)) == {"topics": [], "waiting": 0}
    assert _group(primary, sid, 4, "math", "Единицы измерения")["state"] == "done"

    _child(client, 5, "zoya5", "Зоя")                                      # младший путь — то же правило
    sid = _sid("zoya5")
    _entry(sid, "jr-math-5", "Обыкновенные дроби")
    _answers(sid, "match5-01", [1])
    assert [t["topic"] for t in weak_topics.view(connect(), _student(sid))["topics"]] == ["Обыкновенные дроби"]
    for tid in ("jm5-07", "jm5-08", "jm5-09", "jm5-10", "jm5-11", "jm5-12"):
        _answers(sid, tid, [1])
    assert weak_topics.view(connect(), _student(sid)) == {"topics": [], "waiting": 0}
    assert _group(junior, sid, 5, "math", "Обыкновенные дроби")["state"] == "done"


# ------------------------------------------------------------------ смешанный список: темы с повторами и только по входной проверке
def test_mixed_list_line_is_about_waiting_tasks_and_not_about_every_topic(client, umedu):  # noqa: F811
    """В списке две разные темы: у одной задание в расписании повторения, другая — только по входной проверке.
    Строка блока говорит о заданиях, которые ждут повторения, а не об «этих темах» (у «Падежей» повторов нет), и в будущем
    времени: после двух ошибок primary.record ставит повтор на завтра — в плане дня сегодня его ещё нет."""
    _child(client, 4, "griwa4", "Гриша")
    sid = _sid("griwa4")
    with closing(connect()) as conn, conn:                                 # две ошибки, как в жизни: повтор — завтра
        notes = [primary.record(conn, sid, primary.get_task("m4-10"), False, "") for _ in range(2)]
    assert notes == ["Повторим завтра.", "Повторим завтра."]
    _entry(sid, "pr-russian-4", "Падежи")                                   # только входная проверка — заданий на повторение нет
    view = weak_topics.view(connect(), _student(sid))
    assert [(t["subject"], t["topic"], t["waiting"], t["gap"]) for t in view["topics"]] == [
        ("math", "Доли", 1, False), ("russian", "Падежи", 0, True)]
    assert view["waiting"] == 1
    with closing(connect()) as conn, conn:
        plan = primary.today_plan(conn, sid, 4)
    assert [it["id"] for it in plan["items"] if it["why"] == "повтори"] == []   # срок не пришёл — в плане дня его нет

    page = client.get("/family/child/%d" % sid).text
    block = _block(page)
    assert "Что стоит повторить" in block and block.count("<li>") == 2       # обе темы в блоке
    assert "Математика · Доли — 1 задание ждёт повторения" in block
    assert "Русский язык · Падежи — по входной проверке нужно разобраться" in block
    assert block.count(DAY_PLAN_LINE) == 1                                  # строка одна, внутри блока: «придут», не «уже входят»
    assert OLD_DAY_PLAN_LINE not in page


def test_old_grade_reviews_are_not_shown_after_the_grade_changed(client, umedu):  # noqa: F811
    """После смены класса повтор заданий прошлого класса в план не приходит — родителю он тоже не показывается."""
    _child(client, 3, "zina3", "Зина")
    sid = _sid("zina3")
    _answers(sid, "m3-05", [0, 0])
    assert weak_topics.view(connect(), _student(sid))["topics"]
    with closing(connect()) as conn, conn:
        conn.execute("UPDATE users SET grade = 4, subjects = 'primary' WHERE id = ?", (sid,))
    assert weak_topics.view(connect(), _student(sid)) == {"topics": [], "waiting": 0}


# ------------------------------------------------------------------ младший путь 5–8 и экзаменационный путь
def test_junior_path_has_the_same_block(client, umedu):  # noqa: F811
    _child(client, 5, "lena5", "Лена")
    sid = _sid("lena5")
    _answers(sid, "jm5-01", [0, 0])
    _answers(sid, "jru5-19", [0, 1])
    _entry(sid, "jr-russian-5", "Обращение")
    view = weak_topics.view(connect(), _student(sid))
    assert [(t["subject_title"], t["topic"], t["waiting"], t["gap"]) for t in view["topics"]] == [
        ("Математика", "Натуральные числа и порядок действий", 1, False),
        ("Русский язык", "Обращение", 0, True)]
    page = client.get("/family/child/%d" % sid).text
    block = _block(page)
    assert "Младший путь" in page and "Что стоит повторить" in block
    assert DAY_PLAN_LINE in block and OLD_DAY_PLAN_LINE not in page         # повтор есть — строка на месте
    assert "Математика · Натуральные числа и порядок действий — 1 задание ждёт повторения" in block
    assert "Русский язык · Обращение — по входной проверке нужно разобраться" in block
    assert "Запятая" not in block


def test_exam_path_has_no_block(client, umedu):  # noqa: F811
    _child(client, 9, "olia9", "Оля")
    sid = _sid("olia9")
    with closing(connect()) as conn, conn:
        conn.execute("INSERT INTO skill_attempt (student_id, exam_id, task_key, score, day) "
                     "VALUES (?, 'oge-inf-2026', '16', 0, '2026-12-01')", (sid,))
    assert weak_topics.view(connect(), _student(sid)) is None
    page = client.get("/family/child/%d" % sid).text
    assert "Что стоит повторить" not in page and "parent-weak" not in page


# ------------------------------------------------------------------ чужой родитель
def test_other_parent_does_not_see_the_child_or_the_topics(client, umedu):  # noqa: F811
    _child(client, 3, "roma3", "Рома")
    sid = _sid("roma3")
    _answers(sid, "m3-05", [0, 0])
    with closing(connect()) as conn, conn:
        other, error = family.signup(conn, "Папа", "papa-chuzhou", "dlinnyi-parol", True)
        assert not error
        assert parent_bot.report(conn, other) is None                      # детей нет — отчёта нет
    client.post("/family/logout", data={"csrf": _fam_csrf(client.get("/family").text)})
    r = client.post("/family/login", data={"username": "papa-chuzhou", "password": "dlinnyi-parol"},
                    follow_redirects=False)
    assert r.status_code == 303
    assert client.get("/family/child/%d" % sid).status_code == 404        # чужого ребёнка не видно
    assert "Деление" not in client.get("/family").text


# ------------------------------------------------------------------ воскресный отчёт в Telegram
def test_report_names_weak_topics_only_when_they_exist(client, umedu):  # noqa: F811
    _child(client, 3, "timur3", "Тимур")
    sid3 = _sid("timur3")
    pid = _pid("mama3")
    report = parent_bot.report(connect(), pid)
    assert "На этой неделе заданий ещё не было." in report                 # отчёт без слабых тем — как раньше
    assert "Стоит повторить" not in report and "повторения" not in report

    _answers(sid3, "m3-01", [0, 1])                                        # одна ошибка и верный ответ — не тема
    report = parent_bot.report(connect(), pid)
    assert "Стоит повторить" not in report and "повторения" not in report

    _answers(sid3, "m3-05", [0, 0])
    _answers(sid3, "r3-06", [0, 0], day="2026-12-03")
    report = parent_bot.report(connect(), pid)
    assert "• Стоит повторить: математика — деление, русский язык — части речи." in report
    assert "• Ждут повторения 2 задания — повторы придут в плане дня." in report
    assert "таблица умножения" not in report
    assert report.index("Стоит повторить") < report.index("Открыть в кабинете")

    # экзаменационный путь в той же семье: строки о слабых темах к нему не добавляются
    sid9 = _add_child(client, 9, "katja9", "Катя")
    report = parent_bot.report(connect(), pid)
    timur, katja = report.split("<b>Катя</b>")
    assert "• Стоит повторить: математика — деление, русский язык — части речи." in timur
    assert "• Ждут повторения 2 задания — повторы придут в плане дня." in timur
    assert "Стоит повторить" not in katja and "повторения" not in katja
    assert "На этой неделе занятий не было." in katja and "Открыть в кабинете" in katja
    assert weak_topics.view(connect(), _student(sid9)) is None
    assert "Что стоит повторить" not in client.get("/family/child/%d" % sid9).text


def test_report_counts_one_waiting_task_and_cuts_long_lists(client, umedu):  # noqa: F811
    _child(client, 5, "vera5", "Вера")
    sid = _sid("vera5")
    pid = _pid("mama5")
    _answers(sid, "jm5-01", [0, 0])
    _entry(sid, "jr-russian-5", "Обращение")
    report = parent_bot.report(connect(), pid)
    assert "• Стоит повторить: математика — натуральные числа и порядок действий, русский язык — обращение." in report
    assert "• Ждёт повторения 1 задание — повтор придёт в плане дня." in report

    for tid in ("jm5-07", "jm5-13", "jru5-01", "jru5-07"):                 # ещё четыре темы: в отчёте четыре и «и ещё»
        _answers(sid, tid, [0, 0], day="2026-12-04")
    report = parent_bot.report(connect(), pid)
    # предмет пишем один раз перед своими темами; в отчёте четыре темы, остальные — «и ещё»
    assert ("• Стоит повторить: математика — натуральные числа и порядок действий, обыкновенные дроби, "
            "десятичные дроби, русский язык — разделительные Ъ и Ь и мягкий знак после шипящих, и ещё 2 темы.") in report
    assert "Ждут повторения 5 заданий — повторы придут в плане дня." in report
    assert "части речи" not in report and "обращение" not in report        # пятая и шестая темы за пределом строки
    page = client.get("/family/child/%d" % sid).text
    block = _block(page)
    assert block.count("<li>") == 6 and "Обыкновенные дроби" in block and "Части речи" in block   # на странице — все темы
    assert DAY_PLAN_LINE in block and OLD_DAY_PLAN_LINE not in page         # повтор и тема только по входной проверке


def test_report_escapes_topic_and_subject_titles():
    """Названия тем и предметов — из банка, но в HTML они уходят экранированными; аббревиатуру оставляем как есть."""
    data = {"topics": [{"subject_title": "Математика", "topic": "НОД <и> НОК", "waiting": 1, "gap": False},
                       {"subject_title": "Математика", "topic": "Деление", "waiting": 1, "gap": False},
                       {"subject_title": "Русский язык", "topic": "Жи-ши", "waiting": 0, "gap": True}],
            "waiting": 2}
    assert parent_bot._weak_lines(data) == [
        "• Стоит повторить: математика — НОД &lt;и&gt; НОК, деление, русский язык — жи-ши.",
        "• Ждут повторения 2 задания — повторы придут в плане дня."]
    assert parent_bot._weak_lines({"topics": [], "waiting": 0}) == [] and parent_bot._weak_lines(None) == []
