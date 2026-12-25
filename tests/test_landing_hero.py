"""Главный экран лендинга umedu (ветка umedu2 в landing.html).

Сервис — не только про экзамены: заголовок и превью «Сегодня» показывают три трека (3–4, 5–8 и 9–10 классы).
КодКвест и ХимЛаб (без флага CQ_UMEDU2) остаются на прежнем лендинге — это тоже проверяем.
"""
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from app import config, theme
from test_app import client  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "app/static/css/umedu-auth.css").read_text(encoding="utf-8")
APP_CSS = (ROOT / "app/static/css/app.css").read_text(encoding="utf-8")
TITLE = "Занятия на каждый день: 3–10 классы, ОГЭ и ЕГЭ"
HEADLINE = "Учёба без зубрёжки — с 3 класса до ОГЭ и ЕГЭ"
DESCRIPTION = ("Школьная программа с 3 класса и подготовка к ОГЭ и ЕГЭ за 15–30 минут в день: план на сегодня, "
               "понятный разбор тем и проверка ответов. Бесплатно и без рекламы.")
STUB = "Следующий шаг: номер, который решается здесь"
CONTACT = "https://t.me/example"
# пиктограммы и «разные символы» (🔢📖📚 и подобные); стрелки → ↓, тире и кавычки в этот диапазон не входят
PICTOGRAPH = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF]")
# id трека, подпись таба, заголовок, предмет, тема, подпись у книги, чипы, выполненный предмет,
# серия (дней и значок), цель дня (выполнено из всего)
TRACKS = [
    ("g34", "3–4 класс", "4 класс · План на день", "Математика", "Доли и дроби", "Разобраться за 2 мин", ["5 мин"],
     "Русский язык", (3, "streak_3"), (2, 4)),
    ("g58", "5–8 класс", "8 класс · План на день", "Физика", "Волна и частота · λ = v / ν", "Разобраться", ["5 мин"],
     "Геометрия", (7, "streak_7"), (4, 6)),
    ("g911", "9–10 · ОГЭ/ЕГЭ", "10 и старше · ЕГЭ", "Информатика ЕГЭ", "№ 15", "Разобраться", ["10 мин", "Прогноз: 78 б."],
     "Математика профиль", (30, "streak_30"), (5, 8)),
]
# всё, что относится к превью «Сегодня»: у этих правил не должно быть токенов темы страницы
PREVIEW = re.compile(r"\.ld-(preview|tracks|track|panel|today|kicker|streak|goal|count|segs|task|chip|topic|formula|"
                     r"theory|solve|done)\b")


def _visible(html):
    return re.sub(r"<[^>]+>", "", html)


def _umedu(client, monkeypatch, signup=True, contact=""):
    """Лендинг umedu: публичная тема со знаком бренда, флаг umedu2, аноним."""
    monkeypatch.setattr(theme, "THEME", "public")
    monkeypatch.setattr(theme, "LOGO", "/static/img/brand/umedu-mark.svg")
    monkeypatch.setattr(config, "SITE_NAME", "umedu")
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", signup)
    monkeypatch.setattr(config, "CONTACT", contact)
    client.cookies.clear()
    return client.get("/welcome")


def _copy(html):
    """Левая колонка hero: от заголовка до превью."""
    return html.split('class="ld-hero-copy"', 1)[1].split('class="ld-preview-wrap"', 1)[0]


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


def _style(selector):
    """Объявления базового (вне @media) правила с таким селектором: свойство → значение."""
    decls = next(d for media, s, d in _rules(CSS) if not media and s == selector)
    return {name.strip(): value.strip() for name, value in (d.split(":", 1) for d in decls)}


# ------------------------------------------------------------------ страница и тексты
def test_page_opens_with_new_title_and_description(client, monkeypatch):
    response = _umedu(client, monkeypatch)
    assert response.status_code == 200
    # имя сайту добавляет base.html — в блоке title его не дублируем
    assert "<title>%s · umedu</title>" % TITLE in response.text
    assert 'content="%s"' % DESCRIPTION in response.text
    assert STUB not in response.text and "ld-hero-card" not in response.text


