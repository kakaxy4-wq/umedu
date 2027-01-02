"""Физика 7 класса на младшем пути: плотность и закон Гука."""
import re

from app import config, junior, theory
from test_app import client  # noqa: F401
from test_primary import _child


def _umedu(monkeypatch):
    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)


def _login_child(client, login_name, password="kot-luna-27"):
    client.cookies.clear()
    r = client.post("/login", data={"username": login_name, "password": password}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r


def test_grade7_physics_subjects_and_topics(monkeypatch):
    from app import school_assign
    _umedu(monkeypatch)

    assert [s["id"] for s in junior.subjects_for(7)] == ["math", "phys", "russian", "inf", "eng", "bio", "geo", "hist", "lit", "soc"]
    for g in (5, 6):
        assert "phys" not in [s["id"] for s in junior.subjects_for(g)]
    assert [s["id"] for s in junior.subjects_for(8)] == ["math", "geom", "phys", "chem", "russian", "inf", "eng"]

    phys7 = junior.tasks_for(7, "phys")
    assert len(phys7) == 40
    topics = list(dict.fromkeys(t["topic"] for t in phys7))
    assert topics == ["Плотность вещества", "Сила упругости. Закон Гука"]
    for topic in topics:
        block = [t for t in phys7 if t["topic"] == topic]
        assert len(block) == 20
        assert {t["grade"] for t in block} == {7}
        assert {t["subject"] for t in block} == {"phys"}

    keys = junior.topic_keys(7, "phys")
    assert keys["Плотность вещества"] == 1
    assert keys["Сила упругости. Закон Гука"] == 2
    for n, topic in enumerate(topics, 1):
        item = theory.get("jr-phys-7", n)
        assert item is not None
        assert item["status"] == "verified"
        assert item["topic"] == topic

    catalog = {s["id"]: s for s in school_assign.catalog(7)}
    assert "phys" in catalog
    assert catalog["phys"]["topics"] == topics


def test_grade7_physics_answers_and_expr():
    phys7 = junior.tasks_for(7, "phys")
    assert phys7
    for t in phys7:
        assert junior.check(t, t["accept"][0]), t["id"]
        assert not junior.check(t, ""), t["id"]
        if "expr" in t:
            got = junior._arith(t["expr"])
            ok = False
            for a in t["accept"]:
                s = str(a).replace(",", ".").replace("−", "-").replace("–", "-")
                try:
                    if abs(float(got) - float(s)) < 1e-9:
                        ok = True
                        break
                except ValueError:
                    if str(got) == str(a):
                        ok = True
                        break
            assert ok, (t["id"], t["expr"], got, t["accept"])


def test_grade7_physics_pages_and_entry(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    _child(client, 7, "fiz7", "Федя")
    _child(client, 5, "fiz5", "Петя")

    _login_child(client, "fiz7")
    page = client.get("/u2/p/phys")
    assert page.status_code == 200
    assert "Плотность вещества" in page.text
    assert "Сила упругости. Закон Гука" in page.text

    entry1 = client.get("/u2/entry/phys/1")
    assert entry1.status_code == 200
    assert "Плотность вещества" in entry1.text

    entry2 = client.get("/u2/entry/phys/2")
    assert entry2.status_code == 200
    assert "Сила упругости. Закон Гука" in entry2.text

    today = client.get("/u2/today").text
    assert "Физика" in today

    subjects = client.get("/u2/subjects").text
    assert "Физика" in subjects

    _login_child(client, "fiz5")
    miss = client.get("/u2/p/phys")
    assert miss.status_code == 404
