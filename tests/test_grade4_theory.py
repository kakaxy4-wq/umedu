"""4 класс: «Разобраться» и теория тем (тот же механизм, что у 5–8), счёт «Верно N из M» с заданиями
генератора, своя вторая подсказка у каждого задания, разряды в многозначных числах генератора."""
import re

from test_app import client, login  # noqa: F401
from test_grade4 import _csrf, _student, _umedu

from app import learn_aid, primary, theory
from app.content import primary_gen


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


# ------------------------------------------------------------------ 1. теория и «Разобраться»
def test_every_grade4_topic_has_verified_theory_and_its_own_keys():
    for subject in ("math", "russian", "world"):
        eid = primary.exam_id_of(4, subject)
        keys = primary.topic_keys(4, subject)
        assert keys and theory.keys_for(eid) == set(keys.values()), subject
        for topic, key in keys.items():
            item = theory.get(eid, key)
            assert item and item["topic"] == topic and theory.valid_for_exam(item), (subject, topic)
        # задания генератора темы ведут к той же теории, что и статика
        for kind in primary_gen.KINDS_BY_SUBJECT[(4, subject)] if (4, subject) in primary_gen.KINDS_BY_SUBJECT else ():
            task = primary_gen.make_random(4, subject, kinds=(kind,))
            assert task and primary.theory_url(task).startswith("/u2/learn/%s/" % eid), kind
    assert set(primary.topic_keys(4, "russian")) >= {"Словарные слова", "Спряжение глаголов", "Синтаксис"}
    assert primary.exam_id_of(4, "reading") is None
    # теория начальной школы — только у 3 и 4 классов, у каждого свои файлы (3 класс — tests/test_grade3_theory.py)
    assert primary.THEORY_GRADES == (3, 4) and primary.exam_id_of(5, "math") is None
    assert primary.exam_id_of(3, "math") == "jr-math-3" and "Порядок действий" not in primary.topic_keys(4, "math")
    assert not primary.theory_key_exists("jr-math-4", 99) and not primary.theory_key_exists("jr-math-x", 1)