def test_hero_promises_classes_and_exams(client, monkeypatch):
    copy = _copy(_umedu(client, monkeypatch).text)
    h1 = re.search(r"<h1>(.*?)</h1>", copy, re.S)
    assert h1 and _visible(h1[1]) == HEADLINE
    eyebrow = re.search(r'<div class="eyebrow ld-eyebrow">(.*?)</div>', copy, re.S)
    assert _visible(eyebrow[1]) == "3–10 классы · ОГЭ и ЕГЭ · 15–30 мин в день"
    assert "Каждый день — короткий план по классу или экзамену" in copy and "Бесплатно и без рекламы." in copy


def test_hero_cta_with_open_signup(client, monkeypatch):
    """1.6.27: три точки входа вместо двух кнопок — ученик (лаймовая карточка), родитель (сначала вопрос
    об аккаунте ребёнка), учитель. Ниже — вход для тех, у кого аккаунт уже есть."""
    copy = _copy(_umedu(client, monkeypatch).text)
    entries = re.findall(r'<a class="ld-entry (ld-cta-\w+)" href="([^"]+)"><b>([^<]+)</b><span>([^<]+)</span></a>', copy)
    assert entries == [
        ("ld-cta-primary", "/join", "Я ученик от 14 лет", "Регистрируешься сам →"),
        ("ld-cta-ghost", "/family/start", "Я родитель ребёнка до 14 лет", "Завести аккаунт ребёнку →"),
        ("ld-cta-ghost", "/signup-teacher", "Я учитель", "Завести класс и выдавать задания →"),
    ]
    assert '<div class="ld-cta ld-entries">' in copy and "Начать бесплатно" not in copy
    assert 'href="/family/new-child"' not in copy            # родителя сначала спрашиваем про аккаунт ребёнка
    note = re.search(r'<p class="ld-cta-note">(.*?)</p>', copy, re.S)
    assert _visible(note[1]) == "Уже есть аккаунт? Войти · Как это устроено ↓"
    assert '<a href="/login">Войти</a>' in copy and '<a href="#how">Как это устроено ↓</a>' in copy


def test_lower_start_block_leads_parent_to_the_question(client, monkeypatch):
    """«Как начать»: шаг «Аккаунт» называет те же три входа, кнопка под шагами ведёт на страницу-вопрос."""
    html = _umedu(client, monkeypatch).text
    steps = html.split('<section class="ld-steps">', 1)[1].split("</section>", 1)[0]
    step = re.search(r"<li><b>Аккаунт\.</b>(.*?)</li>", steps, re.S)[1]
    for name in ("«Я ученик от 14 лет»", "«Я родитель ребёнка до 14 лет»", "«Я учитель»"):
        assert name in _visible(step), name
    assert '<a class="btn" href="/family/start">Аккаунт для ребёнка →</a>' in steps
    assert 'href="/family/new-child"' not in html


def test_closed_signup_keeps_write_button(client, monkeypatch):
    """Регистрация закрыта: /join, /family/new-child и /family/start отвечают 404 — ссылок на них нет,
    три входа и ссылка «Войти» из hero тоже пропадают, остаётся кнопка «Написать»."""
    html = _umedu(client, monkeypatch, signup=False, contact=CONTACT).text
    write = re.search(r'<a class="btn btn-big ld-cta-primary" href="%s" target="_blank" rel="noopener">Написать →</a>'
                      % re.escape(CONTACT), _copy(html))
    assert write
    assert html.count('<a class="ld-solve" href="%s" target="_blank" rel="noopener">Решать →</a>' % CONTACT) == 3
    html = _umedu(client, monkeypatch, signup=False).text                     # закрыто и без контакта
    assert "ld-cta-primary" not in html and html.count('<span class="ld-solve">Решать →</span>') == 3
    for gone in ('href="/join"', 'href="/family/new-child"', 'href="/family/start"', 'href="/signup-teacher"',
                 "ld-cta-ghost", "ld-entry", "ld-entries"):
        assert gone not in html, gone
    assert client.get("/family/start").status_code == 404


