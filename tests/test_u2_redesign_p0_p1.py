import re
from pathlib import Path

import pytest

from app import config
from app.db import connect
from test_app import client, login, sid_of  # noqa: F401


APP = Path(__file__).resolve().parents[1] / "app"
CSS = (APP / "static/css/u2.css").read_text()
EMOJI = set("🔢📖📚🌍💻📐⚡🧪🎯")


@pytest.mark.parametrize(("family", "file", "weight"), [
    ("Allo", "Allo-Variable", "400 800"),
    ("OpenMono", "OpenMono-Regular", "400"),
    ("OpenMono", "OpenMono-Medium", "500"),
    ("OpenMono", "OpenMono-SemiBold", "600"),
])
def test_local_font_faces(family, file, weight):
    font = (APP / f"static/fonts/{file}.woff2").read_bytes()
    assert font[:4] == b"wOF2" and len(font) > 48
    face, = (rule for rule in re.findall(r"@font-face\s*\{([^}]+)}", CSS)
             if f'/static/fonts/{file}.woff2' in rule)
    assert f'font-family: "{family}"' in face
    assert f"font-weight: {weight};" in face and "font-display: swap;" in face


def test_font_roles_and_progress_segments():
    rules = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert re.search(r'html\.u2\s*\{\s*--allo-rond: 25;', rules)
    assert re.search(r'html\.u2\.junior\s*\{\s*--allo-rond: 65;', rules)
    assert 'font-variation-settings: "ROND" var(--allo-rond)' in rules
    assert 'font-variant-numeric: tabular-nums' in rules
    for selector, body in re.findall(r"([^{}]+)\{([^{}]+)}", rules):
        if '"Unbounded"' in body and selector.strip() != "@font-face":
            assert '--font-brand: "Unbounded"' in body and selector.strip() == ":root"
        if 'var(--font-brand)' in body:
            assert selector.strip() == ".u2-logo"
    assert re.search(r'\.u2-logo\s*\{[^}]+var\(--font-brand\)', rules)
    assert re.search(r'\.jr-dots\s*\{[^}]+height: 10px;[^}]+gap: 6px;', rules)
    assert re.search(r'\.jr-dots i\s*\{[^}]+border-radius: 999px;', rules)


@pytest.mark.parametrize(("grade", "track"), [(3, "primary"), (4, "primary"), (8, "junior")])
def test_school_cards_and_badges(client, monkeypatch, grade, track):
    monkeypatch.setattr(config, "UMEDU2", True)
    sid = sid_of()
    with connect() as conn:
        conn.execute("UPDATE users SET grade = ?, subjects = ? WHERE id = ?", (grade, track, sid))
    login(client, "student")
    today = client.get("/u2/today").text
    subjects = client.get("/u2/subjects").text
    assert EMOJI.isdisjoint(today + subjects)
    assert 'role="progressbar" aria-label="Цель дня" aria-valuenow="0"' in today
    assert ("data-school-stage=" in today) == (grade > 4)
    if grade > 4:
        cards = re.findall(r'<article class="u2-card jr-card[^"]*">(.*?)</article>', today, re.S)
        assert 'class="jr-plan-theory"' in today
    else:
        cards = re.findall(r'<a class="u2-card u2-link jr-card[^"]*"[^>]*>(.*?)</a>', today, re.S)
    assert cards and all(card.count("u2-btn-primary") == 1 and "Решать" in card for card in cards)
    assert 'class="u2-sub-ico math"' in subjects and '<progress class="subject-progress" value="0"' in subjects
    me = client.get("/u2/me").text
    assert 'u2-chip-locked' in me and 'u2-chip-bad' not in me


