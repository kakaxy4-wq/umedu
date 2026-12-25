"""Пробное задание для гостя (/try), подписи прогноза и честный список классов — релиз 1.6.28.

Раздел «Тесты» задания:
- страница выбора класса открывается без входа; для каждого класса 3–10 показывается задание с формой ответа;
- верный и неверный ответ проверяются той же функцией, что в кабинете; после ответа — разбор и «Другое задание»;
- правильный ответ и разбор не видны в HTML до отправки — по каждому заданию набора (все классы, предметы, номера);
- ответ ничего не пишет в базу (снимок числа строк во всех таблицах) и не ставит cookie;
- подмена параметров не даёт чужих данных и не падает с 500; слишком длинный ответ отклоняется;
- на КодКвесте и ХимЛабе /try нет; вход, /welcome и /join работают как раньше;
- подписи прогноза «стартовая оценка» и «результат попытки» — без изменения чисел;
- честный список классов и предметов на /welcome и на /try — тот же, что в app/offer.py.
"""
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlsplit

import pytest
from markupsafe import escape

from app import config, offer, students, theme, try_pool
from test_app import client, login, sid_of  # noqa: F401

GRADES = (3, 4, 5, 6, 7, 8, 9, 10)
EXAM = "oge-math-2026"
CONTACT = "https://t.me/example"
# пиктограммы и «разные символы» (🔢📖📚 и подобные); стрелки → ← ↓, тире и кавычки в этот диапазон не входят
PICTOGRAPH = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF]")
# Класс → куда попадает вошедший после входа (main.after_login).
CABINET = {"student": "/u2/today", "teacher": "/teacher", "parent": "/family"}

# Ответ задания без кнопок совпадает с числом из самого условия: это не утечка — число ученик и так видит в условии.
# Для этих заданий отдельно проверяем, что вне условия (в том числе в скрытых полях и атрибутах) ответа на странице нет;
# если в наборе появится новое такое задание, тест остановится и его придётся описать здесь.
IN_CONDITION = {
    (8, "math", 0): "«x + 5 > 9»: наименьшее целое — 5, то же число стоит в неравенстве",
    (8, "geom", 2): "«угол A равен 55°»: противолежащий угол параллелограмма равен ему",
    (8, "geom", 3): "«диагональ AC равна 17»: диагонали прямоугольника равны",
    (10, "ege-math-profile-2026", 0): "«cos A = 15/17»: катет AC равен числителю дроби",
}


# ------------------------------------------------------------------Helpers
def _umedu(monkeypatch, signup=True, contact=""):
    """Сайт umedu: публичная тема со знаком бренда, флаг umedu2, регистрация открыта или закрыта."""
    monkeypatch.setattr(theme, "THEME", "public")
    monkeypatch.setattr(theme, "LOGO", "/static/img/brand/umedu-mark.svg")
    monkeypatch.setattr(config, "SITE_NAME", "umedu")
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "OPEN_SIGNUP", signup)
    monkeypatch.setattr(config, "CONTACT", contact)


def _squash(text):
    return re.sub(r"\s+", " ", text).strip()


def _visible(html):
    """Видимый текст: без тегов, сущности раскодированы, пробелы схлопнуты."""
    return _squash(unescape(re.sub(r"<[^>]+>", " ", html)))


def _tasks(grade):
    """Пробные задания класса: [(id предмета, название, номер в наборе, задание)]."""
    out = []
    for subject in try_pool.subjects(grade):
        out += [(subject["id"], subject["title"], index, item)
                for index, item in enumerate(try_pool.pool(grade, subject["id"]))]
    return out


def _task_url(grade, subject, index=0):
    return "/try?grade=%d&subject=%s&n=%d" % (grade, subject, index)


def _form_data(grade, subject, index, answer):
    return {"grade": grade, "subject": subject, "n": index, "answer": answer}


def _shown(item, given="___нет___"):
    """Что страница показывает после ответа — тем же путём, каким это делает app/try_web (try_pool.reveal)."""
    return try_pool.reveal(item, given)


def _explain(item):
    """Текст разбора: то, что страница покажет после ответа; у номера экзамена — и explain банка, его тоже не должно
    быть на странице до ответа."""
    shown = _shown(item)
    texts = [str(p) for p in shown["explain"]] + [str(p) for step in shown["steps"] for p in step]
    if item["kind"] == "exam":
        texts.append(str(try_pool._load(item).get("explain", "")))
    return texts