def test_lower_blocks_speak_about_class_or_exam(client, monkeypatch):
    text = _visible(_umedu(client, monkeypatch).text)
    for phrase in ("Класс (3–10) или экзамен (ОГЭ/ЕГЭ):", "Класс (3–10) или экзамен (ОГЭ/ЕГЭ).",
                   "по какому классу (3–10) или экзамену (ОГЭ/ЕГЭ)"):
        assert phrase in text, phrase
    for old in ("выбранные экзамены", "ОГЭ или ЕГЭ и предметы", "выбираешь предметы"):
        assert old not in text, old
    assert "Прогноз балла" in text                                   # экзамены никуда не делись


# ------------------------------------------------------------------ превью «Сегодня»
def test_preview_shows_three_tracks(client, monkeypatch):
    html = _umedu(client, monkeypatch).text
    preview = re.search(r'<section class="ld-preview".*?<p class="ld-preview-foot">', html, re.S)[0]
    assert 'role="tablist" aria-label="Класс или экзамен" data-ld-tracks' in preview
    tabs = re.findall(r'<button type="button" class="ld-track" role="tab" id="ld-tab-(\w+)" aria-controls="ld-panel-\1" '
                      r'aria-selected="(true|false)"([^>]*)>([^<]+)</button>', preview)
    assert [(t[0], t[3]) for t in tabs] == [(t[0], t[1]) for t in TRACKS]
    # открыт младший трек: сразу видно, что дело не только в ОГЭ и ЕГЭ
    assert [t[1] for t in tabs] == ["true", "false", "false"]
    assert [t[2].strip() for t in tabs] == ["", 'tabindex="-1"', 'tabindex="-1"']
    panels = re.split(r'<div class="ld-panel" ', preview)[1:]
    assert len(panels) == len(TRACKS)
    for index, (panel, track) in enumerate(zip(panels, TRACKS)):
        key, _, title, name, topic, theory, chips, done, (streak, badge), (now, total) = track
        assert panel.startswith('id="ld-panel-%s" role="tabpanel" aria-labelledby="ld-tab-%s"%s>'
                                % (key, key, "" if index == 0 else " hidden")), key
        text = _visible(panel)
        for expected in ("Сегодня", title, name, topic, theory, *chips, done, "Готово · 3/3",
                         "Цель дня", "%d из %d" % (now, total), "%d дн." % streak):
            assert expected in text, (key, expected)
        assert '<a class="ld-solve" href="/join">Решать →</a>' in panel
        assert '<span class="u2-badge-ico %s on">' % badge in panel
        assert ('role="progressbar" aria-label="Цель дня" aria-valuemin="0" aria-valuemax="%d" aria-valuenow="%d"'
                % (total, now)) in panel
        assert panel.count('<i class="on"></i>') == now and panel.count('<i class=""></i>') == total - now
    # у каждой вкладки свои цифры серии и цели дня
    assert len({(t[8][0], t[9]) for t in TRACKS}) == 3
    assert '<p class="ld-preview-foot">Без рекламы · без монет · на телефоне и ПК</p>' in html


