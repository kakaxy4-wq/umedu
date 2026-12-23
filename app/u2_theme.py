"""Темы оформления раздела /u2 (1.6.24): новогодняя, спокойная, ночная и «как в системе».

Выбор ученика лежит в u2_prefs.bg_theme (app/db.py) и приходит с каждой страницей на <html> (u2/base.html):
data-bg — эффективная тема, data-bg-choice — сам выбор. Пока ученик не выбирал (пусто), действует сезонный
дефолт: с 15 декабря по 14 января включительно — новогодняя, в остальное время — как в системе. Явный выбор
всегда важнее сезона. «Без анимации фона» (u2_prefs.reduce_motion) ставит родитель в своём кабинете.

data-theme на <html> — прежняя светлая/тёмная палитра u2.css (карточки, текст, линии): спокойная и новогодняя
идут с light, ночная — с dark, «как в системе» — без атрибута, палитра следует prefers-color-scheme.
"""
from . import config

THEMES = (
    {"id": "ny", "label": "Новогодняя", "hint": "Сияние и снег", "legacy": "light"},
    {"id": "calm", "label": "Спокойная", "hint": "Светлая, мягкая", "legacy": "light"},
    {"id": "dark", "label": "Ночная", "hint": "Тёмная, для вечера", "legacy": "dark"},
    {"id": "system", "label": "Как в системе", "hint": "Как на устройстве", "legacy": ""},
)
IDS = tuple(t["id"] for t in THEMES)
LEGACY = {t["id"]: t["legacy"] for t in THEMES}
SEASON = ("ny", "system")               # (в сезон, вне сезона)
EMPTY = {"bg_theme": "", "effective_bg": "system", "reduce_motion": False}
FAMILY_COOKIE = "umedu_family_bg"       # тема родителя (/family), пока её выбор хранится в cookie


def in_season(day):
    """Новогодний сезон: 15 декабря — 14 января включительно."""
    return (day.month == 12 and day.day >= 15) or (day.month == 1 and day.day <= 14)


def seasonal_default(today=None):
    """Тема для того, кто ещё ничего не выбирал."""
    return SEASON[0] if in_season(today or config.today()) else SEASON[1]


def effective(stored, today=None):
    """Явный выбор (если это тема из списка) важнее сезона."""
    return stored if stored in IDS else seasonal_default(today)


def get_prefs(conn, sid, today=None):
    """Сохранённая тема, эффективная тема и флаг «без анимации» ученика."""
    row = conn.execute("SELECT bg_theme, reduce_motion FROM u2_prefs WHERE student_id = ?", (sid,)).fetchone()
    stored = (row["bg_theme"] if row else "") or ""
    return {"bg_theme": stored, "effective_bg": effective(stored, today),
            "reduce_motion": bool(row and row["reduce_motion"])}


def context(conn, sid, today=None):
    """Для шаблонов (u2/base.html): темы с подписями и текущая. Без ученика (страница преподавателя о классе) —
    только сезонный дефолт: u2_effective_bg и u2_data_theme, без выбора."""
    prefs = get_prefs(conn, sid, today) if sid else dict(EMPTY, effective_bg=seasonal_default(today))
    return {"u2_themes": THEMES, "u2_bg_theme": prefs["bg_theme"], "u2_effective_bg": prefs["effective_bg"],
            "u2_data_theme": LEGACY[prefs["effective_bg"]], "u2_reduce_motion": prefs["reduce_motion"]}


def family_context(cookie_value, today=None):
    """Тема родителя из cookie: явный выбор важнее сезонного дефолта (как у ученика)."""
    stored = cookie_value if cookie_value in IDS else ""
    return {"family_themes": THEMES, "family_bg_theme": stored,
            "family_effective_bg": effective(stored, today),
            "family_data_theme": LEGACY[effective(stored, today)]}


def set_bg_theme(conn, sid, theme):
    """Запомнить выбор ученика. Тема не из списка — ValueError. Минуты и «без анимации» не трогает."""
    if theme not in IDS:
        raise ValueError("Такой темы нет")
    with conn:
        conn.execute("INSERT INTO u2_prefs (student_id, bg_theme) VALUES (?, ?) "
                     "ON CONFLICT(student_id) DO UPDATE SET bg_theme = excluded.bg_theme", (sid, theme))


def set_reduce_motion(conn, sid, on):
    """«Без анимации фона»: 1 или 0. Минуты и тему не трогает."""
    with conn:
        conn.execute("INSERT INTO u2_prefs (student_id, reduce_motion) VALUES (?, ?) "
                     "ON CONFLICT(student_id) DO UPDATE SET reduce_motion = excluded.reduce_motion", (sid, 1 if on else 0))