def test_exam_progress_counts_distinct_correct_numbers(client, monkeypatch):
    from app import knowledge

    monkeypatch.setattr(config, "UMEDU2", True)
    csrf = login(client, "student")
    exam = "ege-phys-2026"
    client.post("/u2/start", data={"exam_id": exam, "goal": 70, "csrf": csrf})
    sid = sid_of()
    with connect() as conn:
        for n, score in [(1, 1), (1, 1), (2, 0), (3, 0.5)]:
            knowledge.record(conn, sid, exam, n, score)
    subjects = client.get("/u2/subjects").text
    assert 'class="u2-sub-ico phys"' in subjects and EMOJI.isdisjoint(subjects)
    assert re.search(r'<progress class="subject-progress" value="1" max="[1-9]\d+"', subjects)
    me = client.get("/u2/me").text
    assert "u2-chip-good" in me and "u2-chip-locked" in me and "u2-chip-bad" not in me


def test_theory_contrast_in_both_dark_palettes():
    def luminance(rgb):
        srgb = (int(rgb[i:i+2], 16) / 255 for i in (0, 2, 4))
        linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in srgb]
        return sum(channel * weight for channel, weight in zip(linear, (.2126, .7152, .0722)))

    ny = re.search(r':root\[data-bg="ny"\]\s*\{([^}]+)}', CSS)[1]
    for palette, color in [(CSS, r"light-dark\(#[\da-fA-F]{6}, #([\da-fA-F]{6})\)"), (ny, r"#([\da-fA-F]{6})")]:
        def value(role):
            return luminance(re.search(rf"--color-{role}: {color};", palette)[1])

        for foreground in ("text", "text-muted"):
            assert (value(foreground) + .05) / (value("surface-subtle") + .05) >= 5.5


def test_subject_layout_in_browser(client, monkeypatch):
    from urllib.parse import urlsplit

    pw = pytest.importorskip("playwright.sync_api")
    monkeypatch.setattr(config, "UMEDU2", True)
    sid = sid_of()
    with connect() as conn:
        conn.execute("UPDATE users SET grade = 8, subjects = 'junior' WHERE id = ?", (sid,))
    login(client, "student")

    def serve(route):
        path = urlsplit(route.request.url).path
        response = client.get(path)
        route.fulfill(status=response.status_code, content_type=response.headers["content-type"], body=response.content)

    with pw.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel="chrome")
        except pw.Error:
            pytest.skip("Chrome недоступен")
        page = browser.new_page(viewport={"width": 375, "height": 812}, reduced_motion="reduce")
        page.route("https://layout.invalid/**", serve)
        page.goto("https://layout.invalid/u2/today")
        page.evaluate("document.fonts.ready")
        card = page.locator(".jr-plan-grid .jr-card").first
        assert card.evaluate("el => el.getBoundingClientRect().bottom") <= page.locator(".u2-tabs").bounding_box()["y"]
        assert card.locator(".u2-btn-primary").bounding_box()["height"] == 44
        assert page.locator(".jr-dots").bounding_box()["height"] == 10
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")

        page.goto("https://layout.invalid/u2/subjects")
        for width, height, columns in [(375, 812, 1), (768, 812, 2), (1280, 800, 2)]:
            page.set_viewport_size({"width": width, "height": height})
            assert page.locator(".subject-grid").evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ').length") == columns
            assert page.locator(".subject-progress").first.bounding_box()["height"] == 6
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        browser.close()