def test_hero_uses_svg_icons_from_macro_library(client, monkeypatch):
    hero = _umedu(client, monkeypatch).text.split('<section class="ld-hero">', 1)[1].split('<section class="ld-roles"', 1)[0]
    assert not PICTOGRAPH.search(hero), PICTOGRAPH.search(hero)[0]
    # предметы — subject_icon с настоящими id предметов и экзаменов (те же, что приходят в /u2/today)
    assert re.findall(r'<span class="u2-sub-ico ([a-z]+)"><svg class="ui-ico"', hero) == [
        "math", "ru", "phys", "geom", "inf", "math"]
    assert hero.count('<path d="M12 6.9C10.6 5.6') == 3                 # раскрытая книга у «Разобраться»
    for _, _, _, _, _, _, _, _, (_, badge), _ in TRACKS:
        assert hero.count('<span class="u2-badge-ico %s on">' % badge) == 1   # значок серии под её число
    assert hero.count("<svg") == 6 + 3 + 3                              # других иконок в hero нет


def test_tabs_script_is_external_file(client, monkeypatch):
    response = _umedu(client, monkeypatch)
    assert "<script>" not in response.text and 'src="/static/js/landing.js' in response.text
    # инлайн запрещён — поэтому скрипт только файлом
    assert re.search(r"script-src ([^;]+);", response.headers["Content-Security-Policy"])[1] == "'self' 'wasm-unsafe-eval'"
    script = client.get("/static/js/landing.js")
    assert script.status_code == 200
    for needle in ('[role="tab"]', "aria-selected", "hidden", "ArrowRight", "ArrowLeft"):
        assert needle in script.text, needle


# ------------------------------------------------------------------ стили
def _tokens():
    """Токены body.umedu-auth по темам: светлая и системная (лендинг), спокойная, новогодняя и ночная
    (кабинет родителя; те же токены — у страницы-вопроса /family/start). Правила применяем по порядку файла."""
    out = {name: {} for name in ("light", "calm", "system", "ny", "dark")}
    for media, selector, decls in _rules(CSS):
        if selector.split(",")[-1].split()[-1:] != ["body.umedu-auth"] or not any(d.startswith("--") for d in decls):
            continue
        themes = (["calm"] if 'data-bg="calm"' in selector else ["ny", "dark"] if 'data-bg="ny"' in selector
                  else ["dark"] if 'data-bg="dark"' in selector else ["system"] if "prefers-color-scheme" in media
                  else ["light"])
        for decl in decls:
            name, value = decl.split(":", 1)
            for theme in themes:
                out[theme][name.strip()] = value.strip()
    return out


def test_entries_and_start_cards_contrast_in_all_themes():
    """Три входа на лендинге и карточки-ответы /family/start берут цвета токенами темы (--text, --muted, --card,
    --line): контраст в ny / calm / dark / system не ниже, чем был у кнопок и подписи, и не ниже 4.5:1."""
    tokens = _tokens()
    assert {k: v["--text"] for k, v in tokens.items()} == {
        "light": "#14112A", "system": "#F1EFFF", "ny": "#F4F6FF", "dark": "#F4F6FF", "calm": "#14112A"}

    def over(top, base):
        return [top[3] * c + (1 - top[3]) * b for c, b in zip(top, base)] + [1.0]

    def rgb(value):                                   # как _color, но понимает короткую запись #fff
        return _color("#" + "".join(ch * 2 for ch in value[1:]) if re.fullmatch(r"#[0-9a-fA-F]{3}", value) else value)

    for theme, t in tokens.items():
        bg, card = rgb(t["--bg"]), over(rgb(t["--card"]), rgb(t["--bg"]))
        text, muted = rgb(t["--text"]), rgb(t["--muted"])
        assert _contrast(text, bg) >= 4.5, theme            # «призрак»-карточка входа на фоне страницы
        assert _contrast(muted, bg) >= 4.5, theme           # её расшифровка и подпись «Уже есть аккаунт?»
        assert _contrast(text, card) >= 4.5, theme          # ответ-карточка /family/start
        assert _contrast(muted, card) >= 4.5, theme
    assert _contrast(_color("#14112A"), _color("#C6FF1A")) >= 7    # лаймовая карточка ученика: тёмный текст
    # у прежних элементов те же пары: кнопка-«призрак» была var(--text) на фоне страницы, подпись — var(--muted)
    for selector in ("body.umedu-auth .ld-hero a.ld-entry.ld-cta-ghost",
                     "body.umedu-auth .ld-hero a.ld-entry.ld-cta-ghost span", "body.umedu-auth .ld-cta-note"):
        assert _style(selector)["color"] in ("var(--text)", "var(--muted)"), selector


