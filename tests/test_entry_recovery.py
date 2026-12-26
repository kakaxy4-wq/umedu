"""Точки входа на /welcome, страница-вопрос /family/start и код восстановления (umedu 1.6.27, app/recovery.py)."""
import re
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from app import account, auth, config, family, recovery, theme
from app.db import connect
from test_app import client, login, login_as, sid_of  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
PICTOGRAPH = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF]")
MISMATCH = "Логин или код не подходят."
PARENT_PASSWORD = "dlinnyi-parol"


def _csrf(html):
    m = re.search(r'name="csrf" (?:content|value)="([^"]+)"', html)
    assert m
    return m.group(1)


def _code_from_page(html):
    """Показанный один раз код из карточки: XXXX-XXXX-XXXX."""
    m = re.search(r'<p class="rc-code">([^<]+)</p>', html)
    assert m, "код должен показываться один раз после создания"
    code = m.group(1)
    assert re.fullmatch(r"[2-9A-HJ-NP-Z]{4}(?:-[2-9A-HJ-NP-Z]{4}){2}", code), code
    return code


def _issue(client, url, csrf, next_path=""):
    """POST «Создать код» → адрес возврата с одноразовым nonce, код с карточки."""
    r = client.post(url, data={"csrf": csrf, "next": next_path}, follow_redirects=False)
    assert r.status_code == 303
    location = r.headers["location"]
    assert "#recovery-code" in location
    assert not urlsplit(location).netloc
    return location, _code_from_page(client.get(location).text)


def parent_login(client, username="mama"):
    client.cookies.clear()
    r = client.post("/family/login", data={"username": username, "password": PARENT_PASSWORD})
    assert r.status_code == 200
    return _csrf(r.text)


