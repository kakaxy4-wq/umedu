"""3 класс: «Разобраться» и теория тем (тот же механизм, что у 4 класса, с 1.6.32), задания генератора ведут
к теории своей темы, две ошибки подряд предлагают теорию, своя вторая подсказка у каждого задания,
а 4 класс и 5–8 классы от этого не изменились."""
import re

from test_app import client  # noqa: F401
from test_grade4 import _csrf, _student, _umedu

from app import junior, learn_aid, primary, theory
from app.content import primary_gen
from app.content.primary_tasks import HINTS_3

# темы 3 класса в порядке теории: темы статики по банку, затем темы генератора, которых в статике нет
TOPICS = {
    "math": ["Таблица умножения", "Деление", "Многозначные числа", "Задачи", "Единицы измерения",
             "Периметр и площадь", "Порядок действий"],
    "russian": ["Состав слова", "Части речи", "Безударные гласные", "Парные согласные", "Жи-ши",
                "Разделительные ъ и ь", "Словарные слова"],
    "world": ["Земля и страна", "Живая и неживая природа", "Животные и растения", "Вода и воздух", "Человек",
              "Безопасность"],
}
# темы только у генератора — на странице предмета у них нет карточки, теория открывается из задания
GEN_ONLY = {"math": "Порядок действий", "russian": "Словарные слова"}
EXAM = {"math": "jr-math-3", "russian": "jr-rus-3", "world": "jr-world-3"}
# виды генератора 3 класса → тема
KINDS = {"math": {"mul": "Таблица умножения", "div": "Деление", "ord": "Порядок действий"},
         "russian": {"rud": "Словарные слова"}}
SOURCE = "ФГОС НОО / ФОП НОО, программа «Школа России» (3 класс)"


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


# ------------------------------------------------------------------ 1. файлы теории
def test_every_grade3_topic_has_verified_theory_with_matching_topic():
    assert primary.THEORY_GRADES == (3, 4)
    for subject, topics in TOPICS.items():
        eid = primary.exam_id_of(3, subject)
        assert eid == EXAM[subject]
        keys = primary.topic_keys(3, subject)
        assert list(keys) == topics and list(keys.values()) == list(range(1, len(topics) + 1)), subject
        # темы статики идут по банку, темы только генератора — последними (у окружающего мира их нет)
        static = list(dict.fromkeys(t["topic"] for t in primary.tasks_for(3, subject)))
        gen_only = [GEN_ONLY[subject]] if subject in GEN_ONLY else []
        assert list(keys)[:len(static)] == static and list(keys)[len(static):] == gen_only
        assert theory.keys_for(eid) == set(keys.values())
        for topic, key in keys.items():
            item = theory.get(eid, key)
            assert item and item["status"] == "verified" and item["topic"] == topic, (subject, key)
            assert item["exam_id"] == eid and item["key"] == key and theory.valid_for_exam(item)
            assert item["source"] == SOURCE and item["checked"] == "2026-12-26", item["slug"]
            for part in ("rule", "example", "mistakes"):
                assert len(str(item[part])) > 200, (item["slug"], part)
            assert 2 <= item["minutes"] <= 6, item["slug"]
    files = [it for it in theory.all_items().values() if it["exam_id"].endswith("-3")]
    assert len(files) == 20 and {it["exam_id"] for it in files} == set(EXAM.values())
    assert primary.exam_id_of(3, "reading") is None
    for bad in (("jr-read-3", 1), ("jr-math-3", 8), ("jr-math-3", "x"), ("jr-math-x", 1), ("jr-math-33", 1)):
        assert not primary.theory_key_exists(*bad), bad