def test_hero_typography_and_buttons_in_css():
    fonts = _style("body.umedu-auth .landing")
    assert fonts["--ld-font"] == '"Allo", var(--font)' and "OpenMono" in fonts["--ld-mono"]
    h1 = _style("body.umedu-auth .ld-hero h1")
    assert (h1["font-size"], h1["font-weight"], h1["line-height"], h1["letter-spacing"]) == (
        "clamp(28px, 5.6vw, 42px)", "750", "1.12", "-.025em")
    lead = _style("body.umedu-auth .ld-hero .lead")
    assert (lead["font-size"], lead["line-height"], lead["max-width"]) == ("17px", "1.5", "52ch")
    eyebrow = _style("body.umedu-auth .ld-eyebrow")
    assert (eyebrow["font"], eyebrow["letter-spacing"], eyebrow["color"]) == ("500 12px/1.4 var(--ld-mono)", ".06em", "var(--muted)")
    assert re.search(r"\.eyebrow\s*\{[^}]*text-transform:\s*uppercase", APP_CSS)   # ВЕРХНИЙ РЕГИСТР — общим правилом
    button = _style("body.umedu-auth .ld-hero .ld-cta .btn")
    assert (button["height"], button["border-radius"], button["font-weight"]) == ("48px", "12px", "650")
    primary = _style("body.umedu-auth .ld-hero a.ld-cta-primary")
    assert (primary["background"], primary["color"]) == ("#C6FF1A", "#14112A")
    assert _style("body.umedu-auth .ld-cta-note")["font-size"] == "13px"


def test_entries_in_css():
    """Три входа — карточки не ниже 48 px в одну колонку: подпись и расшифровка переносятся, ничего не обрезается.
    Цвета — те же, что у прежних кнопок и подписи: лайм с тёмным текстом и «призрак» на токенах темы."""
    def has(media, selector, declaration):
        return any(m == media and s == selector and declaration in d for m, s, d in _rules(CSS))

    assert has("", "body.umedu-auth .ld-hero .ld-entries", "grid-template-columns: minmax(0, 1fr)")
    card = _style("body.umedu-auth .ld-entry")
    assert (card["min-height"], card["border-radius"], card["font-family"], card["text-decoration"]) == (
        "48px", "12px", "var(--ld-font)", "none")
    assert card["display"] == "flex" and card["flex-wrap"] == "wrap" and card["justify-content"] == "space-between"
    title = _style("body.umedu-auth .ld-entry b")
    assert (title["font-size"], title["font-weight"]) == ("17px", "650")
    primary = _style("body.umedu-auth .ld-hero a.ld-entry.ld-cta-primary")
    assert (primary["background"], primary["color"]) == ("#C6FF1A", "#14112A")
    assert _style("body.umedu-auth .ld-hero a.ld-entry.ld-cta-primary span")["color"] == "#14112A"
    ghost = _style("body.umedu-auth .ld-hero a.ld-entry.ld-cta-ghost")
    assert ghost["background"] == "transparent" and ghost["border"] == "1px solid var(--line)"
    assert ghost["color"] == "var(--text)"
    assert _style("body.umedu-auth .ld-hero a.ld-entry.ld-cta-ghost span")["color"] == "var(--muted)"
    hover = _style("body.umedu-auth .ld-hero a.ld-entry.ld-cta-ghost:hover")
    assert hover["color"] == "var(--text)" and hover["border-color"] == "var(--link)"   # наведение контраст не меняет
    # ни одна карточка не выходит за колонку: нет фиксированной ширины и запрета переносов
    for _, selector, decls in _rules(CSS):
        if ".ld-entry" in selector:
            assert not [d for d in decls if d.startswith("width:") or "nowrap" in d], selector