@pytest.fixture
def household(client, monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    sid = sid_of()
    with closing(connect()) as conn, conn:
        pid, error = family.signup(conn, "Мама", "mama", PARENT_PASSWORD, True)
        assert not error
        assert family.link(conn, pid, sid) is None
    return pid, sid


@pytest.fixture
def mama(client):
    """Кабинет родителя без привязки ребёнка; umedu 2.0 остаётся выключенным, как в тестах по умолчанию."""
    with closing(connect()) as conn, conn:
        pid, error = family.signup(conn, "Мама", "mama", PARENT_PASSWORD, True)
        assert not error
    return pid


# ------------------------------------------------------------------ три входа и /family/start
def test_three_entries_on_welcome(client, monkeypatch):
    """Ключевое из test_landing_hero: на /welcome три входа — ученик от 14, родитель, учитель."""
    monkeypatch.setattr(theme, "THEME", "public")
    monkeypatch.setattr(theme, "LOGO", "/static/img/brand/umedu-mark.svg")
    monkeypatch.setattr(config, "SITE_NAME", "umedu")
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    client.cookies.clear()
    copy = client.get("/welcome").text.split('class="ld-hero-copy"', 1)[1].split('class="ld-preview-wrap"', 1)[0]
    entries = re.findall(r'<a class="ld-entry (ld-cta-\w+)" href="([^"]+)"><b>([^<]+)</b>', copy)
    assert entries == [
        ("ld-cta-primary", "/join", "Я ученик от 14 лет"),
        ("ld-cta-ghost", "/family/start", "Я родитель ребёнка до 14 лет"),
        ("ld-cta-ghost", "/signup-teacher", "Я учитель"),
    ]
    assert "Уже есть аккаунт?" in copy and '<a href="/login">Войти</a>' in copy


def test_family_start_question_and_have(client, monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    page = client.get("/family/start")
    assert page.status_code == 200
    assert "У ребёнка уже есть аккаунт в umedu?" in page.text
    assert 'href="/family/new-child"' in page.text
    assert 'href="/family/start?have=1"' in page.text
    # favicon всего сайта (base.html) — картинка в data:-адресе с эмодзи; сырых эмодзи быть не должно
    # в самом новом шаблоне, поэтому значок сайта перед проверкой убираем
    body = re.sub(r'<link rel="icon".*?">', "", page.text, flags=re.S)
    assert not PICTOGRAPH.search(body)
    assert "<script>" not in page.text and "<style" not in page.text

    have = client.get("/family/start?have=1")
    assert have.status_code == 200
    assert "У ребёнка уже есть аккаунт" in have.text
    for phrase in ("ссылку для родителей", "/for-parents", "Добавить в мой кабинет", "Войти в кабинет родителя"):
        assert phrase in have.text, phrase

    monkeypatch.setattr(config, "OPEN_SIGNUP", False)
    assert client.get("/family/start").status_code == 404
    assert client.get("/family/start?have=1").status_code == 404


# ------------------------------------------------------------------ создание кода
def test_student_14_issues_code_shown_once_hash_only(client):
    csrf = login(client, "student")                          # в фикстуре student: minor=0
    location, code = _issue(client, "/account/recovery-code", csrf, "/account")
    assert location.startswith("/account?rc=")
    assert code not in location                              # в адресе только nonce
    assert code not in client.get("/account").text           # второй раз код не показывается
    assert "Код создан" in client.get("/account").text

    with closing(connect()) as conn:
        row = conn.execute("SELECT code_hash, created_at, used_at FROM user_recovery_code WHERE user_id = ?",
                           (sid_of(),)).fetchone()
    assert row and row["created_at"] and row["used_at"] is None
    assert row["code_hash"].startswith("pbkdf2$")
    assert code not in row["code_hash"]
    assert auth.verify_password(recovery.normalize(code), row["code_hash"])


def test_parent_issues_code_shown_once_hash_only(client, household):
    pid, _ = household
    csrf = parent_login(client)
    location, code = _issue(client, "/family/recovery-code", csrf)
    assert location.startswith("/family?rc=")
    assert code not in location
    assert code not in client.get("/family").text
    assert "Код создан" in client.get("/family").text

    with closing(connect()) as conn:
        row = conn.execute("SELECT code_hash, created_at, used_at FROM parent_recovery_code WHERE parent_id = ?",
                           (pid,)).fetchone()
    assert row and row["created_at"] and row["used_at"] is None
    assert row["code_hash"].startswith("pbkdf2$") and code not in row["code_hash"]
    assert auth.verify_password(recovery.normalize(code), row["code_hash"])


def test_new_code_replaces_old(client):
    csrf = login(client, "student")
    _, first = _issue(client, "/account/recovery-code", csrf)
    _, second = _issue(client, "/account/recovery-code", csrf)
    assert first != second
    r = client.post("/forgot", data={"who": "student", "username": "student", "code": first,
                                     "password": "novyi-parol", "password2": "novyi-parol"})
    assert MISMATCH in r.text


# ------------------------------------------------------------------ восстановление: ученик
def test_forgot_student_resets_password_kills_sessions_and_spends_code(client):
    csrf = login(client, "student")
    _, code = _issue(client, "/account/recovery-code", csrf)
    sid = sid_of()
    with closing(connect()) as conn, conn:
        second_token = auth.create_session(conn, sid)
        conn.execute("INSERT INTO api_logins (token_hash, user_id, created_at) VALUES (?, ?, '2026-12-01')",
                     ("api-login-hash", sid))
        conn.execute("INSERT INTO api_sessions (token_hash, user_id, created_at) VALUES (?, ?, '2026-12-01')",
                     ("api-session-hash", sid))
        old_hash = conn.execute("SELECT password_hash FROM users WHERE id = ?", (sid,)).fetchone()[0]

    r = client.post("/forgot", data={"who": "student", "username": "student", "code": code,
                                     "password": "novyi-parol", "password2": "novyi-parol"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/forgot?who=student&done=1"
    assert "Пароль изменён." in client.get(r.headers["location"]).text

    with closing(connect()) as conn:
        new_hash, used_at = conn.execute("SELECT password_hash, (SELECT used_at FROM user_recovery_code "
                                         "WHERE user_id = ?) FROM users WHERE id = ?", (sid, sid)).fetchone()
        assert used_at
        assert auth.verify_password("novyi-parol", new_hash)
        assert not auth.verify_password("secret123", new_hash)
        assert conn.execute("SELECT COUNT(*) FROM sessions WHERE user_id = ?", (sid,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM api_logins WHERE user_id = ?", (sid,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM api_sessions WHERE user_id = ?", (sid,)).fetchone()[0] == 0
        assert auth.load_user(type("R", (), {"cookies": {auth.COOKIE: second_token}})(), conn) is None

    assert client.get("/", follow_redirects=False).headers["location"] == "/login"
    assert "Неверный" in client.post("/login", data={"username": "student", "password": "secret123"}).text
    assert client.post("/login", data={"username": "student", "password": "novyi-parol"},
                       follow_redirects=False).status_code == 303

    reuse = client.post("/forgot", data={"who": "student", "username": "student", "code": code,
                                         "password": "tretii-parol", "password2": "tretii-parol"})
    assert MISMATCH in reuse.text
    with closing(connect()) as conn:
        assert auth.verify_password("novyi-parol", conn.execute("SELECT password_hash FROM users "
                                                                "WHERE id = ?", (sid,)).fetchone()[0])


def test_forgot_normalizes_code_hides_login_and_limits_attempts(client):
    csrf = login(client, "student")
    _, code = _issue(client, "/account/recovery-code", csrf)
    ip = {"x-real-ip": "198.51.100.11"}

    def recover(username, supplied, password="novyi-parol", **kw):
        return client.post("/forgot", data={"who": "student", "username": username, "code": supplied,
                                            "password": password, "password2": password}, headers=ip, **kw)

    wrong = recover("student", "AAAA-BBBB-CCCC")
    absent = recover("net-takogo", code)
    no_code = recover("teacher", "AAAA-BBBB-CCCC")
    assert MISMATCH in wrong.text and MISMATCH in absent.text and MISMATCH in no_code.text
    assert 'value="net-takogo"' in absent.text               # эхо введённого логина, не подсказка про базу
    def without_echo(response, typed):
        # нормализуем только эхо в поле логина: скрытое поле who и правда содержит «student»/«parent»
        return response.text.replace('name="username" value="%s"' % typed,
                                     'name="username" value="LOGIN"')
    assert without_echo(wrong, "student") == without_echo(absent, "net-takogo") == without_echo(no_code, "teacher")

    loose = "  " + code.lower().replace("-", "") + "  "      # дефисы и регистр не важны
    assert recover("student", loose, follow_redirects=False).status_code == 303
    with closing(connect()) as conn:
        assert auth.verify_password("novyi-parol", conn.execute("SELECT password_hash FROM users "
                                                                "WHERE id = ?", (sid_of(),)).fetchone()[0])

    # лимит попыток: после 10 неудач отказ даже с верным кодом
    auth._failed.pop("198.51.100.11", None)
    for _ in range(auth.MAX_FAILS):
        assert MISMATCH in recover("student", "AAAA-BBBB-CCCC", "yet-another-pass").text
    limited = recover("student", code, "yet-another-pass")
    assert "Слишком много попыток" in limited.text
    with closing(connect()) as conn:
        assert auth.verify_password("novyi-parol", conn.execute("SELECT password_hash FROM users "
                                                                "WHERE id = ?", (sid_of(),)).fetchone()[0])


# ------------------------------------------------------------------ восстановление: родитель
def test_forgot_parent_full_flow(client, household):
    pid, _ = household
    csrf = parent_login(client)
    _, code = _issue(client, "/family/recovery-code", csrf)
    with closing(connect()) as conn, conn:
        second_token = family.create_session(conn, pid)
        old_hash = conn.execute("SELECT password_hash FROM parents WHERE id = ?", (pid,)).fetchone()[0]

    loose = code.lower()                                     # строчные с дефисами принимаются
    r = client.post("/forgot", data={"who": "parent", "username": "mama", "code": loose,
                                     "password": "novyi-parol", "password2": "novyi-parol"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/forgot?who=parent&done=1"
    assert "Пароль изменён." in client.get(r.headers["location"]).text

    with closing(connect()) as conn:
        new_hash, used_at = conn.execute("SELECT password_hash, (SELECT used_at FROM parent_recovery_code "
                                         "WHERE parent_id = ?) FROM parents WHERE id = ?", (pid, pid)).fetchone()
        assert used_at
        assert auth.verify_password("novyi-parol", new_hash) and not auth.verify_password(PARENT_PASSWORD, new_hash)
        assert conn.execute("SELECT COUNT(*) FROM parent_sessions WHERE parent_id = ?", (pid,)).fetchone()[0] == 0

    assert client.get("/family", follow_redirects=False).headers["location"] == "/family/login"
    assert "Неверный" in client.post("/family/login", data={"username": "mama", "password": PARENT_PASSWORD}).text
    assert client.post("/family/login", data={"username": "mama", "password": "novyi-parol"},
                       follow_redirects=False).status_code == 303

    ip = {"x-real-ip": "198.51.100.12"}
    for _ in range(auth.MAX_FAILS):
        assert MISMATCH in client.post("/forgot", data={"who": "parent", "username": "mama",
                                                       "code": "AAAA-BBBB-CCCC", "password": "yet-another-pass",
                                                       "password2": "yet-another-pass"}, headers=ip).text
    assert "Слишком много попыток" in client.post("/forgot", data={"who": "parent", "username": "mama",
                                                                  "code": code, "password": "yet-another-pass",
                                                                  "password2": "yet-another-pass"}, headers=ip).text


# ------------------------------------------------------------------ младший ученик, CSRF, безопасность
def _make_minor(sid, junior=False):
    """Ученик младше 14 лет (minor=1) без привязанного родителя; junior — на младшем пути (страница u2/jr_me.html)."""
    with closing(connect()) as conn, conn:
        conn.execute("UPDATE users SET minor = 1 WHERE id = ?", (sid,))
        if junior:
            conn.execute("UPDATE users SET grade = 5, subjects = 'junior' WHERE id = ?", (sid,))


def test_minor_with_parent_gets_no_code(client, household):
    pid, sid = household
    _make_minor(sid)
    csrf = login(client, "student")
    for path in ("/account", "/u2/me"):
        page = client.get(path)
        assert page.status_code == 200
        assert 'id="recovery-code"' not in page.text
    assert "Пароль меняет и аккаунт удаляет родитель" in client.get("/account").text
    assert "Сменить пароль и удалить аккаунт может родитель" in client.get("/u2/me").text
    r = client.post("/account/recovery-code", data={"csrf": csrf, "next": "/account"})
    assert r.status_code == 403
    with closing(connect()) as conn:
        assert not conn.execute("SELECT 1 FROM user_recovery_code WHERE user_id = ?", (sid,)).fetchone()
        assert not conn.execute("SELECT 1 FROM parent_recovery_code WHERE parent_id = ?", (pid,)).fetchone()


def test_minor_without_parent_sees_code_card_and_the_code_on_return(client, monkeypatch):
    """Младший без привязанного родителя: карточка на /account есть, код после создания виден на странице возврата
    в обоих режимах umedu 2.0, текст про пароль не спорит с карточкой."""
    sid = sid_of()
    _make_minor(sid)
    with closing(connect()) as conn:
        assert not conn.execute("SELECT 1 FROM parent_children WHERE student_id = ?", (sid,)).fetchone()
        assert recovery.allowed(conn, recovery.USER, sid)

    monkeypatch.setattr(config, "UMEDU2", False)
    csrf = login(client, "student")
    assert client.get("/u2/me").status_code == 404
    page = client.get("/account").text
    assert 'id="recovery-code"' in page and 'action="/account/recovery-code"' in page
    assert "Пароль меняет и аккаунт удаляет родитель" not in page     # пароль он вернёт и сам, по коду
    assert "по коду восстановления" in page

    r = client.post("/account/recovery-code", data={"csrf": csrf, "next": ""}, follow_redirects=False)
    assert r.status_code == 303
    location = r.headers["location"]
    assert location.startswith("/account?rc=") and location.endswith("#recovery-code")
    assert _code_from_page(client.get(location).text)                  # код виден на странице возврата
    again = client.get(location).text
    assert "rc-code" not in again and "Код создан" in again            # и только один раз

    r = client.post("/account/recovery-code", data={"csrf": csrf, "next": "/u2/me"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/account?rc=")            # без umedu 2.0 /u2/me закрыт — ведём на /account
    assert _code_from_page(client.get(r.headers["location"]).text)

    monkeypatch.setattr(config, "UMEDU2", True)
    for junior in (False, True):                                        # страница «Я»: u2/me.html и u2/jr_me.html
        _make_minor(sid, junior)
        r = client.post("/account/recovery-code", data={"csrf": csrf, "next": ""}, follow_redirects=False)
        assert r.status_code == 303
        location = r.headers["location"]
        assert location.startswith("/u2/me?rc=")                        # с umedu 2.0 возврат на страницу «Я»
        shown = client.get(location).text
        assert _code_from_page(shown)
        assert "Сменить пароль и удалить аккаунт может родитель" not in shown
        assert "Аккаунт заводил родитель" not in shown
        assert "по коду восстановления" in shown
        assert 'id="recovery-code"' in client.get("/account").text


def test_teacher_on_chem_site_is_not_issued_a_code_that_cannot_be_shown(client, monkeypatch):
    """На сайте химии на «Учениках» карточки кода нет: создав код, мы бы вернулись на страницу без него."""
    monkeypatch.setattr(config, "CHEM_SITE", True)
    csrf = login_as(client, "teacher")
    assert 'id="recovery-code"' not in client.get("/teacher/students").text
    assert client.post("/account/recovery-code", data={"csrf": csrf, "next": ""},
                       follow_redirects=False).status_code == 404
    with closing(connect()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM user_recovery_code").fetchone()[0] == 0


def test_csrf_required_for_code_creation(client, household):
    csrf = login(client, "student")
    assert client.post("/account/recovery-code", data={"next": "/account"}).status_code == 403
    assert client.post("/account/recovery-code", data={"csrf": "wrong", "next": "/account"}).status_code == 403
    with closing(connect()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM user_recovery_code").fetchone()[0] == 0
    assert client.post("/account/recovery-code", headers={"X-CSRF-Token": csrf},
                       data={"next": "/account"}, follow_redirects=False).status_code == 303

    parent_login(client)
    assert client.post("/family/recovery-code", data={"next": "/family"}).status_code == 403
    assert client.post("/family/recovery-code", data={"csrf": "wrong", "next": "/family"}).status_code == 403
    with closing(connect()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM parent_recovery_code").fetchone()[0] == 0


def test_empty_next_lands_where_the_code_is_shown(client, monkeypatch):
    """Пустой next и свой next мимо карточки: возврат на страницу, где код точно видно, в любом режиме umedu 2.0."""
    csrf = login(client, "student")

    monkeypatch.setattr(config, "UMEDU2", False)
    r = client.post("/account/recovery-code", data={"csrf": csrf, "next": ""}, follow_redirects=False)
    assert r.status_code == 303
    location = r.headers["location"]
    assert location.startswith("/account?rc=") and location.endswith("#recovery-code")
    assert _code_from_page(client.get(location).text)          # код видно на странице возврата

    r = client.post("/account/recovery-code", data={"csrf": csrf, "next": "/u2/me"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/account?rc=")    # /u2/me закрыт без umedu 2.0 — ведём на /account

    monkeypatch.setattr(config, "UMEDU2", True)
    r = client.post("/account/recovery-code", data={"csrf": csrf, "next": "/portfolio"}, follow_redirects=False)
    assert r.status_code == 303
    location = r.headers["location"]
    assert location.startswith("/u2/me?rc=")                   # /portfolio свой, но карточки там нет
    assert _code_from_page(client.get(location).text)

    teacher_csrf = login(client, "teacher")
    r = client.post("/account/recovery-code", data={"csrf": teacher_csrf, "next": ""}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/teacher/students?rc=")
    assert _code_from_page(client.get(r.headers["location"]).text)


def test_every_card_page_shows_the_code_on_return(client, mama, monkeypatch):
    """Страницы с карточкой — /account, /u2/me, /teacher/students, /family: с каким бы своим next ни отправили форму,
    возврат попадает на страницу с карточкой, и код на ней виден."""
    monkeypatch.setattr(config, "UMEDU2", True)

    def issues(url, csrf, next_path):
        r = client.post(url, data={"csrf": csrf, "next": next_path}, follow_redirects=False)
        assert r.status_code == 303, (url, next_path)
        location = r.headers["location"]
        assert _code_from_page(client.get(location).text), (url, next_path, location)   # и расходует nonce
        return location

    student_csrf = login(client, "student")
    for next_path in ("", "/account", "/account?x=1", "/u2/me", "/teacher/students", "/family"):
        location = issues("/account/recovery-code", student_csrf, next_path)
        assert urlsplit(location).path in ("/account", "/u2/me"), (next_path, location)

    teacher_csrf = login(client, "teacher")
    for next_path in ("", "/teacher/students?archived=1", "/account", "/u2/me"):
        location = issues("/account/recovery-code", teacher_csrf, next_path)
        assert urlsplit(location).path == "/teacher/students", (next_path, location)

    parent_csrf = parent_login(client)
    for next_path in ("", "/family?tg=fail", "/family/child/1", "/account"):
        location = issues("/family/recovery-code", parent_csrf, next_path)
        assert urlsplit(location).path == "/family", (next_path, location)


@pytest.mark.parametrize("next_path", [
    "https://evil.example/", "//evil.example/", "/\\evil.example", "/\t//evil.example",
    "/%2f/evil.example", "/%5cevil.example", "/%0d//evil.example", "/account#evil.example",
    "javascript:alert(1)",
])
def test_no_open_redirect_in_next(client, mama, next_path):
    csrf = login(client, "student")
    r = client.post("/account/recovery-code", data={"csrf": csrf, "next": next_path}, follow_redirects=False)
    assert r.status_code == 303
    location = r.headers["location"]
    assert location.startswith("/account?rc=") and location.endswith("#recovery-code")
    assert "evil.example" not in location and "javascript:" not in location

    parent_csrf = parent_login(client)
    r = client.post("/family/recovery-code", data={"csrf": parent_csrf, "next": next_path}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/family?rc=")
    assert "evil.example" not in r.headers["location"]


def test_local_next_keeps_safe_query_and_rejects_external():
    assert recovery.local_next("/family?from=1", "/account") == "/family?from=1&"
    assert recovery.local_next("/account", "/u2/me") == "/account?"
    for bad in ("http://evil.example", "//evil.example", r"/\evil.example", "/%2F%2Fevil.example",
                "/%5Cevil.example", "/a\nb", "/a#b", "/%252fevil.example", "/account%00"):
        assert recovery.local_next(bad, "/account") == "/account?", bad
    # свой путь мимо страницы с карточкой кода ведёт на страницу по умолчанию, где карточка есть
    assert recovery.local_next("/portfolio", "/account", ("/account",)) == "/account?"
    assert recovery.local_next("/account?x=1", "/u2/me", ("/account", "/u2/me")) == "/account?x=1&"
    assert recovery.local_next("/u2/me", "/account", ("/account",)) == "/account?"


def test_nonce_does_not_let_a_stranger_see_the_code(client, household):
    student_csrf = login(client, "student")
    student_url, _ = _issue(client, "/account/recovery-code", student_csrf)
    student_nonce = parse_qs(urlsplit(student_url).query)["rc"][0]

    parent_csrf = parent_login(client)
    parent_url, _ = _issue(client, "/family/recovery-code", parent_csrf)
    parent_nonce = parse_qs(urlsplit(parent_url).query)["rc"][0]

    # другой ученик, родитель и преподаватель с чужим nonce не увидят код
    with closing(connect()) as conn, conn:
        import manage
        manage.create_user(conn, "other", "other", "Саша", "secret123")
    login(client, "other")
    assert "rc-code" not in client.get(f"/account?rc={student_nonce}").text
    assert "rc-code" not in client.get(f"/account?rc={parent_nonce}").text

    parent_login(client)
    assert "rc-code" not in client.get(f"/family?rc={student_nonce}").text
    login(client, "student")
    assert "rc-code" not in client.get(f"/account?rc={parent_nonce}").text

    login(client, "teacher")
    assert "rc-code" not in client.get(f"/teacher/students?rc={student_nonce}").text
    assert "rc-code" not in client.get(f"/teacher/students?rc={parent_nonce}").text

    # чужие запросы не должны «съесть» nonce владельца: код ждёт владельца до первого открытия
    student_csrf = login(client, "student")
    r = client.post("/account/recovery-code", data={"csrf": student_csrf, "next": "/account"},
                    follow_redirects=False)
    assert r.status_code == 303
    student_url = r.headers["location"]
    login(client, "other")
    assert "rc-code" not in client.get(student_url).text       # чужак не видит и не расходует nonce
    login(client, "student")
    assert _code_from_page(client.get(student_url).text)      # владелец всё ещё видит свой код
    assert "rc-code" not in client.get(student_url).text      # и только один раз: nonce потрачен

    parent_csrf = parent_login(client)
    r = client.post("/family/recovery-code", data={"csrf": parent_csrf}, follow_redirects=False)
    assert r.status_code == 303
    parent_url = r.headers["location"]
    login(client, "other")
    assert "rc-code" not in client.get(parent_url).text
    parent_login(client)
    assert _code_from_page(client.get(parent_url).text)
    assert "rc-code" not in client.get(parent_url).text


def test_version_and_new_template_hygiene():
    assert config.VERSION == "1.6.41"
    assert account.GALLERY_CONSENT_VERSION == "2026-10-30"
    for name in ("family/start.html", "_recovery_form.html", "account/_recovery_code.html",
                 "account/home.html", "u2/me.html", "u2/jr_me.html"):   # страницы с карточкой кода ученика
        text = (ROOT / "app/templates" / name).read_text(encoding="utf-8")
        assert not PICTOGRAPH.search(text), name
        assert not re.search(r"<script(?![^>]*\bsrc=)|<style\b|\sstyle\s*=|\son[a-z]+\s*=", text, re.I), name
