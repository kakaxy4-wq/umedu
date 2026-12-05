"""Темы переводных экзаменов: подписи групп видны в плане и в самооценке, у каждого номера — своё название
(1.6.11): «№1 · Проценты» в теме «Текстовые задачи и проценты», а не «№1 · Все задания»."""
from collections import Counter

import pytest

from test_app import client, login  # noqa: F401 — фикстура TestClient с временной базой

GROUPS = {
    "perevod-9-2027": {
        "Текстовые задачи и проценты": [1, 7, 8, 12],
        "Одночлены и многочлены": [2, 3],
        "Неравенства и числа": [6, 9, 15],
        "Геометрия": [5, 10, 11],
        "Логика и подсчёт": [4, 13, 14],
    },
    "perevod-8-2027": {
        "Текстовые задачи и проценты": [1, 2, 3],
        "Числа и делимость": [4, 5, 6, 7],
        "Неравенства": [8, 13],
        "Геометрия": [9, 10, 11],
        "Логика и таблицы": [12, 14, 15],
    },
}
TITLES = {
    "perevod-9-2027": ["Проценты", "Одночлены", "Многочлены", "Круги Эйлера", "Углы треугольника",
                       "Квадратное неравенство", "Совместная работа", "Путь и скорость", "Деление с остатком",
                       "Теорема Пифагора", "Площадь треугольника", "Вклад под проценты", "Верные утверждения",
                       "Целые числа в промежутке", "Сколько чисел делится"],
    "perevod-8-2027": ["Проценты", "Путь и скорость", "Совместная работа", "Деление с остатком", "Сколько чисел делится",
                       "НОК двух чисел", "Наибольший квадрат", "Квадратное неравенство", "Углы треугольника",
                       "Теорема Пифагора", "Площадь треугольника", "Верные утверждения", "Целые числа в промежутке",
                       "Сумма по таблице", "Выбор по таблице"],
}


@pytest.mark.parametrize("exam_id", ("perevod-9-2027", "perevod-8-2027"))
def test_groups_cover_all_tasks_once(exam_id):
    from app import exam_model as em

    groups = em.load(exam_id).get("groups") or []
    assert groups, f"у {exam_id} нет подписей тем"
    nums = [n for g in groups for n in g["tasks"]]
    assert Counter(nums) == Counter(range(1, 16)), f"{exam_id}: номера должны быть 1–15 ровно по разу"
    assert all(g["name"] != "Все задания" for g in groups)
    assert {g["name"]: sorted(g["tasks"]) for g in groups} == GROUPS[exam_id]


@pytest.mark.parametrize("exam_id", ("perevod-9-2027", "perevod-8-2027"))
def test_every_task_has_its_own_title(exam_id):
    """Своё название у каждого номера, все разные и не совпадают с темами; имя части — не заглушка «Все задания»."""
    from app import exam_model as em

    exam = em.load(exam_id)
    assert exam["themes"] is True, "группы переводного — темы: показываются у номера"
    assert [t["title"] for t in em.tasks(exam)] == TITLES[exam_id]
    assert not set(TITLES[exam_id]) & set(GROUPS[exam_id])
    assert all(p["name"] != "Все задания" for p in exam["parts"]), "имя части не должно светиться ученику вместо темы"


def test_theme_only_for_themed_exams():
    """theme — у переводных; у ОГЭ и ЕГЭ его нет, поэтому их шаблоны выдают прежний HTML."""
    from app.main import app  # noqa: F401 — сначала main: u2_web импортирует его сам
    from app import exam_model as em
    from app import u2_web

    info = u2_web._task_info(em.load("perevod-9-2027"), 1)
    assert info["title"] == "Проценты" and info["theme"] == "Текстовые задачи и проценты"
    assert info["group"] == "Текстовые задачи и проценты" and info["label"] == "№1"
    for exam_id, key in (("oge-math-2026", 9), ("oge-math-2026", 15), ("oge-inf-2026", 1), ("ege-math-profile-2026", 8)):
        got = u2_web._task_info(em.load(exam_id), key)
        assert got["theme"] is None and got["title"], (exam_id, key, got)
    assert u2_web._thresholds(em.load("perevod-9-2027")) == "«3» — от 5, «4» — от 10, «5» — от 13 баллов"


def test_today_and_diag_show_group_names(client, monkeypatch):
    from app import config

    monkeypatch.setattr(config, "UMEDU2", True)
    csrf = login(client, "student")
    assert client.post("/u2/me/grade", data={"csrf": csrf, "grade": 8}, follow_redirects=False).status_code == 303
    r = client.post("/u2/start", data={"csrf": csrf, "exam_id": "perevod-9-2027", "goal": 4},
                    follow_redirects=False)
    assert r.status_code == 303, r.text[:200]

    today = client.get("/u2/today").text
    assert "Все задания" not in today
    assert any(name in today for name in GROUPS["perevod-9-2027"]), today[:500]

    diag = client.get("/u2/diag/perevod-9-2027").text
    assert "Все задания" not in diag
    assert any(name in diag for name in GROUPS["perevod-9-2027"])