def test_preview_card_look_in_css():
    card = _style("body.umedu-auth .ld-preview")
    assert (card["background"], card["color"], card["border-radius"], card["padding"], card["max-width"]) == (
        "#151B3D", "#F4F6FF", "20px", "20px", "440px")
    assert card["border"] == "1px solid rgba(148, 173, 255, .22)"
    assert card["box-shadow"] == "inset 0 1px 0 rgba(255, 255, 255, .08), 0 20px 48px rgba(10, 13, 46, .28)"
    glow = _style("body.umedu-auth .ld-preview-wrap::before")
    assert "radial-gradient(" in glow["background"] and glow["pointer-events"] == "none"
    assert _style("body.umedu-auth .ld-kicker")["font"].startswith("500 11px/")
    assert _style("body.umedu-auth .ld-segs i")["height"] == "8px"
    assert _style("body.umedu-auth .ld-segs i.on")["background"] == "#C6FF1A"
    assert _style("body.umedu-auth .ld-segs i")["background"] == "rgba(148, 173, 255, .18)"
    assert _style("body.umedu-auth .ld-preview-foot")["font-size"] == "12px"


def test_preview_does_not_depend_on_page_theme():
    """Карточка всегда тёмная со светлым текстом: в её правилах нет токенов темы страницы и системной темы."""
    own = [(media, selector, decls) for media, selector, decls in _rules(CSS) if PREVIEW.search(selector)]
    assert len(own) >= 30
    for media, selector, decls in own:
        assert "prefers-color-scheme" not in media, selector
        for decl in decls:
            assert set(re.findall(r"var\(--([\w-]+)", decl)) <= {"ld-font", "ld-mono", "sub"}, (selector, decl)
    assert "ld-hero-card" not in CSS                                        # белая заглушка убрана


def _specificity(selector):
    simple = re.findall(r"[.#:]?[\w-]+", re.sub(r"::[\w-]+", "", selector))
    ids = sum(part.startswith("#") for part in simple)
    classes = sum(part.startswith((".", ":")) for part in simple)
    return ids, classes, len(simple) - ids - classes


def test_solve_button_keeps_dark_text_on_lime():
    """Общее правило «ссылки в превью светлые» специфичнее .ld-solve — кнопку им не перекрасить."""
    candidates = sorted(((_specificity(selector), selector, decls) for _, selector, decls in _rules(CSS)
                         if ".ld-solve" in selector or re.search(r"\.ld-preview a(?![\w.-])", selector)), reverse=True)
    winner = next(c for c in candidates if any(d.startswith("color:") for d in c[2]))
    assert ".ld-solve" in winner[1] and "color: #14112A" in winner[2], winner


def _color(value):
    """#RRGGBB, rgb(r, g, b) или rgba(r, g, b, a) → [r, g, b, a]."""
    if value.startswith("#"):
        return [int(value[i:i + 2], 16) for i in (1, 3, 5)] + [1.0]
    numbers = [float(n) for n in re.findall(r"[\d.]+", value)]
    return numbers[:4] if value.startswith("rgba") else numbers[:3] + [1.0]


def _luminance(rgb):
    linear = [(v / 255) / 12.92 if v / 255 <= .04045 else ((v / 255 + .055) / 1.055) ** 2.4 for v in rgb[:3]]
    return sum(c * w for c, w in zip(linear, (.2126, .7152, .0722)))


def _contrast(first, second):
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + .05) / (low + .05)


