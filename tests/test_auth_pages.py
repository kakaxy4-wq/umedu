"""1.6.6: вход для учеников и родителей, сброс пароля ребёнка родителем, /about, /terms, мета-описания, sitemap."""
import re

from app import config
from test_app import _fam_csrf, _parent_token, add_student, client, login_as, sid_of  # noqa: F401


def _umedu(monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)


def _parent_with_child(client, login="anya", parent="mama"):
    add_student(client, "Аня", login)
    sid = sid_of(login)
    tok = _parent_token(client, sid)
    client.cookies.clear()
    r = client.post("/parent/%s/account" % tok, data={"name": "Мама", "login": parent, "password": "dlinnyi-parol",
                                                      "consent": "1"}, follow_redirects=False)
    assert r.status_code == 303
    return sid


def test_login_page_has_role_switch_forgot_and_no_codemirror(client, monkeypatch):
    _umedu(monkeypatch)
    client.cookies.clear()
    html = client.get("/login").text
    assert 'class="auth-tabs"' in html and "Я ученик" in html and "Я родитель" in html and 'href="/family/login"' in html
    assert 'href="/forgot"' in html
    assert "codemirror" not in html.lower() and "runner.js" in html      # редактор не грузим, остальное как было
    fam = client.get("/family/login").text
    assert 'aria-current="page"' in fam and "codemirror" not in fam.lower() and "/forgot?who=parent" in fam
    # порядок в DOM: вкладки, логин, пароль, «Забыли пароль?», «Войти»
    pos = [html.index(x) for x in ('auth-tabs', 'name="username"', 'name="password"', 'href="/forgot"', '>Войти<')]
    assert pos == sorted(pos)


def test_parent_login_on_student_form_works_and_wrong_answers_do_not_leak(client, monkeypatch):
    _umedu(monkeypatch)
    _parent_with_child(client)
    client.cookies.clear()
    r = client.post("/login", data={"username": "mama", "password": "dlinnyi-parol"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/family"
    assert "Аня" in client.get("/family").text
    # неверные данные: один и тот же ответ для существующего родителя, ученика и несуществующего логина
    msgs = set()
    for name in ("mama", "anya", "nobody-here"):
        client.cookies.clear()
        r = client.post("/login", data={"username": name, "password": "wrong-wrong"})
        assert r.status_code == 200
        msgs.add(re.search(r'class="alert bad"[^>]*>([^<]+)<', r.text).group(1))
    assert len(msgs) == 1 and "Неверный логин или пароль" in msgs.pop()


def test_student_login_on_parent_form_works(client, monkeypatch):
    _umedu(monkeypatch)
    pw = add_student(client, "Боря", "borya")
    client.cookies.clear()
    r = client.post("/family/login", data={"username": "borya", "password": pw}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] != "/family"
    client.cookies.clear()
    r = client.post("/family/login", data={"username": "borya", "password": "wrong-wrong"})
    assert "Неверный логин или пароль" in r.text


def test_parent_resets_child_password(client, monkeypatch):
    _umedu(monkeypatch)
    pw = add_student(client, "Аня", "anya")
    sid = sid_of("anya")
    tok = _parent_token(client, sid)
    client.cookies.clear()
    client.post("/parent/%s/account" % tok, data={"name": "Мама", "login": "mama", "password": "dlinnyi-parol", "consent": "1"})
    page = client.get("/family/child/%d" % sid).text
    assert "Пароль ребёнка" in page
    csrf = _fam_csrf(page)
    # без токена нельзя, короткий пароль не принимается, старый пароль остаётся
    assert client.post("/family/child/%d/password" % sid, data={"password": "novyi-parol", "csrf": "bad"}).status_code == 403
    r = client.post("/family/child/%d/password" % sid, data={"password": "abc", "csrf": csrf}, follow_redirects=True)
    assert "не короче 6" in r.text
    r = client.post("/family/child/%d/password" % sid, data={"password": "novyi-parol", "csrf": csrf}, follow_redirects=True)
    assert "Пароль изменён" in r.text and "novyi-parol" not in r.text
    c2 = client  # ребёнок входит только с новым паролем
    c2.cookies.clear()
    assert c2.post("/login", data={"username": "anya", "password": pw}).status_code == 200
    assert c2.post("/login", data={"username": "anya", "password": "novyi-parol"}, follow_redirects=False).status_code == 303


def test_parent_cannot_reset_someone_elses_child(client, monkeypatch):
    _umedu(monkeypatch)
    sid = _parent_with_child(client)
    other = add_student(client, "Вася", "vasya")
    other_sid = sid_of("vasya")
    client.cookies.clear()
    client.post("/family/login", data={"username": "mama", "password": "dlinnyi-parol"})
    csrf = _fam_csrf(client.get("/family/child/%d" % sid).text)
    assert client.post("/family/child/%d/password" % other_sid, data={"password": "hacked-pass", "csrf": csrf}).status_code == 404
    client.cookies.clear()
    assert client.post("/login", data={"username": "vasya", "password": other}, follow_redirects=False).status_code == 303


def test_about_terms_forgot_pages_and_descriptions(client, monkeypatch):
    _umedu(monkeypatch)
    client.cookies.clear()
    for path in ("/about", "/terms", "/forgot", "/forgot?who=parent"):
        r = client.get(path)
        assert r.status_code == 200 and '<meta name="description"' in r.text, path
        assert "codemirror" not in r.text.lower()
    terms, about = client.get("/terms").text, client.get("/about").text
    assert "будет указан после оформления" in terms and "будет указан после оформления" in about
    assert "ИНН" not in re.sub(r"<!--.*?-->", "", terms + about, flags=re.S)   # выдуманных реквизитов нет
    for path in ("/login", "/privacy", "/join"):
        monkeypatch.setattr(config, "SIGNUP", True)
        monkeypatch.setattr(config, "OPEN_SIGNUP", True)
        assert '<meta name="description"' in client.get(path).text, path
    assert 'href="/about"' in client.get("/login").text and 'href="/terms"' in client.get("/login").text
    assert len({re.search(r'name="description" content="([^"]+)"', client.get(p).text).group(1)
                for p in ("/login", "/privacy", "/join", "/about", "/terms")}) == 5


def test_sitemap_matches_robots(client, monkeypatch):
    _umedu(monkeypatch)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    locs = re.findall(r"<loc>https?://[^/]+(/[^<]*)</loc>", client.get("/sitemap.xml").text)
    disallowed = [l.split(":", 1)[1].strip() for l in client.get("/robots.txt").text.splitlines() if l.startswith("Disallow:")]
    assert "/about" in locs and "/terms" in locs
    assert not [p for p in locs if any(p.startswith(d) for d in disallowed if d != "/")]


def test_me_how_to_matches_day_plan(monkeypatch):
    """«Как заниматься» называет те же предметы, что план дня; у 4 класса нет обещания про «Разобраться»."""
    from app import junior, u2_web
    _umedu(monkeypatch)
    line8 = u2_web._how_line({"grade": 8})
    for subj in junior.subjects_for(8):
        assert subj["title"].lower() in line8.lower(), subj["title"]
    assert "Разобраться" in line8
    line4 = u2_web._how_line({"grade": 4})
    assert "Разобраться" not in line4 and "литературное чтение" in line4.lower()