def test_grade3_generator_tasks_lead_to_theory_of_their_topic():
    for subject, kinds in KINDS.items():
        keys = primary.topic_keys(3, subject)
        for kind, topic in kinds.items():
            assert kind in primary_gen.KINDS_BY_SUBJECT[(3, subject)]
            for _ in range(8):
                task = primary_gen.make_random(3, subject, kinds=(kind,))
                assert task and task["topic"] == topic
                assert primary.theory_url(task) == "/u2/learn/%s/%d" % (EXAM[subject], keys[topic]), task["id"]
    # и статика, и генератор одной темы ведут в один файл
    for tid, url in (("m3-01", "/u2/learn/jr-math-3/1"), ("gen-mul-6-7", "/u2/learn/jr-math-3/1"),
                     ("m3-05", "/u2/learn/jr-math-3/2"), ("gen-div-63-7", "/u2/learn/jr-math-3/2"),
                     ("m3-13", "/u2/learn/jr-math-3/3"), ("gen-ord-30-5-4", "/u2/learn/jr-math-3/7"),
                     ("r3-01", "/u2/learn/jr-rus-3/1"), ("gen-rud-город", "/u2/learn/jr-rus-3/7"),
                     ("w3-24", "/u2/learn/jr-world-3/6")):
        assert primary.theory_url(primary.get_task(tid)) == url, tid
    assert primary.topic_theory_url(3, "math", "Порядок действий") == "/u2/learn/jr-math-3/7"
    assert primary.topic_theory_url(3, "math", "Доли") == "" and primary.topic_theory_url(4, "math", "Доли")
    assert primary.theory_key_of(primary_gen.task_by_id("gen-rud-берег")) == 7


# ------------------------------------------------------------------ 2. страницы
def test_grade3_subject_page_shows_learn_link_for_every_static_topic(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "th3subj", grade=3)
    for subject, topics in TOPICS.items():
        page = client.get("/u2/p/%s" % subject).text
        static = [t for t in topics if t != GEN_ONLY.get(subject)]
        assert page.count('aria-label="Разобраться: ') == len(static), subject
        for topic in static:
            assert 'aria-label="Разобраться: %s"' % topic in page, (subject, topic)
            href = re.search(r'href="([^"]+)"\s+aria-label="Разобраться: %s"' % re.escape(topic), page).group(1)
            assert href == "/u2/learn/%s/%d" % (EXAM[subject], primary.topic_keys(3, subject)[topic]), (subject, topic)