def test_preview_text_contrast():
    """Текст карточки и плашек — не ниже 4.5:1 (WCAG AA), основной текст — от 7:1."""

    def over(top, base):
        return [top[3] * c + (1 - top[3]) * b for c, b in zip(top, base)] + [1.0]

    def text(selector):
        return _color(_style(selector)["color"])

    def bg(selector):
        return _color(_style(selector)["background"])

    card = bg("body.umedu-auth .ld-preview")
    task = over(bg("body.umedu-auth .ld-task"), card)
    assert _contrast(text("body.umedu-auth .ld-preview"), card) >= 7
    for selector, base in (("body.umedu-auth .ld-preview-foot", card), ("body.umedu-auth .ld-kicker", card),
                           ("body.umedu-auth .ld-topic", task), ("body.umedu-auth .ld-theory", task),
                           ("body.umedu-auth .ld-track", over(bg("body.umedu-auth .ld-tracks"), card)),
                           ("body.umedu-auth .ld-preview .ld-solve", bg("body.umedu-auth .ld-preview .ld-solve")),
                           ("body.umedu-auth .ld-done", over(bg("body.umedu-auth .ld-done"), task)),
                           ("body.umedu-auth .ld-streak", over(bg("body.umedu-auth .ld-streak"), card))):
        assert _contrast(text(selector), base) >= 4.5, (selector, _contrast(text(selector), base))


def test_narrow_screen_rules():
    def has(media, selector, declaration):
        return any(m == media and s == selector and declaration in d for m, s, d in _rules(CSS))

    assert has("", "body.umedu-auth .ld-tracks", "flex-wrap: nowrap")
    assert has("", "body.umedu-auth .ld-track", "white-space: nowrap")
    assert has("@media (max-width: 1023.98px)", "body.umedu-auth .ld-hero", "grid-template-columns: minmax(0, 1fr)")
    assert has("@media (max-width: 1023.98px)", "body.umedu-auth .ld-hero", "gap: 24px")
    assert has("@media (max-width: 480px)", "body.umedu-auth .ld-hero .ld-cta .btn", "width: 100%")
    assert has("", "body.umedu-auth .ld-hero .ld-entries", "grid-template-columns: minmax(0, 1fr)")


def test_landing_fonts_are_declared_and_present():
    faces = set(re.findall(r'@font-face\s*\{[^}]*font-family:\s*"([^"]+)";[^}]*src:\s*url\("([^"]+)"\)', CSS))
    assert faces == {("Allo", "/static/fonts/Allo-Variable.woff2"), ("OpenMono", "/static/fonts/OpenMono-Regular.woff2"),
                     ("OpenMono", "/static/fonts/OpenMono-Medium.woff2")}
    assert all((ROOT / "app" / path.lstrip("/")).is_file() for _, path in faces)


# ------------------------------------------------------------------ обратная совместимость
def test_landing_without_umedu2_flag_is_untouched(client, monkeypatch):
    monkeypatch.setattr(theme, "THEME", "public")
    monkeypatch.setattr(config, "UMEDU2", False)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    client.cookies.clear()
    html = client.get("/welcome").text
    assert "<h1>Подготовка к ОГЭ между занятиями</h1>" in html
    assert "Подготовка к ОГЭ и ЕГЭ, которая умещается в день" in html
    for new in ("ld-preview", "ld-cta", "data-ld-tracks", "landing.js", "u2-sub-ico", HEADLINE, TITLE):
        assert new not in html, new