def test_grade4_subject_page_learn_page_and_next_task(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    sid = _student(client, "th4page")
    page = client.get("/u2/p/math").text
    assert page.count('aria-label="Разобраться: ') == len(primary.topic_keys(4, "math"))
    learn = client.get("/u2/learn/jr-math-4/2")
    assert learn.status_code == 200
    assert "Многозначные числа" in learn.text and "Правило" in learn.text and "Типичные ошибки" in learn.text
    # «К задачам» ведёт на нерешённое задание этой же темы
    href = re.search(r'href="/u2/p/math/([^"]+)"', learn.text).group(1)
    assert primary.get_task(href)["topic"] == "Многозначные числа"
    from app.db import connect
    with connect() as conn:
        assert theory.state(conn, sid, "jr-math-4", 2)["seen"]
    assert "Разобраться ✓" in client.get("/u2/p/math").text
    assert "Теория прочитана" in client.get("/u2/p/math").text
    for bad in ("/u2/learn/jr-math-4/99", "/u2/learn/jr-math-5/1", "/u2/learn/jr-world-4/x", "/u2/learn/jr-read-4/1"):
        assert client.get(bad).status_code == 404, bad


def test_grade3_learn_pages_are_grade3_only(client, monkeypatch):  # noqa: F811
    """Теория 3 класса есть (1.6.32), но чужого класса она не открывает: третьекласснику — 404 на 4 класс."""
    _umedu(monkeypatch)
    _student(client, "th3page", grade=3)
    assert client.get("/u2/learn/jr-math-4/1").status_code == 404
    assert client.get("/u2/learn/jr-math-3/1").status_code == 200
    assert 'aria-label="Разобраться: ' in client.get("/u2/p/math").text


def test_two_wrong_in_a_row_offers_theory_static_and_generated(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "th4wrong")
    csrf = _csrf(client.get("/u2/today").text)
    gen = primary_gen.make_random(4, "russian", kinds=("conj",))
    for subject, tid in (("math", "m4-07"), ("world", "w4-03"), ("russian", gen["id"])):
        task = primary.get_task(tid)
        url = primary.theory_url(task)
        assert url
        first = client.post("/u2/p/%s/%s" % (subject, tid), data={"csrf": csrf, "answer": "ошибка"}).text
        assert "Две ошибки подряд" not in first and 'href="%s"' % url in first       # «Открыть теорию»
        second = client.post("/u2/p/%s/%s" % (subject, tid), data={"csrf": csrf, "answer": "ошибка"}).text
        assert "Две ошибки подряд" in second and 'href="%s"' % url in second, tid
        assert client.get(url).status_code == 200


def test_entry_gap_links_to_theory(client, monkeypatch):  # noqa: F811
    import json
    import html as _html
    _umedu(monkeypatch)
    _student(client, "th4entry")
    page = client.get("/u2/entry/russian/7").text
    hidden = {n: _html.unescape(re.search(r'name="%s" value="([^"]*)"' % n, page).group(1))
              for n in ("check", "items", "attempt")}
    items = json.loads(hidden["items"])
    data = {**hidden, "csrf": _csrf(page), **{"a%d" % i: "ошибка" for i in range(len(items))}}
    res = client.post("/u2/entry/russian/7", data=data).text
    topic = learn_aid.topics_of(primary, 4, "russian")[6]
    assert 'href="%s"' % primary.topic_theory_url(4, "russian", topic) in res and "Разобраться</a>" in res


# ------------------------------------------------------------------ 2. счёт с заданиями генератора
def test_counter_counts_generated_tasks_capped_by_topic():
    solved = {"m4-07", "gen-add6-45678-23005", "gen-sub4-9000-1234", "gen-mul22-12-34"}
    solved |= {"gen-frac-1-2-%d" % n for n in range(2, 40, 2)}          # много долей — не больше, чем в теме
    counts = primary._topic_counts(4, "math", solved)
    assert counts["Многозначные числа"] == (3, 4)
    assert counts["Умножение и деление"] == (1, 5)
    assert counts["Доли"] == (5, 5)            # в теме пять заданий: четыре прежних и картинка picture4-01
    # предел — размер темы: пока решённых долей меньше, счёт точный; рисунок считается обычным заданием
    shares = {"gen-frac-1-2-%d" % n for n in range(2, 6, 2)}
    assert primary._topic_counts(4, "math", shares)["Доли"] == (2, 5)
    assert primary._topic_counts(4, "math", shares | {"picture4-01"})["Доли"] == (3, 5)
    done, total = primary._totals(4, "math", solved)
    assert (done, total) == (sum(d for d, _ in counts.values()), len(primary.tasks_for(4, "math")))
    # 3 класс считает как раньше — только статику (задания новых форматов входят в неё)
    assert primary._totals(3, "math", {"m3-01", "gen-mul-6-7"})[0] == 1
    assert primary._totals(3, "math", {"match3-01"}) == (1, len(primary.tasks_for(3, "math")))
    # литературное чтение 4 класса — по-прежнему карточки банка
    assert primary._totals(4, "reading", {"gen-lchron-0"})[0] == 1


def test_counter_on_pages_moves_after_generated_answer(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _student(client, "th4count")
    csrf = _csrf(client.get("/u2/today").text)
    total = len(primary.tasks_for(4, "math"))
    assert "Верно 0 из %d" % total in _text(client.get("/u2/p/math").text)
    task = primary_gen.task_by_id("gen-add6-45678-23005")
    client.post("/u2/p/math/%s" % task["id"], data={"csrf": csrf, "answer": "68 683"})
    assert "Верно 1 из %d" % total in _text(client.get("/u2/p/math").text)
    assert "1 из %d" % total in _text(client.get("/u2/subjects").text)
    # задание нового формата — обычное задание темы: решённая картинка двигает счёт темы, предмета и «Уроков»
    picture = primary.get_task("picture4-01")
    client.post("/u2/p/math/%s" % picture["id"], data={"csrf": csrf, "answer": picture["accept"][0]})
    page = client.get("/u2/p/math")
    assert "Верно 2 из %d" % total in _text(page.text)
    assert "2 из %d" % total in _text(client.get("/u2/subjects").text)
    shares = next(g for g in page.context["view"]["groups"] if g["topic"] == picture["topic"])
    assert (shares["done"], shares["total"]) == (1, 5)
    assert next(t for t in shares["tasks"] if t["id"] == picture["id"])["done"]


# ------------------------------------------------------------------ 3. вторая подсказка
def test_grade4_static_tasks_have_own_second_hint_without_answer():
    generic = {primary._HINT_NUM, primary._HINT_CHOICE, primary._HINT_LETTER, primary._HINT_TEXT}
    seen = set()
    for t in primary.tasks_for(4):
        if t["subject"] == "reading":
            continue
        first, second = learn_aid.school_hint_texts(primary, t)
        assert second == t["hint"] and second not in generic and second != first, t["id"]
        assert not primary.hint_leaks(second, t) and not learn_aid.leaks(second, t["accept"]), t["id"]
        seen.add(second)
    assert len(seen) >= 70                                       # подсказки свои, а не одна на всех


def test_hint_leaks_checks_whole_words_and_letters():
    t = {"accept": ["и"], "choices": []}
    assert primary.hint_leaks("пиши и", t) and primary.hint_leaks("буква «и»", t)
    assert not primary.hint_leaks("правило жи-ши", t)
    assert primary.hint_leaks("ответ 68 683", {"accept": ["68683"], "choices": []})
    assert not primary.hint_leaks("Самые большие — гиганты", {"accept": ["Юпитер"], "choices": []})


# ------------------------------------------------------------------ 4. разряды в многозначных числах
def test_generated_multidigit_numbers_are_grouped_like_static():
    nb = "\u00a0"
    t = primary_gen.task_by_id("gen-add6-45678-23005")
    assert t["prompt"] == "Сколько будет 45%s678 + 23%s005? Напиши число." % (nb, nb)
    assert "= 68%s683" % nb in t["explain"] and t["accept"] == ["68683"]
    t = primary_gen.task_by_id("gen-sub6-100000-10001")
    assert "100%s000 − 10%s001" % (nb, nb) in t["prompt"] and "89%s999" % nb in t["explain"]
    # четырёхзначные — слитно, как «7000 − 458» в статике
    assert primary_gen.task_by_id("gen-add4-1234-2345")["prompt"] == "Сколько будет 1234 + 2345? Напиши число."
    for kind in ("add6", "sub6"):
        for _ in range(30):
            t = primary_gen.make_random(4, "math", kinds=(kind,))
            assert not re.search(r"\d{5}", t["prompt"] + t["explain"]), t["id"]
            assert primary.check(t, t["accept"][0])
            grouped = "{:,}".format(int(t["accept"][0])).replace(",", " ")
            assert primary.check(t, grouped) and primary.check(t, grouped.replace(" ", nb))
            assert primary.hint_leaks(t["explain"], t)


def test_numeric_check_accepts_spaces_only_between_digits():
    t = primary.get_task("m4-07")
    assert primary.check(t, "68 683") and primary.check(t, "68683")
    assert not primary.check(t, "68 68") and not primary.check(t, "68 683 1") and not primary.check(t, "")
    word = primary.get_task("w4-03")
    assert primary.check(word, "Земля") and not primary.check(word, "Зем ля")