def test_grade3_learn_page_opens_for_grade3_only(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    sid = _student(client, "th3learn", grade=3)
    from app.db import connect
    for subject in TOPICS:
        eid = EXAM[subject]
        for topic, key in primary.topic_keys(3, subject).items():
            page = client.get("/u2/learn/%s/%d" % (eid, key))
            assert page.status_code == 200, (eid, key)
            text = page.text
            assert '<h1 class="th-title">%s</h1>' % topic in text and SOURCE in text, (eid, key)
            for part in ("Правило", "Разобранный пример", "Типичные ошибки", 'class="th-answer"'):
                assert part in text, (eid, key, part)
            # «к заданию» ведёт на нерешённое задание этой же темы
            href = re.search(r'href="/u2/p/%s/([^"]+)"' % subject, text).group(1)
            task = primary.get_task(href)
            assert task and (task["grade"], task["subject"], task["topic"]) == (3, subject, topic), (topic, href)
            with connect() as conn:
                state = theory.state(conn, sid, eid, key)
            assert state["seen"] and state["streak"] == 0
    # прочитанная теория отмечена на странице предмета
    math = client.get("/u2/p/math").text
    assert math.count("Разобраться ✓") == 6 and math.count("Разобраться: ") == 6
    assert "Теория прочитана" in math and "6 из 6" in _text(math)
    # несуществующие номера и чужие классы/предметы
    for bad in ("/u2/learn/jr-math-3/8", "/u2/learn/jr-world-3/x", "/u2/learn/jr-read-3/1", "/u2/learn/jr-math-4/1",
                "/u2/learn/jr-math-5/1"):
        assert client.get(bad).status_code == 404, bad
    _student(client, "th4learn")                                    # четверокласснику теория 3 класса закрыта
    for subject in TOPICS:
        for key in primary.topic_keys(3, subject).values():
            assert client.get("/u2/learn/%s/%d" % (EXAM[subject], key)).status_code == 404, (subject, key)
    assert client.get("/u2/learn/jr-math-4/1").status_code == 200


# ------------------------------------------------------------------ 3. правило двух ошибок подряд
def test_grade3_two_wrong_in_a_row_offers_theory_static_and_generated(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    sid = _student(client, "th3wrong", grade=3)
    csrf = _csrf(client.get("/u2/today").text)
    for subject, tid in (("math", "m3-05"), ("math", "gen-ord-30-5-4"), ("russian", "r3-20"), ("russian", "gen-rud-город"),
                         ("world", "w3-13")):
        task = primary.get_task(tid)
        url = primary.theory_url(task)
        assert url == "/u2/learn/%s/%d" % (EXAM[subject], primary.topic_keys(3, subject)[task["topic"]])
        first = client.post("/u2/p/%s/%s" % (subject, tid), data={"csrf": csrf, "answer": "ошибка"}).text
        assert "Две ошибки подряд" not in first and 'href="%s"' % url in first       # «Открыть теорию»
        second = client.post("/u2/p/%s/%s" % (subject, tid), data={"csrf": csrf, "answer": "ошибка"}).text
        assert "Две ошибки подряд" in second and 'href="%s"' % url in second, tid
        learn = client.get(url)
        assert learn.status_code == 200 and "Две ошибки подряд, так бывает" in learn.text
    from app.db import connect
    with connect() as conn:
        assert theory.state(conn, sid, "jr-math-3", 7)["seen"]                    # открыл теорию — счётчик обнулён
        assert not theory.offer(conn, sid, "jr-math-3", 7)
    # верный ответ обнуляет счётчик ошибок
    task = primary.get_task("m3-06")
    client.post("/u2/p/math/m3-06", data={"csrf": csrf, "answer": "ошибка"})
    right = client.post("/u2/p/math/m3-06", data={"csrf": csrf, "answer": task["accept"][0]}).text
    assert "Верно!" in right and "Две ошибки подряд" not in right
    again = client.post("/u2/p/math/m3-06", data={"csrf": csrf, "answer": "ошибка"}).text
    assert "Две ошибки подряд" not in again and 'href="/u2/learn/jr-math-3/2"' in again


# ------------------------------------------------------------------ 4. вторая подсказка
def test_grade3_static_tasks_have_own_second_hint_without_answer():
    generic = {primary._HINT_NUM, primary._HINT_CHOICE, primary._HINT_LETTER, primary._HINT_TEXT}
    tasks = primary.tasks_for(3)
    assert len(tasks) == 76 and {t["id"] for t in tasks} == set(HINTS_3)
    assert [t["id"] for t in tasks] == ["m3-%02d" % n for n in range(1, 27)] + ["r3-%02d" % n for n in range(1, 27)] \
        + ["w3-%02d" % n for n in range(1, 25)]
    seen = set()
    for t in tasks:
        first, second = learn_aid.school_hint_texts(primary, t)
        assert second == t["hint"] == HINTS_3[t["id"]] and second not in generic and second != first, t["id"]
        assert primary.hint_for(t) == t["hint"], t["id"]                       # подсказка после первой ошибки — своя
        assert not primary.hint_leaks(second, t) and not learn_aid.leaks(second, t["accept"]), t["id"]
        seen.add(second)
    assert len(seen) == 76                                                # подсказки свои, а не одна на всех


def test_hint_leaks_treats_a_lone_letter_as_the_answer():
    """В 3 классе восемь заданий с ответом из одной буквы: союз «и» или предлог «в» в подсказке — утечка."""
    for tid in ("r3-10", "r3-13", "r3-19", "r3-20", "r3-21", "r3-22"):
        letter = primary.BY_ID[tid]
        assert letter["accept"] == ["и"]
        assert primary.hint_leaks("посмотри и вспомни", letter) and primary.hint_leaks("пиши «и»", letter)
        assert not primary.hint_leaks("правило жи-ши", letter) and not primary.hint_leaks("машина", letter)
    for tid, leak in (("r3-11", "подумай о корне"), ("r3-12", "травы, а не травы"), ("r3-03", "вопрос к слову"),
                      ("r3-15", "буква б"), ("r3-17", "слово с пропуском"), ("r3-18", "в корне"),
                      ("r3-25", "пишем ъ"), ("r3-26", "пишем ь")):
        task = primary.BY_ID[tid]
        assert len(task["accept"][0]) == 1 and primary.hint_leaks(leak, task), (tid, leak)


def test_grade3_task_page_gives_own_second_hint_and_theory_link(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "th3hint", grade=3)
    task = primary.BY_ID["r3-21"]
    url = "/u2/p/russian/%s" % task["id"]
    csrf = _csrf(client.get("/u2/today").text)
    first, full = learn_aid.school_hint_texts(primary, task)
    page = client.get(url).text
    assert first not in page and full not in page                           # до подсказки текст не виден
    one = client.post(url + "/hint", data={"csrf": csrf}).text
    assert first in one and full not in one
    two = client.post(url + "/hint", data={"csrf": csrf}).text
    assert first in two and full in two and full == HINTS_3["r3-21"]
    wrong = client.post(url, data={"csrf": csrf, "answer": "ошибка"}).text
    assert "Почти!" in wrong and 'class="u2-btn ghost jr-try-theory" href="/u2/learn/jr-rus-3/5"' in wrong


# ------------------------------------------------------------------ 5. остальные классы не изменились
def test_grade4_and_junior_grades_are_untouched():
    assert primary.topic_keys(4, "math") == {"Умножение и деление": 1, "Многозначные числа": 2, "Доли": 3, "Задачи": 4,
                                             "Единицы измерения": 5, "Периметр и площадь": 6}
    assert primary.topic_keys(4, "world") == {"Солнечная система": 1, "Россия": 2, "Природные зоны": 3, "Карта": 4,
                                              "Человек": 5, "Полезные ископаемые": 6}
    assert len(primary.topic_keys(4, "russian")) == 12 and primary.topic_keys(4, "russian")["Синтаксис"] == 12
    assert primary.exam_id_of(4, "math") == "jr-math-4" and primary.exam_id_of(4, "reading") is None
    for slug in ("math", "rus", "world"):
        eid = "jr-%s-4" % slug
        assert all(theory.get(eid, key) for key in theory.keys_for(eid))
        assert not [it for it in theory.all_items().values() if it["exam_id"] == eid and "3 класс" in it["source"]]
    # счёт «Верно N из M» и пробел входной проверки — как раньше: у 3 класса только статика, без входных проверок
    assert primary.COUNT_GEN_GRADES == (4,) and primary.GAP_FIRST_GRADES == (3,)
    assert primary._totals(3, "math", {"m3-01", "gen-mul-6-7"})[0] == 1
    # 5–8 классы — теория младшего пути, как раньше
    assert primary.exam_id_of(5, "math") is None and not primary.theory_key_exists("jr-math-5", 1)
    assert junior.exam_id_of(5, "math") == "jr-math-5" and junior.theory_key_exists("jr-math-5", 1)
    item = theory.get("jr-math-5", 1)
    assert item and theory.valid_for_exam(item) and not item["exam_id"].endswith(("-3", "-4"))
    junior_items = [it for it in theory.all_items().values()
                    if it["exam_id"].startswith("jr-") and it["exam_id"][-1] not in "34"]
    assert all(theory.valid_for_exam(it) for it in junior_items)
    assert not [it for it in theory.all_items().values() if it["exam_id"][-1] == "3" and it["status"] != "verified"]