def test_ny_card_text_contrast_rules():
    themes = (APP / "static/css/u2-themes.css").read_text()
    assert len(themes.encode()) <= 30000
    # тёмные карточки #151B3D в ny: светлый текст, без тёмного форса
    assert "#4A4766" not in themes
    assert not re.search(r'html\[data-bg="ny"\][^{]*\.u2-card[^{]*\{[^}]*var\(--ink\)', themes)
    assert re.search(r'html\[data-bg="ny"\]\s+\.u2-card:not\(\.u2-next\)\s*\{[^}]*color:\s*var\(--color-text', themes)
    assert re.search(r'\.u2-card:not\(\.u2-next\)\s+label\s*\{[^}]*color:\s*var\(--color-text-muted', themes)
    # кнопки/ссылки внутри карточек не перекрашиваются (лаймовый CTA сохраняет тёмный текст)
    assert not re.search(r'html\[data-bg="ny"\]\s+\.u2-card:not\(\.u2-next\)\s+(a|span)\b', themes)

    def lum(h):
        srgb = (int(h[i:i+2], 16) / 255 for i in (0, 2, 4))
        lin = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in srgb]
        return sum(c * w for c, w in zip(lin, (.2126, .7152, .0722)))

    ny = re.search(r':root\[data-bg="ny"\]\s*\{([^}]+)}', CSS)[1]
    tok = {k: lum(v) for k, v in re.findall(r'--color-([\w-]+):\s*#([\da-fA-F]{6});', ny)}
    assert (tok["text"] + .05) / (tok["surface"] + .05) >= 7
    assert (tok["text-muted"] + .05) / (tok["surface"] + .05) >= 4.5
    assert re.search(
        r'html\[data-bg="ny"\]\s+main\s*>\s*h1\s*,\s*'
        r'html\[data-bg="ny"\]\s+main\s*>\s*h2\s*,\s*'
        r'html\[data-bg="ny"\]\s+main\s*>\s*p\s*,\s*'
        r'html\[data-bg="ny"\]\s+main\s*>\s*a\s*\{[^}]*color:\s*#eef0ff',
        themes)
    assert re.search(
        r'html\[data-bg="ny"\]\s+\.u2-back\s*,.*?'
        r'html\[data-bg="ny"\]\s+\.u2-hint\s*,.*?'
        r'html\[data-bg="ny"\]\s+\.u2-hint\s+a\s*\{[^}]*color:\s*rgba\(238\s*,\s*240\s*,\s*255\s*,\s*\.85\)',
        themes, re.S)


def test_ny_decor_layering_and_menu_zindex():
    themes = (APP / "static/css/u2-themes.css").read_text()
    # декор над фоном страницы, но под контентом
    assert re.search(
        r'html\[data-bg="ny"\]\s+\.u2-garland\s*,\s*html\[data-bg="ny"\]\s+\.u2-snow\s*\{[^}]*z-index:\s*0\b',
        themes)
    # контент поверх декора
    assert re.search(r'html\[data-bg="ny"\]\s+main\s*\{[^}]*position:\s*relative[^}]*z-index:\s*2', themes)
    assert re.search(r'html\[data-bg="ny"\]\s+\.u2-top\s*\{[^}]*position:\s*relative[^}]*z-index:\s*(\d{2})', themes)
    # табы остаются fixed и тоже поверх декора
    tabs_blocks = re.findall(r'html\[data-bg="ny"\]\s+\.u2-tabs\s*\{([^}]+)\}', themes)
    assert tabs_blocks
    assert any("position: fixed" in b and re.search(r'z-index:\s*([2-9])\b', b) for b in tabs_blocks)
    # меню темы поверх табов/контента
    menu_blocks = re.findall(r'\.u2-theme-menu\s*\{([^}]+)\}', themes)
    assert any(re.search(r'z-index:\s*([5-9]\d|\d{3,})', b) for b in menu_blocks)


def test_col_side_not_clipped():
    # колонка не должна обрезаться своим скроллом/высотой
    for name in ("app.css", "layout.css"):
        css = (APP / f"static/css/{name}").read_text()
        block = re.search(r'\.two-col\s*>\s*\.col-side\s*\{([^}]+)\}', css)
        if not block:
            continue
        body = block.group(1)
        assert "max-height" not in body, f"{name} .col-side must not set max-height"
        assert "overflow-y" not in body, f"{name} .col-side must not set overflow-y"


def test_th_answer_dark_text_on_lime():
    themes = (APP / "static/css/u2-themes.css").read_text()
    assert re.search(r'html\[data-bg\] \.u2-card:not\(\.u2-next\) p\.th-answer[^{]*\{ color: #14112A; \}', themes)
    assert themes.rindex("p.th-answer") > themes.index('.u2-card:not(.u2-next) p,')
