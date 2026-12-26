"""Полировка дизайна 1.6.29: /signup-teacher, мобильный /family, призы,
сетка тем, векторный ранг, шрифты и три вкладки превью на /welcome.
"""
import re
from contextlib import closing
from pathlib import Path

import pytest

from app import account, config, family, game, theme, u2_prizes
from app.db import connect
from test_app import client, login, sid_of  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
APP_CSS = (APP / "static/css/app.css").read_text(encoding="utf-8")
AUTH_CSS = (APP / "static/css/umedu-auth.css").read_text(encoding="utf-8")
U2_CSS = (APP / "static/css/u2.css").read_text(encoding="utf-8")
THEMES_CSS = (APP / "static/css/u2-themes.css").read_text(encoding="utf-8")
PICTOGRAPH = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF]")


def _rules(css, media=""):
    """Листовые правила CSS: (условие @media или "", селектор, множество объявлений)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, pos = [], 0
    while (opening := css.find("{", pos)) >= 0:
        selector, depth, end = css[pos:opening].strip(), 1, opening + 1
        while depth and end < len(css):
            depth += (css[end] == "{") - (css[end] == "}")
            end += 1
        body = css[opening + 1:end - 1]
        if selector.startswith("@media"):
            out += _rules(body, selector)
        elif not selector.startswith("@"):
            out.append((media, selector, {d.strip() for d in body.split(";") if d.strip()}))
        pos = end
    return out


def _has(media, selector, declaration, css):
    return any(m == media and s == selector and declaration in d for m, s, d in _rules(css))


def _umedu(client, monkeypatch, signup=True):
    monkeypatch.setattr(theme, "THEME", "public")
    monkeypatch.setattr(theme, "LOGO", "/static/img/brand/umedu-mark.svg")
    monkeypatch.setattr(config, "SITE_NAME", "umedu")
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", signup)
    client.cookies.clear()
    return client


@pytest.fixture
def household(client, monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    sid = sid_of()
    with closing(connect()) as conn, conn:
        pid, error = family.signup(conn, "Мама", "mama", "dlinnyi-parol", True)
        assert not error
        assert family.link(conn, pid, sid) is None
    return pid, sid


def parent_login(client, username="mama"):
    client.cookies.clear()
    response = client.post("/family/login", data={"username": username, "password": "dlinnyi-parol"})
    return re.search(r'name="csrf" value="([^"]+)"', response.text).group(1)


# ------------------------------------------------------------------ версия
def test_version_and_consent_invariant():
    assert config.VERSION == "1.6.38"
    assert account.GALLERY_CONSENT_VERSION == "2026-10-30"


# ------------------------------------------------------------------ 1. /signup-teacher
def test_signup_teacher_uses_umedu_auth_without_emoji(client, monkeypatch):
    _umedu(client, monkeypatch)
    response = client.get("/signup-teacher")
    assert response.status_code == 200
    html = response.text
    assert 'class="login-page umedu-auth"' in html
    assert "/static/css/umedu-auth.css" in html
    assert "codemirror" not in html                    # cm_head / cm_scripts заглушки как в /join и /forgot
    assert '<div class="login-card card join-card">' in html
    assert "<h1>Кабинет репетитора</h1>" in html
    assert not PICTOGRAPH.search(html), PICTOGRAPH.search(html)[0]
    assert '<img src="/static/img/brand/umedu-mark.svg" alt="" class="login-mark">' in html
    assert "linear-gradient(135deg, #5b1bd6" not in html
    # форма, поля, honeypot и логика регистрации прежние
    assert '<form method="post" action="/signup-teacher" class="stack">' in html
    for name in ("name", "login", "password", "consent", "website"):
        assert 'name="%s"' % name in html
    assert 'class="off-screen"' in html
    assert "Создать кабинет" in html
    assert "<script>" not in html
    # без фирменного знака h1/шапка получают векторный значок преподавателя из _icons.html
    monkeypatch.setattr(theme, "LOGO", "")
    fallback = client.get("/signup-teacher").text
    card = fallback.split('<div class="login-card', 1)[1]
    assert '<svg class="ui-ico"' in card
    assert '<rect x="3.5" y="4" width="17" height="12"' in card
    assert not PICTOGRAPH.search(card)
    assert "script-src 'self' 'wasm-unsafe-eval'" in response.headers["Content-Security-Policy"]


def test_signup_teacher_keeps_legacy_look_without_umedu2(client, monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", False)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    client.cookies.clear()
    html = client.get("/signup-teacher").text
    assert 'class="login-page"' in html and "umedu-auth" not in html
    assert "/static/css/umedu-auth.css" not in html


def test_signup_teacher_registration_still_works(client, monkeypatch):
    _umedu(client, monkeypatch)
    response = client.post("/signup-teacher", data={
        "name": "Анна Сергеевна", "login": "t-anna-1629", "password": "urok-1629",
        "consent": "1", "website": "",
    }, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/teacher/students"
    with closing(connect()) as conn:
        row = conn.execute("SELECT role, display_name FROM users WHERE username = ?", ("t-anna-1629",)).fetchone()
    assert tuple(row) == ("teacher", "Анна Сергеевна")


def test_signup_teacher_tokens_contrast_in_all_themes():
    """Токены umedu-auth дают контраст не ниже 4.5:1 для заголовка, текста, подписей и ссылок."""
    def lum(color):
        color = color.lstrip("#")
        v = [int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in v]
        return sum(c * w for c, w in zip(lin, (.2126, .7152, .0722)))

    def contrast(a, b):
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + .05) / (lo + .05)

    tokens = {
        "light": dict(text="#14112A", muted="#5C5878", link="#3A2BFF", card="#FFFFFF", bg="#F6F5FB", ultra="#3A2BFF"),
        "system": dict(text="#F1EFFF", muted="#B9B5DC", link="#CFC2FF", card="#221E40", bg="#14112A", ultra="#5A4BFF"),
        "ny": dict(text="#F4F6FF", muted="#B8C3E6", link="#9DB4FF", card="#151B3D", bg="#0B0F2A", ultra="#5A4BFF"),
        "dark": dict(text="#F4F6FF", muted="#B8C3E6", link="#B7A9FF", card="#1C1F3A", bg="#0E1022", ultra="#5A4BFF"),
        "calm": dict(text="#14112A", muted="#5C5878", link="#3A2BFF", card="#FFFFFF", bg="#F3F5FA", ultra="#3A2BFF"),
    }
    for name, t in tokens.items():
        for fg in (t["text"], t["muted"], t["link"]):
            assert contrast(fg, t["card"]) >= 4.5, (name, fg)
        assert contrast("#ffffff", t["ultra"]) >= 4.5, name
    for selector in ("body.umedu-auth.login-page", "body.umedu-auth .muted",
                     "body.umedu-auth a", "body.umedu-auth .login-card input"):
        assert selector in AUTH_CSS


# ------------------------------------------------------------------ 2a/2b/2e: мобильный /family
def test_family_kid_mobile_layout_and_desktop_untouched():
    media = "@media (max-width: 480px)"
    assert any(m == media and s == ".family-kid" and ("flex-direction: column" in d or "flex-wrap: wrap" in d)
               for m, s, d in _rules(APP_CSS))
    assert _has(media, ".family-kid > .btn", "width: 100%", APP_CSS)
    assert _has(media, ".family-bar .logo", "flex: 1 1 100%", APP_CSS)
    # на десктопе .family-kid по-прежнему в одну строку
    assert any(not m and s == ".family-kid" and "display: flex" in d for m, s, d in _rules(APP_CSS))


def test_family_rank_is_svg_not_emoji(client, household):
    parent_login(client)
    html = client.get("/family").text
    assert "🥉" not in html and not PICTOGRAPH.search(html.split('<span class="family-kid-rank">', 1)[1][:300])
    assert re.search(r'<span class="family-kid-rank"><svg class="ui-ico"', html)
    assert "level_icon" not in html
    # данные уровней (в том числе emoji для уведомлений) не менялись
    assert any(emoji == "🥉" for _, _, emoji in game.LEVELS)


def test_family_fonts_use_allo_and_openmono_only_for_umedu(client, household, monkeypatch):
    assert 'body.umedu-auth .parent-page,\nbody.umedu-auth .family-bar' in AUTH_CSS
    assert '--font: "Allo", system-ui, -apple-system, sans-serif;' in AUTH_CSS
    assert '--mono: "OpenMono", ui-monospace, "Cascadia Mono", "Courier New", monospace;' in AUTH_CSS
    assert "@font-face { font-family: \"Allo\"" in AUTH_CSS
    assert "@font-face { font-family: \"OpenMono\"" in AUTH_CSS
    # на КодКвесте/ХимЛабе umedu-auth.css не подключается — их шрифты не тронуты
    monkeypatch.setattr(config, "UMEDU2", False)
    client.cookies.clear()
    html = client.get("/login").text
    assert "/static/css/umedu-auth.css" not in html


# ------------------------------------------------------------------ 2c: призы
def test_prizes_progress_styled_without_accent_color():
    assert "#prizes progress" in U2_CSS
    assert "accent-color" not in U2_CSS.split("#prizes progress", 1)[1].split("#prizes button", 1)[0]
    assert _has("", "#prizes progress", "appearance: none", U2_CSS)
    for decl in ("var(--card2)", "var(--line)", "var(--link)"):
        assert decl in U2_CSS.split("#prizes progress", 1)[1].split("#prizes button", 1)[0]
    for pseudo in ("::-webkit-progress-bar", "::-webkit-progress-value", "::-moz-progress-bar"):
        assert "#prizes progress" + pseudo in U2_CSS


def test_child_prize_button_secondary_only_while_active(client, household):
    pid, sid = household
    with closing(connect()) as conn, conn:
        active_id, _ = u2_prizes.create_prize(conn, pid, sid, "Прогулка", 2)
        claimed_id, _ = u2_prizes.create_prize(conn, pid, sid, "Кино", 1)
        conn.execute("INSERT INTO u2_star_award (student_id, source_kind, source_key, stars, reason, created_at) "
                     "VALUES (?, 'school_topic', 'test', 1, 'Освоена тема', '2026-12-01')", (sid,))
        assert u2_prizes.claim_prize(conn, sid, claimed_id)[0]

    parent_login(client)
    html = client.get(f"/family/child/{sid}").text
    active = re.search(r'<article class="prize-item prize-active">.*?</article>', html, re.S).group()
    claimed = re.search(r'<article class="prize-item">(.*?Кино.*?)</article>', html, re.S).group()
    assert '<span class="prize-status">Активен</span>' in active
    assert f'/prizes/{active_id}/fulfill' in active
    assert '<button class="btn btn-small btn-ghost">Приз вручён</button>' in active
    assert '<button class="btn btn-small">Приз вручён</button>' in claimed
    assert f'/prizes/{claimed_id}/fulfill' in claimed
    assert 'Цель достигнута — ждёт вручения' in claimed
    assert "body.umedu-auth #prizes article.prize-active" in AUTH_CSS
    assert "background: var(--card2)" in AUTH_CSS.split("article.prize-active", 1)[1].split("}", 1)[0]
    assert "body.umedu-auth #prizes .prize-status" in AUTH_CSS


# ------------------------------------------------------------------ 2d: сетка тем
def test_theme_tiles_four_in_row_on_desktop_two_on_narrow():
    assert _has("", ".u2-themes", "grid-template-columns: repeat(4, minmax(0, 1fr))", THEMES_CSS)
    assert _has("@media (max-width: 680px)", ".u2-themes",
                "grid-template-columns: repeat(2, minmax(0, 1fr))", THEMES_CSS)
    assert "repeat(auto-fit" not in THEMES_CSS


# ------------------------------------------------------------------ 2g: три вкладки превью на /welcome
def test_welcome_preview_has_distinct_streaks_and_goals(client, monkeypatch):
    html = _umedu(client, monkeypatch).get("/welcome").text
    preview = re.search(r'<section class="ld-preview".*?<p class="ld-preview-foot">', html, re.S).group()
    panels = re.split(r'<div class="ld-panel" ', preview)[1:]
    assert len(panels) == 3
    seen = []
    for panel in panels:
        streak = re.search(r'badge_icon|u2-badge-ico (streak_\d+) on">.*?<span>(\d+) дн\.', panel, re.S)
        goal = re.search(r'class="ld-count">(\d+) из (\d+)</b>', panel)
        bar = re.search(r'aria-valuemax="(\d+)" aria-valuenow="(\d+)"', panel)
        assert streak and goal and bar
        badge, days = streak[1], int(streak[2])
        now, total = int(goal[1]), int(goal[2])
        assert (bar[2], bar[1]) == (str(now), str(total))
        assert badge == {3: "streak_3", 7: "streak_7", 30: "streak_30"}[days]
        assert panel.count('<i class="on"></i>') == now
        assert panel.count('<i class=""></i>') == total - now
        seen.append((days, now, total))
    assert len(set(seen)) == 3, seen
