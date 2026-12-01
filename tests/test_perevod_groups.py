"""Темы переводных экзаменов: подписи групп видны в плане и в самооценке."""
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


@pytest.mark.parametrize("exam_id", ("perevod-9-2027", "perevod-8-2027"))
def test_groups_cover_all_tasks_once(exam_id):
    from app import exam_model as em

    groups = em.load(exam_id).get("groups") or []
    assert groups, f"у {exam_id} нет подписей тем"
    nums = [n for g in groups for n in g["tasks"]]
    assert Counter(nums) == Counter(range(1, 16)), f"{exam_id}: номера должны быть 1–15 ровно по разу"
    assert all(g["name"] != "Все задания" for g in groups)
    assert {g["name"]: sorted(g["tasks"]) for g in groups} == GROUPS[exam_id]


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
