"""Школьные форматы и мобильная вёрстка 1.6.48."""
from collections import Counter
from html import escape, unescape
import json
from pathlib import Path
import random
import re

import pytest

from app import challenge, junior, learn_aid, primary, school_formats, try_pool, weekly_check
from app.content.school_format_tasks import PRIMARY, JUNIOR
from app.db import connect
from test_app import client, sid_of  # noqa: F401
from test_challenge_1645 import _prepare, _csrf


ROOT = Path(__file__).resolve().parents[1] / "app"
READING = primary.get_task("gen-lfable-20")
LABEL = {"match": "Соедини пары", "odd": "Найди лишнее", "picture": "Задание по картинке"}


def _fields(task, name="answer"):
    if task["format"] == "match":
        return {f"{name}_{i}": f" {right.upper()} " for i, (_, right) in enumerate(task["pairs"])}
    return {name: task["accept"][0]}


@pytest.mark.parametrize("grade", range(3, 9))
def test_task_http(client, monkeypatch, grade):
    csrf = _prepare(client, monkeypatch, grade)
    sid = sid_of()
    for task in (t for t in PRIMARY + JUNIOR + [READING] if t["grade"] == grade):
        fmt = task["format"]
        tid = task["id"]
        url = f'/u2/p/{task["subject"]}/{tid}'
        assert f'href="{url}"' in client.get(f'/u2/p/{task["subject"]}').text
        page = client.get(url)
        assert page.status_code == 200 and LABEL[fmt] in page.text
        assert not {"pairs", "explain", "accept"} & page.context["task"].keys()
        assert task["explain"] not in unescape(page.text) and "Правильный ответ:" not in page.text
        form = _fields(task)
        if fmt == "match":
            options = page.context["task"]["options"]
            rights = [right for _, right in task["pairs"]]
            assert sorted(options) == sorted(rights) and options != rights
            for i, left in enumerate(page.context["task"]["left"]):
                select = re.search(fr'<select name="answer_{i}" required>(.*?)</select>', page.text, re.S)[1]
                assert [unescape(v) for v in re.findall(r'<option value="([^"]+)">', select)] == options
                assert escape(left) in page.text
            assert task["accept"][0] not in unescape(page.text)
            wrong = {**form, "answer_0": rights[1]}  # одна неверная пара
            second = {"answer": task["accept"][0]}  # скаляр вместо отдельных полей
        elif fmt == "odd":
            assert page.text.count('<button class="jr-choice"') == 4
            wrong = second = {"answer": next(c for c in task["choices"] if c != task["accept"][0])}
        else:
            assert junior.figure_ok(task["figure"]) and task["figure"] in page.text
            if not task["choices"]:
                assert 'name="answer" value=' not in page.text
            wrong = second = {"answer": "не знаю"}
        retry = client.post(url, data={"csrf": csrf, **wrong})
        assert retry.context["res"]["retry"] and not retry.context["res"]["answer"]
        assert task["explain"] not in unescape(retry.text)
        if fmt == "match":
            assert task["accept"][0] not in unescape(retry.text)
            assert retry.text.count('aria-invalid="true"') == 1
            assert 'aria-describedby="answer_0_error"' in retry.text
            assert 'id="answer_0_error">Проверь эту пару' in retry.text
            selected = re.findall(r'<option value="([^"]+)" selected>', retry.text)
            assert [unescape(v) for v in selected] == [rights[1], *rights[1:]]
        hint = client.post(url + "/hint", data={"csrf": csrf})
        assert hint.status_code == 200 and task["explain"] not in unescape(hint.text)
        if fmt == "match":
            assert re.findall(r'<option value="([^"]+)" selected>', hint.text) == selected
            assert 'aria-describedby="answer_0_error"' in hint.text
        reveal = client.post(url, data={"csrf": csrf, **second})
        assert reveal.context["res"]["reveal"] and not reveal.context["res"]["ok"]
        assert escape(task["accept"][0]) in reveal.text
        ok = client.post(url, data={"csrf": csrf, "why": "Проверил по правилу.", **form})
        assert ok.context["res"]["ok"] and "Пояснение сохранено" in ok.text
        with connect() as db:
            assert [r[0] for r in db.execute("SELECT ok FROM primary_attempt WHERE student_id=? AND task_id=? ORDER BY id",
                                             (sid, tid))] == [0, 0, 1]
            assert db.execute("SELECT box FROM primary_review WHERE student_id=? AND task_id=?", (sid, tid)).fetchone()[0] == 0
            assert db.execute("SELECT xp FROM u2_xp_event WHERE student_id=? AND dedupe_key=?",
                              (sid, "school_ok:" + tid)).fetchone()[0] > 0
            note = learn_aid.notes_recent(db, sid, 1)[0]
            assert (note["task_id"], note["text"], note["prompt"]) == (tid, "Проверил по правилу.", task["prompt"])