def _grade8_exam_path(client, monkeypatch, exam_id="perevod-9-2027", goal=4):
    from app import config

    monkeypatch.setattr(config, "UMEDU2", True)
    csrf = login(client, "student")
    client.post("/u2/me/grade", data={"csrf": csrf, "grade": 8})
    r = client.post("/u2/start", data={"csrf": csrf, "exam_id": exam_id, "goal": goal}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    return csrf


def test_exam_path_shows_title_and_theme_of_every_number(client, monkeypatch):
    """План дня, страница предмета, тренажёр, мини-пробник, ошибки и прогресс: «№1 · Проценты» + тема,
    а не имя группы вместо названия и не «Все задания». Шкала переводного — рабочая, не Рособрнадзора."""
    from app import exam_model as em
    from app import u2_web

    csrf = _grade8_exam_path(client, monkeypatch)
    today = client.get("/u2/today").text
    assert "Все задания" not in today
    assert "№1 · Проценты</h2>" in today, "следующий шаг назван по-человечески"
    assert 'Тема — <b>Текстовые задачи и проценты</b>' in today
    assert '<small class="u2-theme">Текстовые задачи и проценты</small>' in today, "тема — подпись под названием в плане"
    assert '<small class="u2-theme">Одночлены и многочлены</small>' in today
    assert "№2 · Одночлены и многочлены" not in today and "№3 · Одночлены и многочлены" not in today

    subject = client.get("/u2/subject/perevod-9-2027").text
    assert "Все задания" not in subject
    assert '<div class="u2-cells u2-cells-titled">' in subject and "<small>Проценты</small>" in subject
    assert "<small>Квадратное неравенство</small>" in subject and " б.</small>" not in subject
    assert "Текстовые задачи и проценты · сейчас" in subject, "тема у номера в пути к цели"
    assert "Рособрнадзор" not in subject and "Регион может" not in subject
    assert "Отметка — по рабочей шкале umedu: «3» — от 5, «4» — от 10, «5» — от 13 баллов. Это не официальный документ" in subject
    assert "лицея.." not in subject, "двойная точка после источника"

    train = client.get("/u2/train/perevod-9-2027/1?seed=5").text
    assert '<h1 class="u2-h1">№1 · Проценты</h1>' in train
    assert '<p class="th-kicker">Текстовые задачи и проценты</p>' in train, "тема — надзаголовок номера"

    mock = client.get("/u2/mock/perevod-9-2027?seed=5").text
    items = u2_web._mock_items(em.load("perevod-9-2027"), 5)
    for n, _ in items:
        assert "<h2>№%d · %s</h2>" % (n, TITLES["perevod-9-2027"][n - 1]) in mock
    assert mock.count('<p class="th-kicker">') == len(items)

    r = client.post("/u2/train/perevod-9-2027/1", data={"csrf": csrf, "seed": 5, "answer": "___нет___", "hint": 1})
    assert r.status_code == 200
    mistakes = client.get("/u2/mistakes").text
    assert "<h2>№1 · Проценты</h2>" in mistakes and '<p class="th-kicker">Текстовые задачи и проценты</p>' in mistakes
    progress = client.get("/u2/progress").text
    assert "<b>№1</b> Проценты<small>Текстовые задачи и проценты · последняя попытка неверная</small>" in progress


def test_themes_do_not_change_oge_screens(client, monkeypatch):
    """Контроль ОГЭ: у номера ОГЭ нет темы, клетки с баллами, шкала — Рособрнадзор, родителю — номер как раньше."""
    csrf = _grade8_exam_path(client, monkeypatch, exam_id="oge-math-2026")
    client.post("/u2/start", data={"csrf": csrf, "exam_id": "oge-inf-2026", "goal": 5})
    today = client.get("/u2/today").text
    assert 'class="u2-theme"' not in today and "Тема — <b>" not in today
    subject = client.get("/u2/subject/oge-math-2026").text
    assert "u2-cells-titled" not in subject and "<small>1 б.</small>" in subject
    assert "Регион может утвердить свою шкалу" in subject and "рабочей шкале" not in subject
    assert '<p class="th-kicker">Алгебра</p>' not in client.get("/u2/train/oge-math-2026/9?seed=4242").text
    client.post("/u2/train/oge-math-2026/9", data={"csrf": csrf, "seed": 4242, "answer": "424242", "hint": 1})
    from test_app import _parent_token, sid_of

    token = _parent_token(client, sid_of())
    client.cookies.clear()
    parent = client.get("/parent/%s" % token).text
    assert "Что подтянуть: №9." in parent


def test_no_placeholder_part_name_on_any_exam(client, monkeypatch):
    """Ни на одном экране экзаменационного пути нет имени-заглушки «Все задания»: номер всегда назван темой
    (группой) или своим названием — у всех экзаменов каталога, где есть проверяемые на сайте номера."""
    from app import config, exam_model as em
    from app import u2_onsite

    monkeypatch.setattr(config, "UMEDU2", True)
    csrf = login(client, "student")
    checked = 0
    for exam_id in em.all_ids():
        keys = u2_onsite.scoring_keys(exam_id)
        if not keys:
            continue
        client.post("/u2/start", data={"csrf": csrf, "exam_id": exam_id, "goal": 4})
        key = next(k for k in em.points(em.load(exam_id)) if k in keys and u2_onsite.mode_of(exam_id, k) == "gen")
        pages = [client.get(url).text for url in ("/u2/today", "/u2/subjects", "/u2/progress", "/u2/me",
                                                  "/u2/diag/%s" % exam_id, "/u2/subject/%s" % exam_id,
                                                  "/u2/train/%s/%s?seed=5" % (exam_id, key))]
        for page in pages:
            assert "Все задания" not in page, exam_id
        checked += 1
    assert checked >= 15