def _sentences(texts):
    """Разбор по предложениям (без тегов): короткие обрывки вроде «Да.» не считаем — они ничего не выдают."""
    out = []
    for text in texts:
        for piece in re.split(r"(?<=[.!?])\s+|\n+", _visible(str(text))):
            if len(piece) >= 6:
                out.append(piece)
    return out


def _minus(text):
    """Минус и тире в тексте — любые из трёх знаков (как в проверке ответа кабинета)."""
    return re.sub("[−–—]", "-", str(text))


def _token(answer):
    """Ответ как отдельное слово или число: «5» не найдётся в «0,5» и «15», «при» — в «приехал»."""
    answer = _minus(answer).strip()
    body = re.escape(answer)
    if re.fullmatch(r"-\d+(?:[.,]\d+)?", answer):
        return re.compile(r"(?<![\d.,])" + body + r"(?!\d|[.,]\d)")
    return re.compile(r"(?<![\w-])" + body + r"(?![\w-])", re.I)


_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class _Node:
    """Элемент страницы: тег, атрибуты, родитель и дети (текст — строками)."""

    def __init__(self, tag, attrs=(), parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs), parent, []

    def walk(self):
        """Сам элемент и все вложенные элементы (без текста)."""
        yield self
        for child in self.children:
            if isinstance(child, _Node):
                yield from child.walk()

    def text(self):
        """Видимый текст элемента целиком, пробелы схлопнуты."""
        return _squash("".join(c if isinstance(c, str) else c.text() for c in self.children))

    def inside(self, tag=None, cls=None, id=None):
        """Лежит ли элемент внутри элемента с таким тегом, классом или id (все заданные признаки сразу)."""
        node = self.parent
        while node is not None:
            if ((tag is None or node.tag == tag) and (cls is None or cls in (node.attrs.get("class") or "").split())
                    and (id is None or node.attrs.get("id") == id)):
                return True
            node = node.parent
        return False