def test_match_html_hides_solution_before_reveal(client, monkeypatch):
    csrf = _prepare(client, monkeypatch, 4)
    task = primary.get_task("match4-01")
    url = "/u2/p/math/" + task["id"]
    pairs = task["pairs"]
    swapped = [(pairs[0][0], pairs[1][1]), (pairs[1][0], pairs[0][1]), pairs[2]]
    initial = client.get(url).text
    with monkeypatch.context() as change:
        change.setitem(task, "pairs", swapped)
        change.setitem(task, "accept", [school_formats.pair_text(swapped)])
        assert client.get(url).text == initial

    # Перестановка ключа для двух ошибочных строк не должна менять даже скрытые поля и скрипты.
    data = {f"answer_{i}": pairs[2][1] for i in range(3)}
    retry = client.post(url, data={"csrf": csrf, **data})
    assert retry.context["res"]["retry"] and retry.text.count('aria-invalid="true"') == 2
    resumed = client.get(url).text
    monkeypatch.setitem(task, "pairs", swapped)
    monkeypatch.setitem(task, "accept", [school_formats.pair_text(swapped)])
    assert client.get(url).text == resumed
    with connect() as db:
        db.execute("DELETE FROM primary_attempt WHERE student_id=? AND task_id=?", (sid_of(), task["id"]))
    assert client.post(url, data={"csrf": csrf, **data}).text == retry.text


@pytest.mark.parametrize("mod,tid", [(primary, "match4-01"), (junior, "match6-01")])
def test_match_invalid_and_normalized_fields(mod, tid):
    from starlette.datastructures import FormData

    task = mod.get_task(tid)
    rights = [r for _, r in task["pairs"]]
    fields = [(f"a_{i}", "  " + right.upper() + ".") for i, right in enumerate(rights)]
    given, rows = school_formats.form_response(task, FormData(fields), "a", mod.norm)
    assert mod.check(task, given) and not any(row["wrong"] for row in rows)
    for malformed in ([], [("a_1", "чужой вариант")], [fields[1], fields[1]]):
        given, rows = school_formats.form_response(task, FormData([fields[0], *malformed, fields[2]]), "a", mod.norm)
        assert given == "" and not mod.check(task, given)
        assert [r["wrong"] for r in rows] == [False, True, False]
        assert [r["selected"] for r in rows] == [rights[0], None, rights[2]]


def test_star_and_daily_paths(client, monkeypatch):
    csrf = _prepare(client, monkeypatch, 3)
    sid = sid_of()
    with connect() as db:
        primary.set_focus(db, sid, 3, "math", "m3table")
    def solve(tid):
        task = primary.get_task(tid)
        fields = _fields(task) if task.get("format") else {"answer": task["accept"][0]}
        return client.post("/u2/p/math/" + tid, data={"csrf": csrf, **fields})
    def stars():
        with connect() as db:
            return db.execute("SELECT COALESCE(SUM(stars), 0) FROM u2_star_award WHERE student_id=?",
                              (sid,)).fetchone()[0]
    UP2 = {"text": "Уровень темы повышен: 2 из 3", "up": True}
    UP3 = {"text": "Уровень темы повышен: 3 из 3", "up": True}
    # Новые форматы доступны из списка темы, но поток/уровни 3 класса остаются прежними.
    page = client.get("/u2/p/math").text
    assert 'href="/u2/p/math/match3-01"' in page and 'href="/u2/p/math/picture3-01"' in page
    next_id = solve("m3-01").context["res"]["next_id"]
    assert next_id.startswith("gen-mul-")  # как на main: у темы с генератором поток ведёт в генератор
    practice = client.get("/u2/p/math/practice", follow_redirects=False)
    assert practice.status_code == 303
    practice_id = practice.headers["location"].rsplit("/", 1)[-1]
    assert practice_id.startswith("gen-mul-")
    client.post("/u2/today/more", data={"csrf": csrf})
    today = client.get("/u2/today").text
    assert re.search(r'href="/u2/p/math/gen-mul-[^"]+"', today)
    # Как на main: уровень растёт на третьем верном ответе подряд — второй после m3-03, третий после m3-28,
    # и только тогда поток ведёт к заданию со звёздочкой. Сама звёздочка уровень уже не повышает,
    # а звезда за тему выдаётся один раз — после третьего решённого задания темы.
    assert solve("m3-02").context["res"]["topic_level"] is None and stars() == 0
    res = solve("m3-03").context["res"]
    assert res["topic_level"] == UP2 and res["next_id"] == "m3-27" and stars() == 1
    assert solve("m3-04").context["res"]["topic_level"] is None
    assert solve("m3-27").context["res"]["topic_level"] is None
    res = solve("m3-28").context["res"]
    assert res["topic_level"] == UP3 and res["next_id"] == "m3-30"
    assert solve("m3-29").context["res"]["topic_level"] is None
    result = solve("m3-30").context["res"]
    assert result["ok"] and result["topic_level"] is None and result["next_id"] == "m3-27"
    solve("m3-30")
    assert stars() == 1