def test_landing_layout_in_browser(client, monkeypatch):
    """В браузере: 375 px — hero в одну колонку, табы в одну строку без прокрутки, кнопки во всю ширину;
    карточка одна и та же в светлой и тёмной теме страницы. Страница отдаётся с настоящим CSP."""
    playwright = pytest.importorskip("playwright.sync_api")
    _umedu(client, monkeypatch)

    def serve(route):
        response = client.get(urlsplit(route.request.url).path)
        route.fulfill(status=response.status_code, body=response.content, headers={
            "content-type": response.headers.get("content-type", ""),
            "content-security-policy": response.headers.get("content-security-policy", "")})

    def tabs():
        return page.locator(".ld-tracks").evaluate(
            "el => { const list = el.getBoundingClientRect(); const t = [...el.querySelectorAll('[role=tab]')];"
            " return { rows: new Set(t.map(x => Math.round(x.getBoundingClientRect().top))).size,"
            " fits: el.scrollWidth <= el.clientWidth && t.every(x => { const r = document.createRange();"
            " r.selectNodeContents(x); return r.getBoundingClientRect().right <= list.right; }) }; }")

    def look():
        return page.locator(".ld-preview").evaluate(
            "el => [el, el.querySelector('.ld-panel:not([hidden]) .ld-topic'), el.querySelector('.ld-solve')]"
            ".map(x => getComputedStyle(x).color + ' на ' + getComputedStyle(x).backgroundColor).join(' | ')")

    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome")
        except playwright.Error:
            pytest.skip("Chrome недоступен")
        page = browser.new_page(viewport={"width": 375, "height": 812}, reduced_motion="reduce")
        page.route("**/*", serve)
        page.goto("https://audit.invalid/welcome")
        page.evaluate("document.fonts.ready")

        hero = page.locator(".ld-hero").evaluate(
            "el => ({ columns: getComputedStyle(el).gridTemplateColumns.split(' ').length, gap: getComputedStyle(el).columnGap })")
        assert hero == {"columns": 1, "gap": "24px"}
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        full = page.locator(".ld-hero-copy").evaluate("el => Math.round(el.getBoundingClientRect().width)")
        widths = page.locator(".ld-entry").evaluate_all("els => els.map(el => Math.round(el.getBoundingClientRect().width))")
        assert widths == [full] * 3                                  # три входа во всю ширину колонки
        heights = page.locator(".ld-entry").evaluate_all("els => els.map(el => Math.round(el.getBoundingClientRect().height))")
        assert min(heights) >= 48
        assert page.locator(".ld-entry").evaluate_all("els => els.every(el => el.scrollWidth <= el.clientWidth)")
        assert page.locator(".ld-hero h1").evaluate("el => getComputedStyle(el).fontSize") == "28px"
        for width in (375, 360, 320):
            page.set_viewport_size({"width": width, "height": 812})
            assert tabs() == {"rows": 1, "fits": True}, width
        page.set_viewport_size({"width": 375, "height": 812})

        page.emulate_media(color_scheme="light")
        light = look()
        page.emulate_media(color_scheme="dark")
        assert look() == light == ("rgb(244, 246, 255) на rgb(21, 27, 61) | rgb(184, 195, 230) на rgba(0, 0, 0, 0) | "
                                   "rgb(20, 17, 42) на rgb(198, 255, 26)")

        # табы работают под CSP: клик и стрелки
        page.get_by_role("tab", name="9–10 · ОГЭ/ЕГЭ").click()
        assert page.locator("#ld-panel-g911").is_visible() and not page.locator("#ld-panel-g34").is_visible()
        page.keyboard.press("ArrowLeft")
        assert page.locator("#ld-panel-g58").is_visible()
        assert page.get_by_role("tab", name="5–8 класс").get_attribute("aria-selected") == "true"

        page.set_viewport_size({"width": 1280, "height": 800})
        assert page.locator(".ld-hero h1").evaluate("el => getComputedStyle(el).fontSize") == "42px"
        assert page.locator(".ld-entry.ld-cta-primary").bounding_box()["height"] == 48
        assert page.locator(".ld-preview").bounding_box()["width"] == 440
        # подпись и расшифровка в одной строке на широком экране, в двух — на телефоне
        rows = page.locator(".ld-entry").first.evaluate(
            "el => new Set([el.querySelector('b'), el.querySelector('span')].map(x => Math.round(x.getBoundingClientRect().top))).size")
        assert rows == 1
        browser.close()