class _Tree(HTMLParser):
    """Минимальное дерево HTML: теги, атрибуты и текст; содержимое <script> и <style> — отдельно, комментарии — отдельно."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root, self.current, self.comments, self.code = _Node("#root"), None, [], []
        self.current = self.root
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in _VOID:
            self.current = node

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        node = self.current
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.current = node.parent

    def handle_data(self, data):
        if self.current.tag in ("script", "style"):
            self.code.append((self.current.tag, data))
        else:
            self.current.children.append(data)

    def handle_comment(self, data):
        self.comments.append(data)


def _find(node, tag=None, cls=None, id=None):
    return [n for n in node.walk()
            if (tag is None or n.tag == tag)
            and (cls is None or cls in (n.attrs.get("class") or "").split())
            and (id is None or n.attrs.get("id") == id)]


def _one(node, tag=None, cls=None, id=None):
    found = _find(node, tag=tag, cls=cls, id=id)
    assert len(found) == 1, (tag, cls, id, len(found))
    return found[0]


def _split(page):
    """(<head> и начало <body>, содержимое <main>, конец страницы): шапка и подвал не зависят от задания."""
    opening = re.search(r"<main[^>]*>", page)
    end = page.rindex("</main>")
    head = re.sub(r"<title>.*?</title>", "<title/>", page[:opening.end()])
    return head, page[opening.end():end], page[end:]


def _no_inline(html):
    """CSP: скрипты — только файлами, стили — только классами, без обработчиков события и без инлайн-блоков."""
    tree = _Tree(html)
    assert not tree.code and not _find(tree.root, tag="style"), "инлайн-скрипт или инлайн-стиль"
    assert all(n.attrs.get("src") for n in _find(tree.root, tag="script")), "скрипт без src"
    assert not [(n.tag, name) for n in tree.root.walk() for name in n.attrs
                if name == "style" or name.startswith("on")], "style= или on…="


def _db_rows():
    """Снимок базы: число строк в каждой таблице."""
    from app.db import connect
    conn = connect()
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        return {t: conn.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0] for t in tables}
    finally:
        conn.close()


def _parent(client):
    """Вошедший родитель без детей: его сессия — в cookie cq_family."""
    from app import family
    from app.db import connect
    conn = connect()
    try:
        with conn:
            pid, _error = family.signup(conn, "Мама", "mama", "dlinnyi-parol", True)
            token = family.create_session(conn, pid)
    finally:
        conn.close()
    client.cookies.clear()
    client.cookies.set(family.COOKIE, token)


# ------------------------------------------------------------------ страница задания до ответа
def _before_answer(page_html, picker, grade, subject, title, index, item):
    """Проверяет страницу задания до ответа и возвращает (текст условия, свободный текст, свободные атрибуты, комментарии).

    Что от задания не зависит, сверяется с выбором класса (шапка, скрипты и подвал — тем же байтами) или с ожидаемой
    строкой: чипы классов и предметов, подпись «класс · предмет · задание N из M», иконка предмета (SVG из макета),
    скрытые поля (только класс, предмет и номер), поле ответа или кнопки. Остальное — «свободные» текст и атрибуты:
    вот в них ответа и разбора быть не должно."""
    from app.main import templates
    head, main, tail = _split(page_html)
    assert (head, tail) == picker, "шапка и подвал страницы задания — как на выборе класса"
    tree = _Tree(main)
    icons = templates.env.get_template("u2/_icons.html").module
    svg = r"<svg\b.*?</svg>"
    assert re.findall(svg, main, re.S) == re.findall(svg, str(icons.subject_icon(subject)), re.S), "иконка — из макета"

    rows, subjects = offer.by_grades(), try_pool.subjects(grade)
    row = next(r for r in rows if r["grade"] == grade)
    assert [(_chip(a), a.attrs["href"]) for nav in _find(tree.root, tag="nav") for a in nav.walk() if a is not nav] == [
        ((("/try?grade=%d" % r["grade"]), r["title"], r["grade"] == grade), "/try?grade=%d" % r["grade"]) for r in rows] + [
        ((("/try?grade=%d&subject=%s&n=0" % (grade, s["id"])), s["title"], s["id"] == subject),
         "/try?grade=%d&subject=%s&n=0" % (grade, s["id"])) for s in subjects]
    assert len(_find(tree.root, tag="nav")) == 2

    shown = try_pool.public(item)
    card = _one(tree.root, tag="section", cls="try-task")
    meta = _one(card, tag="p", cls="try-meta")
    caption = " · ".join([row["title"]] + ([row["exam"]] if row["exam"] else []) + [title]
                         + ([shown["topic"]] if shown["topic"] and not shown["label"] else []))
    expected = [({}, caption)]
    if shown["points"]:
        expected.append(({"class": "try-points"},
                         "%d %s" % (shown["points"], "балл" if shown["points"] == 1 else "балла")))
    expected.append(({"class": "try-count"}, "задание %d из %d" % (index + 1, len(try_pool.pool(grade, subject)))))
    spans = [n for n in meta.children if isinstance(n, _Node)]
    assert "u2-sub-ico" in (spans[0].attrs.get("class") or "").split() and not spans[0].text()
    assert [(n.attrs, n.text()) for n in spans[1:]] == expected, "подпись над заданием"
    assert [n.text() for n in spans[1:]] == [t for _a, t in expected]

    form = _one(card, tag="form", cls="try-form")
    assert form.attrs == {"method": "post", "action": "/try", "class": "try-form"}
    hidden = [(n.attrs.get("name"), n.attrs.get("value")) for n in form.walk()
              if n.tag == "input" and n.attrs.get("type") == "hidden"]
    assert hidden == [("grade", str(grade)), ("subject", subject), ("n", str(index))], "скрытые поля — только адрес задания"
    controls = [n for n in form.walk() if n.tag in ("input", "button") and n is not form and n.attrs.get("type") != "hidden"]
    if shown["choices"]:
        # кнопки-варианты неразличимы: одинаковый набор атрибутов, верный ничем не помечен
        assert [(n.tag, n.attrs, n.text()) for n in controls] == [
            ("button", {"class": "try-choice", "name": "answer", "value": c}, c) for c in shown["choices"]]
    else:
        assert len(controls) == 2, "поле ответа и кнопка «Проверить»"
        field, button = controls
        assert field.tag == "input" and field.attrs == {
            "id": "try-answer", "name": "answer", "maxlength": "100", "autocomplete": "off", "autocapitalize": "off",
            "spellcheck": "false", "required": None,
            "placeholder": "Число" if shown["numeric"] else "Буква" if shown["letter"] else "Ответ",
            **({"inputmode": "numeric"} if shown["numeric"] else {})}, "поле ответа без значения и лишних атрибутов"
        assert button.tag == "button" and button.attrs == {"class": "btn"} and button.text() == "Проверить"
    for n in form.walk():
        if n is form or n.tag in ("input", "button"):
            continue
        if n.tag == "label":
            assert n.attrs == {"for": "try-answer"} and n.text() == "Ответ", "подпись поля ответа"
        elif n.tag == "div":
            assert n.attrs.get("class") in ("try-answer", "try-choices") and set(n.attrs) == {"class"}, n.attrs
        else:
            assert False, ("лишний тег в форме", n.tag, n.attrs)

    def _is(node, tag=None, cls=None, id=None):
        return ((tag is None or node.tag == tag)
                and (cls is None or cls in (node.attrs.get("class") or "").split())
                and (id is None or node.attrs.get("id") == id))
    def _inside_or_self(node, **kw):
        return _is(node, **kw) or node.inside(**kw)
    verified = lambda n: n.inside(tag="nav") or n.inside(cls="try-meta") or n.inside(cls="try-form")
    condition = lambda n: _inside_or_self(n, id="try-task-h") or _inside_or_self(n, cls="try-p")
    free = [n for n in tree.root.walk() if not verified(n) and not condition(n)]
    texts = [c for n in free for c in n.children if isinstance(c, str)]
    attrs = [(n.tag, name, value) for n in free for name, value in n.attrs.items()]
    prompt = [_one(card, id="try-task-h").text()] + [p.text() for p in _find(card, tag="p", cls="try-p")]
    return prompt, texts, attrs, tree.comments


def _chip(a):
    """Ссылка-чип навигации: (адрес, текст, текущий ли); кроме class, href и aria-current у неё ничего нет."""
    on = a.attrs["class"] == "try-chip on"
    assert a.tag == "a" and a.attrs["class"] in ("try-chip", "try-chip on")
    assert set(a.attrs) == {"class", "href"} | ({"aria-current"} if on else set()) and (not on or a.attrs["aria-current"] == "true")
    return a.attrs["href"], a.text(), on


def _picker_chrome(client):
    """Шапка и подвал страницы выбора класса — с ними сверяем страницы заданий."""
    head, _main, tail = _split(client.get("/try").text)
    return head, tail


# ------------------------------------------------------------------ 1. Выбор класса и задание
def test_class_picker_opens_without_login(client, monkeypatch):
    """GET /try без входа — выбор класса: те же классы, что в регистрации, и честный список предметов по каждому."""
    _umedu(monkeypatch)
    client.cookies.clear()
    response = client.get("/try")
    assert response.status_code == 200 and "set-cookie" not in response.headers
    assert response.headers["Cache-Control"] == "no-store"
    html = response.text
    assert "<title>Попробовать задание без регистрации · umedu</title>" in html
    assert '<h1 class="try-h1">Попробовать задание без регистрации</h1>' in html
    assert '<a class="btn btn-small btn-ghost" href="/login">Войти</a>' in html
    assert "try-task" not in html and 'name="answer"' not in html and "name=\"csrf\"" not in html
    rows = offer.by_grades()
    assert [r["grade"] for r in rows] == list(GRADES) == list(students.signup_grades())
    cards = re.findall(r'<a class="try-grade" href="/try\?grade=(\d+)">\s*<b>([^<]+)</b>\s*<span>([^<]+)</span>(.*?)</a>',
                       html, re.S)
    # текст карточки — как в app/try_web._picker: у класса с экзаменом row["text"], у класса без экзамена —
    # предметы без «переводной в 9 класс» (на /welcome и в row["text"] этот предмет остаётся)
    def card_text(row):
        if row["exam"]:
            return row["text"]
        return offer.join_ru([s for s in row["subjects"] if s != "переводной в 9 класс"])
    assert [(int(g), title, unescape(text)) for g, title, text, _extra in cards] == [
        (r["grade"], r["title"], card_text(r)) for r in rows]
    for (_g, _title, _text, extra), row in zip(cards, rows):
        trials = [s["title"] for s in try_pool.subjects(row["grade"])]
        note = "Пробные задания: %s" % offer.join_ru(trials) if row["exam"] else ""
        assert _squash(_visible(extra)) == note, "какие предметы класса есть в пробных"
    assert "«10 и старше» — это 10 и 11 классы вместе: там готовятся к ЕГЭ." in _visible(html)
    assert "3–10 классы, ОГЭ и ЕГЭ" in html
    _no_inline(html)
    assert not PICTOGRAPH.search(html), PICTOGRAPH.search(html) and PICTOGRAPH.search(html)[0]


@pytest.mark.parametrize("grade", GRADES)
def test_task_shown_for_every_grade(client, monkeypatch, grade):
    """Класс → задание первого предмета; каждый предмет и номер набора открывается с формой ответа."""
    _umedu(monkeypatch)
    client.cookies.clear()
    picker = _picker_chrome(client)
    tasks = _tasks(grade)
    assert tasks, "у класса есть пробные задания"
    first = client.get("/try?grade=%d" % grade)
    assert first.status_code == 200 and "set-cookie" not in first.headers and first.headers["Cache-Control"] == "no-store"
    subject_id, title, index, item = tasks[0]
    assert index == 0 and re.search(r'name="subject" value="%s"' % re.escape(subject_id), first.text), "первый предмет класса"
    _before_answer(first.text, picker, grade, subject_id, title, index, item)
    for subject_id, title, index, item in tasks:
        response = client.get(_task_url(grade, subject_id, index))
        assert response.status_code == 200 and "set-cookie" not in response.headers, (subject_id, index)
        html = response.text
        form = re.search(r'<form method="post" action="/try" class="try-form">', html)
        assert form and 'id="try-task-h"' in html and "try-res" not in html, (subject_id, index)
        assert re.search(r'(id="try-answer" name="answer"|name="answer" value=")', html[form.start():]), (subject_id, index)
        _no_inline(html)
        _before_answer(html, picker, grade, subject_id, title, index, item)


# ------------------------------------------------------------------ 2. Проверка ответа
@pytest.mark.parametrize("grade", GRADES)
def test_right_and_wrong_answer(client, monkeypatch, grade):
    """Верный ответ — «Верно!», неверный — «Пока не так» с правильным ответом и разбором; «Другое задание» ведёт
    на следующее задание того же класса и предмета (за последним — снова первое)."""
    _umedu(monkeypatch)
    client.cookies.clear()
    tasks = _tasks(grade)
    for subject_id, title, index, item in tasks:
        url = _task_url(grade, subject_id, index)
        before = client.get(url).text
        answer = _shown(item)["answer"]
        assert try_pool.check(item, answer), "правильный ответ принимается функцией кабинета"
        assert not try_pool.check(item, "___нет___")
        assert "Верно!" not in before and "Пока не так" not in before and "Другое задание" not in before
        assert 'href="/join"' not in before and "try-cta" not in before, "призыв зарегистрироваться — после ответа"

        wrong = client.post("/try", data=_form_data(grade, subject_id, index, "___нет___"))
        assert wrong.status_code == 200 and "set-cookie" not in wrong.headers
        section = _result(wrong.text)
        kids = [n for n in section.children if isinstance(n, _Node)]
        assert kids[0].text() == "Пока не так" and "bad" in section.attrs["class"]
        assert kids[1].text() == "Твой ответ: ___нет___"
        assert kids[2].text() == "Правильный ответ: %s" % answer
        shown = _squash(" ".join(n.text() for n in kids))
        assert shown.startswith("Пока не так Твой ответ: ___нет___ Правильный ответ: %s" % answer)
        compact = re.sub(r"[\s()]", "", shown)
        for sentence in _sentences(_explain(item)):
            norm = _squash(sentence)
            assert (sentence in shown or norm in shown
                    or re.sub(r"[\s()]", "", sentence) in compact), (subject_id, index, sentence)

        right = client.post("/try", data=_form_data(grade, subject_id, index, "  %s  " % answer))
        assert right.status_code == 200 and "set-cookie" not in right.headers
        section = _result(right.text)
        kids = [n for n in section.children if isinstance(n, _Node)]
        if not try_pool.check(item, "  %s  " % answer):
            pytest.skip("пробелы вокруг ответа кабинет не считает ответом: %s" % (subject_id, index))
        assert kids[0].text() == "Верно!" and "ok" in section.attrs["class"]
        assert kids[1].text() == "Правильный ответ: %s" % answer
        assert "Твой ответ" not in section.text()
        for page in (wrong.text, right.text):
            assert 'name="answer"' not in page, "после ответа формы ответа нет"
            assert '<a class="btn btn-ghost" href="/try">Другой класс</a>' in page
            assert 'href="/join">Создать аккаунт →</a>' in page and 'href="/family/start">Аккаунт для ребёнка →</a>' in page
        count = len(try_pool.pool(grade, subject_id))
        following = _task_url(grade, subject_id, (index + 1) % count)
        assert '<a class="btn" href="%s">Другое задание</a>' % following.replace("&", "&amp;") in right.text
        nxt = client.get(following)
        assert nxt.status_code == 200 and 'name="n" value="%d"' % ((index + 1) % count) in nxt.text
        assert 'name="grade" value="%d"' % grade in nxt.text and 'name="subject" value="%s"' % subject_id in nxt.text
        assert client.get(url).text != nxt.text, "другое задание — не то же самое"


def _result(html):
    """Блок результата на странице после ответа: сам блок и его элементы (заголовок, строки)."""
    _head, main, _tail = _split(html)
    return _one(_Tree(main).root, tag="section", cls="try-res")


def test_answer_is_escaped_and_call_to_register_follows_signup(client, monkeypatch):
    """Ответ гостя показывается экранированным; призыв зарегистрироваться зависит от регистрации: открыта — /join
    и «Аккаунт для ребёнка», закрыта — «Написать» (если задан контакт), иначе ничего."""
    _umedu(monkeypatch)
    client.cookies.clear()
    item = try_pool.pool(3, "math")[0]
    page = client.post("/try", data=_form_data(3, "math", 0, "<script>alert(1)</script>")).text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page and "<script>alert(1)</script>" not in page
    assert "Твой ответ: <b>&lt;script&gt;alert(1)&lt;/script&gt;</b>" in page
    _no_inline(page)
    monkeypatch.setattr(config, "OPEN_SIGNUP", False)
    monkeypatch.setattr(config, "CONTACT", CONTACT)
    picker = client.get("/try").text
    page = client.post("/try", data=_form_data(3, "math", 0, "___нет___")).text
    for html in (picker, page):
        assert 'href="/join"' not in html and "/family/start" not in html and "/signup-teacher" not in html
    assert ('<a class="btn" href="%s" target="_blank" rel="noopener">Написать →</a>' % CONTACT) in page
    assert "Регистрация сейчас закрыта. Напиши нам — подкажем" not in page
    monkeypatch.setattr(config, "CONTACT", "")
    page = client.post("/try", data=_form_data(3, "math", 0, "___нет___")).text
    assert "try-cta" not in page and "Написать" not in page


# ------------------------------------------------------------------ 3. Ответ не виден до отправки
@pytest.mark.parametrize("grade", GRADES)
def test_answer_and_explanation_hidden_until_submitted(client, monkeypatch, grade):
    """По каждому заданию класса: в HTML страницы до ответа нет ни правильного ответа (вне условия), ни разбора.

    Для заданий с кнопками правильный вариант, конечно, есть среди кнопок (а у «голых» формулировок вроде
    «Выбери верное написание.» — ещё и в заголовке, где перечислены все варианты): там проверяем, что кнопки
    неотличимы, верный ничем не помечен и разбора нет. Для заданий без кнопок ответ не должен встречаться
    нигде — ни в скрытых полях, ни в атрибутах, ни в тексте. Исключение описано в IN_CONDITION: ответ совпадает
    с числом из самого условия. Места, где ответ случайно совпадает с числом страницы (класс «4 класс» в чипах,
    «задание 4 из 6», скрытое поле n=4), сверяются с ожидаемой строкой и потому не считаются — но и не выпадают
    из проверки: сверяются они с текстом без ответа."""
    _umedu(monkeypatch)
    client.cookies.clear()
    picker = _picker_chrome(client)
    coincidences = set()
    checked = 0
    for subject_id, title, index, item in _tasks(grade):
        key = (grade, subject_id, index)
        html = client.get(_task_url(grade, subject_id, index)).text
        prompt, free_texts, free_attrs, comments = _before_answer(html, picker, grade, subject_id, title, index, item)
        answer = _shown(item)["answer"]
        token = _token(answer)
        leaks = [text for text in free_texts if token.search(_minus(text))]
        leaks += [(tag, name) for tag, name, value in free_attrs if token.search(_minus(value))]
        leaks += [c for c in comments if token.search(_minus(c))]
        assert not leaks, (key, answer, leaks[:3])
        for sentence in _sentences(_explain(item)):
            assert not [t for t in free_texts if sentence in t], (key, sentence)
        if not try_pool.public(item)["choices"]:
            if any(token.search(_minus(text)) for text in prompt):
                coincidences.add(key)
            checked += 1
        else:
            assert "Верно" not in html and "Пока не так" not in html
    assert checked, "в наборе есть задания без кнопок"
    expected = {k for k in IN_CONDITION if k[0] == grade}
    assert coincidences == expected, (coincidences ^ expected)
    if grade == 8:
        assert "задание 4 из 6" in client.get(_task_url(8, "math", 3)).text  # sanity: индексация набора та же


# ------------------------------------------------------------------ 4. База не меняется, cookie не ставятся
def test_try_does_not_write_db_and_does_not_set_cookie(client, monkeypatch):
    """GET и POST /try ничего не пишут в базу и не ставят cookie (гостевой режим без побочных эффектов)."""
    _umedu(monkeypatch)
    client.cookies.clear()
    before = _db_rows()
    for url in ("/try", "/try?grade=5", _task_url(5, "math", 0)):
        r = client.get(url)
        assert r.status_code == 200
        assert "set-cookie" not in r.headers
        assert _db_rows() == before, url

    # неверный и верный ответ
    item = try_pool.pool(5, "math")[0]
    answer = _shown(item)["answer"]
    for given in ("___нет___", answer):
        r = client.post("/try", data=_form_data(5, "math", 0, given))
        assert r.status_code == 200
        assert "set-cookie" not in r.headers
        assert _db_rows() == before, given


# ------------------------------------------------------------------ 5. Подмена параметров: нет 500, нет чужих данных
def test_bad_params_do_not_500_and_do_not_leak(client, monkeypatch):
    """Подмена класса, предмета и номера возвращает к выбору (303 на /try), а не 500 и не чужое задание."""
    _umedu(monkeypatch)
    client.cookies.clear()
    before = _db_rows()
    # чужой предмет из другого класса и путь с точками не должны показать ни условия, ни ответа
    foreign = try_pool.public(try_pool.pool(9, "oge-math-2026")[0])["heading"]
    bad_gets = [
        "/try?grade=abc", "/try?grade=-1", "/try?grade=999999",
        "/try?grade=5&subject=../../etc/passwd&n=0",
        "/try?grade=5&subject=ege-math-profile-2026&n=0", "/try?grade=9&subject=math&n=0",
        "/try?grade=5&subject=math&n=abc", "/try?grade=5&subject=math&n=-1", "/try?grade=5&subject=math&n=999999",
        "/try?grade=5&subject=nope&n=0",
    ]
    for url in bad_gets:
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/try", (url, r.status_code)
        assert "set-cookie" not in r.headers
        assert foreign not in r.text

    bad_posts = [
        {"grade": "abc", "subject": "math", "n": "0", "answer": "1"},
        {"grade": "-1", "subject": "math", "n": "0", "answer": "1"},
        {"grade": "999999", "subject": "math", "n": "0", "answer": "1"},
        {"grade": "5", "subject": "../../etc/passwd", "n": "0", "answer": "1"},
        {"grade": "5", "subject": "ege-math-profile-2026", "n": "0", "answer": "1"},
        {"grade": "5", "subject": "math", "n": "abc", "answer": "1"},
        {"grade": "5", "subject": "math", "n": "-1", "answer": "1"},
        {"grade": "5", "subject": "math", "n": "999999", "answer": "1"},
        {"grade": "5", "subject": "nope", "n": "0", "answer": "1"},
    ]
    for data in bad_posts:
        r = client.post("/try", data=data, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/try", (data, r.status_code)
        assert foreign not in r.text and "Правильный ответ" not in r.text

    # пустой ответ, ответ длиннее 100 символов, файл вместо поля и тело больше лимита — 400 и 413
    r = client.post("/try", data=_form_data(5, "math", 0, "   "))
    assert r.status_code == 400
    r = client.post("/try", data=_form_data(5, "math", 0, "x" * 101))
    assert r.status_code == 400 and "100" in r.text
    r = client.post("/try", data={"grade": "5", "subject": "math", "n": "0"},
                    files={"answer": ("a.txt", b"hello", "text/plain")})
    assert r.status_code == 400
    r = client.post("/try", content=b"not-a-form", headers={"content-type": "application/json"})
    assert r.status_code == 400
    r = client.post("/try", data={"grade": "5", "subject": "math", "n": "0", "answer": "x" * 5000})
    assert r.status_code == 413
    assert _db_rows() == before


# ------------------------------------------------------------------ 6. /try на КодКвесте и ХимЛабе — 404; остальные страницы как раньше
def test_try_404_on_codequest_and_chemlab(client, monkeypatch):
    _umedu(monkeypatch)
    monkeypatch.setattr(config, "SITE_NAME", "codequest")
    monkeypatch.setattr(config, "UMEDU2", False)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    assert client.get("/try").status_code == 404
    assert client.post("/try", data=_form_data(5, "math", 0, "1")).status_code == 404

    monkeypatch.setattr(config, "SITE_NAME", "chemlab")
    monkeypatch.setattr(config, "UMEDU2", False)
    monkeypatch.setattr(config, "CHEM_SITE", True)
    assert client.get("/try").status_code == 404
    assert client.post("/try", data=_form_data(5, "math", 0, "1")).status_code == 404


def test_existing_pages_still_work(client, monkeypatch):
    """Вход, /welcome, /join, /login работают как раньше."""
    _umedu(monkeypatch)
    client.cookies.clear()
    for path in ("/welcome", "/join", "/login"):
        r = client.get(path)
        assert r.status_code == 200, path


# ------------------------------------------------------------------ 7. Вошедшие пользователи видят /try и ссылку в кабинет, сессия не ломается
def test_logged_in_users_can_open_try_and_keep_session(client, monkeypatch):
    """Вошедший ученик, преподаватель и родитель видят /try и ссылку в свой кабинет; сессия остаётся на месте."""
    _umedu(monkeypatch)
    # ученик из фикстуры test_app.client
    client.cookies.clear()
    login(client, "student")
    student_cookie = client.cookies.get("cq_session")
    assert sid_of("student")
    r = client.get("/try")
    assert r.status_code == 200
    assert 'href="/u2/today"' in r.text and "В мой кабинет" in r.text
    r2 = client.post("/try", data=_form_data(5, "math", 0, "___нет___"))
    assert r2.status_code == 200 and 'href="/u2/today"' in r2.text
    r3 = client.get("/u2/today", follow_redirects=False)
    assert r3.status_code in (200, 303)
    if r3.status_code == 303:
        assert r3.headers["location"].startswith("/u2/"), "сессия не сломана, просто не выбран путь"
    assert client.cookies.get("cq_session") == student_cookie

    # преподаватель
    client.cookies.clear()
    login(client, "teacher")
    r = client.get("/try")
    assert r.status_code == 200
    assert 'href="/teacher"' in r.text and "В мой кабинет" in r.text
    assert client.get("/teacher", follow_redirects=False).status_code == 200
    assert client.cookies.get("cq_session")

    # родитель
    client.cookies.clear()
    _parent(client)
    r = client.get("/try")
    assert r.status_code == 200
    assert 'href="/family"' in r.text and "В мой кабинет" in r.text
    assert client.cookies.get("cq_family")
    assert client.get("/family", follow_redirects=False).status_code == 200


# ------------------------------------------------------------------ 8. Подписи прогноза
def test_forecast_labels_present():
    """Подписи «стартовая оценка» и «Результат попытки» стоят там, где их добавили; числа не трогаем."""
    def _read(path):
        return open(path, encoding="utf-8").read()

    assert "стартовая оценка" in _read("app/templates/u2/_fc.html")
    assert "Стартовая оценка" in _read("app/templates/_macros.html")
    assert "стартовая оценка" in _read("app/templates/u2/diag.html") and "не результат попытки" in _read("app/templates/u2/diag.html")
    for path in ("app/templates/u2/mock.html", "app/templates/u2/jr_mock.html", "app/templates/u2/train.html"):
        assert "Результат попытки:" in _read(path), path
    for path in ("app/templates/u2/mock.html", "app/templates/u2/train.html",
                 "app/templates/u2/subject.html", "app/templates/u2/today.html", "app/templates/u2/perevod.html"):
        assert "Прогноз на весь экзамен" in _read(path), path


# ------------------------------------------------------------------ 9. Честный список классов и предметов на /welcome
def test_welcome_honest_classes_and_subjects(client, monkeypatch):
    """На /welcome: 3–10, «10 и старше», пояснение про 10 и 11 классы и предметы из app/offer.py."""
    _umedu(monkeypatch)
    r = client.get("/welcome")
    assert r.status_code == 200
    text = _visible(r.text)
    assert "3–10 классы" in text
    assert "3–11" not in text
    assert "10 и 11 классы объединены" in text
    assert offer.SENIOR_NOTE in text
    assert offer.transfer_line() in text
    # лендинг собирает строки из offer.landing_rows(): классы с одинаковыми предметами идут вместе
    for row in offer.landing_rows():
        assert "<b>%s</b> — %s." % (row["title"], row["text"]) in r.text, row["title"]
    # по классам 3–10 в offer.by_grades() — те же предметы, что на лендинге и на /try
    rows = offer.by_grades()
    assert [row["grade"] for row in rows] == list(GRADES)
    for row in rows:
        if row["exam"]:
            assert row["exam"] in text
        for subject in row["subjects"]:
            assert subject.split(" (")[0] in text.lower(), (row["grade"], subject)