@pytest.mark.parametrize("tid", ["match4-01", "odd3-02", "picture6-01"])
def test_entry_formats(client, monkeypatch, tid):
    task = primary.get_task(tid) or junior.get_task(tid)
    grade, subject, topic = task["grade"], task["subject"], task["topic"]
    csrf = _prepare(client, monkeypatch, grade)
    mod = primary if grade < 5 else junior
    n = learn_aid.topics_of(mod, grade, subject).index(topic) + 1
    url = f"/u2/entry/{subject}/{n}"
    # Выбрать реальный набор темы, содержащий проверяемую карточку.
    for seed in range(100):
        batch = learn_aid.pick_entry_tasks(mod, grade, subject, topic, random.Random(seed))
        if task in batch:
            break
    assert task in batch
    monkeypatch.setattr(learn_aid, "entry_rng", lambda *args: random.Random(seed))
    page = client.get(url)
    assert page.status_code == 200 and LABEL[task["format"]] in page.text
    data = {"csrf": csrf, "items": page.context["entry_items"], "attempt": 0}
    for i, task_id in enumerate(json.loads(data["items"])):
        t = mod.get_task(task_id)
        if t.get("format"):
            data.update(_fields(t, f"a{i}"))
        else:
            data[f"a{i}"] = t["accept"][0]
    result = client.post(url, data=data)
    assert result.context["res"]["right"] == len(batch)
    if "figure" in task:
        assert task["figure"] in result.text
    assert task["prompt"] in result.text
    if task["format"] == "match":
        i = batch.index(task)
        data["attempt"] = 1
        data[f"a{i}_0"] = task["pairs"][1][1]
        retry = client.post(url, data=data)
        assert retry.context["res"]["right"] == len(batch) - 1
        errors = re.search(r'<ul class="jr-match-errors">(.*?)</ul>', retry.text, re.S)[1]
        assert errors.count("<li>") == 1
        assert f'<b>{task["pairs"][0][0]}</b>: {task["pairs"][1][1]} (неверно)' in errors


def test_separate_pools_and_validation():
    assert Counter(t["format"] for t in PRIMARY + [READING]) == {"match": 6, "odd": 6, "picture": 6}
    for grade in range(3, 9):
        mod = primary if grade < 5 else junior
        for subject in mod.subjects_for(grade):
            key = subject["id"]
            assert all(not t.get("format") for t in challenge._pool_for(grade, key, mod))
            assert all(not t.get("format") for t in weekly_check._subject_pool(grade, key, mod, random.Random(0)))
    for task in PRIMARY + JUNIOR + [READING]:
        assert not try_pool._plain_school(task)
    t = primary.get_task("picture3-01")
    bad = {**t, "figure": "<svg onload='x'/>"}
    assert "figure" not in primary.public(bad)
    for task in [bad, {**PRIMARY[0], "pairs": [("а", "б")]*3}, {**READING, "choices": ["а"]}]:
        with pytest.raises(RuntimeError):
            school_formats.validate(task, primary.norm)


def test_mobile_styles_and_print():
    css = (ROOT / "static/css/u2.css").read_text()
    assert re.search(r'\.jr-choices[^{}]*\{\s*display: grid;', css)
    assert re.search(r'\.jr-choice-label[^{}]*\{\s*display: flex;[^}]*min-height: 48px;', css)
    cert = (ROOT / "templates/certificate.html").read_text()
    assert '@media screen and (max-width: 700px)' in cert and '.challenge-sheet { width: 100%; height: auto;' in cert
    assert 'zoom: 1 !important' in cert and '@page { size: A4 landscape;' in cert
    assert 'class="u2-actions jr-mock-dock"' in (ROOT / "templates/u2/jr_mock.html").read_text()
    chip = re.search(r'\.u2-chip\.jr-level-chip\s*\{([^}]+)', css)[1]
    assert '15px/1.35 var(--body)' in chip
    assert 'color: var(--color-link)' in chip and 'background: var(--color-surface-subtle)' in chip
    def colors(token):
        return re.search(fr'--color-{token}: light-dark\((#\w+), (#\w+)\);', css).groups()
    def luminance(rgb):
        channels = [int(rgb[i:i+2], 16)/255 for i in (1, 3, 5)]
        return sum(weight * (v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4)
                   for weight, v in zip((.2126, .7152, .0722), channels))
    for fg, bg in zip(colors("link"), colors("surface-subtle")):
        a, b = sorted(map(luminance, (fg, bg)))
        assert (b+.05)/(a+.05) >= 4.5


