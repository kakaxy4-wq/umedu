"""Публичные формы, политика данных, галерея и клавиатурный фокус."""
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from app import config
from test_app import client, login  # noqa: F401


def test_join_name_and_consent(client, monkeypatch):
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    page = client.get("/join")
    assert page.status_code == 200
    assert 'placeholder="Имя или ник"' in page.text and "Имя и фамилия" not in page.text
    assert re.search(r'<label>Имя или ник\s*<input name="name"', page.text)
    consent = re.search(r'<input type="checkbox" name="consent"[^>]*>(.*?)</label>', page.text, re.S)
    assert consent and re.search(r'Согласен на <a href="/consent"[^>]*>обработку персональных данных</a>', consent[1])


def test_privacy_yandex_identity(client):
    page = client.get("/privacy").text
    assert "сторонние сервисы мы не используем" not in page.lower()
    for detail in ("Яндекс ID", "номер аккаунта Яндекса", "почту"):
        assert detail in page
    assert "номер аккаунта Яндекса" in client.get("/consent").text


def test_child_password_controls(client, monkeypatch):
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    page = client.get("/family/new-child").text
    field = re.search(r'<input\b(?=[^>]*\bname="password")([^>]+)>', page)
    assert field and 'type="password"' in field[1]
    target = re.search(r'\bid="([^"]+)"', field[1])[1]
    for label in ("Показать", "Скопировать"):
        button = re.search(r'<button\b([^>]*)>' + label + '</button>', page)
        assert button and 'type="button"' in button[1] and f'aria-controls="{target}"' in button[1]
        if label == "Показать":
            assert 'aria-pressed="false"' in button[1]
    assert 'aria-live="polite"' in page and 'src="/static/js/join.js' in page


def test_empty_gallery_returns_to_login_or_cabinet(client, monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    page = client.get("/gallery").text
    assert "Пока нет проектов" in page and "project-grid" not in page
    assert re.search(r'<a class="btn" href="/login">Ко входу</a>', page)
    login(client, "student")
    assert '<a class="btn" href="/u2/today">В кабинет</a>' in client.get("/gallery").text


def test_shared_keyboard_focus_rule():
    app_dir = Path(__file__).resolve().parents[1] / "app"
    css = (app_dir / "static/css/focus.css").read_text()
    rule = re.search(r':where\(([^)]+)\):focus-visible\s*\{([^}]+)\}', css)
    assert rule
    elements = {selector.strip() for selector in rule[1].split(",")}
    assert {"a", "button", "summary", "input", "select", "textarea", "[tabindex]"} <= elements
    assert "outline: 3px solid" in rule[2] and "outline-offset: 3px" in rule[2]
    for base in ("base.html", "u2/base.html"):
        assert "/static/css/focus.css" in (app_dir / "templates" / base).read_text()


def test_mobile_gallery_and_keyboard_focus(client, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    monkeypatch.setattr(config, "UMEDU2", True)

    def serve(route):
        url = urlsplit(route.request.url)
        if url.hostname != "audit.invalid":
            return route.abort()
        response = client.get(url.path)
        route.fulfill(status=response.status_code, content_type=response.headers.get("content-type"),
                      body=response.content)

    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error:
            pytest.skip("Chromium недоступен")
        page = browser.new_page(viewport={"width": 375, "height": 812})
        page.route("**/*", serve)
        page.goto("https://audit.invalid/gallery")
        card = page.locator(".gallery-empty").bounding_box()
        assert card and 0 <= card["x"] < card["x"] + card["width"] <= 375
        assert page.evaluate("document.documentElement.scrollWidth <= 375")
        assert page.get_by_role("link", name="Ко входу").is_visible()
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            page.goto("https://audit.invalid/join")
            page.keyboard.press("Tab")
            for name in ("name", "grade", "age14"):
                field = page.locator(f'input[name="{name}"]').first
                field.focus()
                if name != "name":
                    page.keyboard.press("Space")
                    assert field.is_checked()
                assert field.evaluate("el => el.matches(':focus-visible') && "
                                      "getComputedStyle(el).outlineWidth === '3px'")
        browser.close()