def test_parent_sees_success_and_reason(client, monkeypatch):
    from test_grade3_badge_level import _as_parent
    from test_grade4 import _csrf, _student, _umedu

    _umedu(monkeypatch)
    sid = _student(client, "formy3", grade=3)
    csrf = _csrf(client.get("/u2/today").text)
    for task in (primary.get_task(tid) for tid in ("match3-01", "odd3-01", "picture3-01")):
        result = client.post(f'/u2/p/{task["subject"]}/{task["id"]}',
                             data={"csrf": csrf, "why": "Сравнил ответы.", **_fields(task)})
        assert result.context["res"]["ok"]
    _as_parent(client, 3)
    page = client.get(f"/family/child/{sid}")
    assert page.status_code == 200 and page.text.count("Сравнил ответы.") == 3
    wins = page.text.split("<h2>Последние успехи</h2>")[1].split("</section>")[0]
    for tid in ("match3-01", "odd3-01", "picture3-01"):
        assert primary.get_task(tid)["prompt"] in wins


def test_mobile_layout_in_browser(client, monkeypatch):
    from urllib.parse import urlsplit
    from test_challenge_1645 import _mock_form, _week

    playwright = pytest.importorskip("playwright.sync_api")

    def serve(route):
        response = client.get(urlsplit(route.request.url).path)
        route.fulfill(status=response.status_code, body=response.content, headers={
            key: response.headers[key] for key in ("content-type", "content-security-policy") if key in response.headers})

    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome")
        except playwright.Error:
            pytest.skip("Chrome недоступен")
        csrf = _prepare(client, monkeypatch, 3)
        page = browser.new_page(viewport={"width": 375, "height": 812}, reduced_motion="reduce")
        page.route("**/*", serve)

        def visit(path):
            page.goto("https://audit.invalid" + path)
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        task = primary.get_task("match3-02")
        url = "/u2/p/russian/match3-02"
        form = {**_fields(task), "answer_0": task["pairs"][1][1]}
        client.post(url, data={"csrf": csrf, **form})
        visit(url)
        row = page.locator("label.jr-match-wrong")
        assert row.count() == 1 and row.get_by_text("Проверь эту пару").is_visible()
        assert row.locator("select").input_value() == task["pairs"][1][1]
        assert row.locator("select").bounding_box()["width"] >= 200

        for width in (375, 1280):
            page.set_viewport_size({"width": width, "height": 812})
            for tid in ("match3-02", "odd3-02", "picture3-02"):
                task = primary.get_task(tid)
                visit(f'/u2/p/{task["subject"]}/{tid}')
            visit("/u2/challenge/run")
            assert page.locator(".jr-choice-label").count() > 0
            assert page.locator(".jr-choice-label").evaluate_all(
                "els => els.every(el => el.getBoundingClientRect().height >= 44 && getComputedStyle(el).display === 'flex')")
        form, _ = _mock_form(client, csrf)
        assert client.post("/u2/challenge/run", data=form).status_code == 200
        page.set_viewport_size({"width": 375, "height": 812})
        visit("/u2/challenge/gramota/" + _week())
        assert page.locator(".sheet").evaluate("el => Number(getComputedStyle(el).zoom)") >= .6
        assert page.locator(".c-name").evaluate("el => parseFloat(getComputedStyle(el).fontSize)") >= 20
        page.evaluate("window.print = () => { document.body.dataset.printed = 'yes' }")
        page.get_by_role("button", name="Печать / сохранить PDF").click()
        assert page.locator("body").get_attribute("data-printed") == "yes"
        page.emulate_media(media="print")
        assert page.locator(".cert-tools").is_hidden()
        assert page.locator(".sheet").evaluate("el => el.offsetWidth > 1100 && Number(getComputedStyle(el).zoom) === 1")
        page.emulate_media(media="screen")
        client.post("/logout")
        from app import students
        students._signups.clear()
        r = client.post("/join", data={"name": "Восьмой", "grade": 8, "login": "jun8_browser", "password": "kot-luna-27",
                                       "consent": "1", "age14": "1"}, follow_redirects=False)
        assert r.status_code == 303
        csrf8 = _csrf(client.get("/u2/me").text)
        r = client.post("/u2/start/junior", data={"csrf": csrf8, "grade": 8}, follow_redirects=False)
        assert r.status_code == 303
        visit("/u2/perevod/mock")
        assert page.locator(".jr-mock-dock").evaluate("el => getComputedStyle(el).position") == "static"
        browser.close()
