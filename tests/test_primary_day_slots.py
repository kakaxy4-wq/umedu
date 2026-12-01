"""Слоты плана дня 4 класса: смена темы сохраняет взятые «Ещё», а повторная запись занятого
слота (параллельный запрос) не роняет план — берём задание, которое уже лежит в базе."""
from datetime import date

from test_app import client  # noqa: F401
from test_grade4 import _csrf, _student, _umedu

from app import primary
from app.content import curriculum
from app.db import connect

TODAY = date(2026, 11, 30)


def test_set_focus_keeps_taken_extra_slots(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    sid = _student(client, "yaromir4slots")
    csrf = _csrf(client.get("/u2/today").text)
    with connect() as conn:
        assert len(primary.today_plan(conn, sid, 4)["items"]) == primary.day_goal(4)
    # кнопка «Ещё»: два нажатия — два дополнительных слота
    for _ in range(2):
        more = client.post("/u2/today/more", data={"csrf": csrf}, follow_redirects=False)
        assert more.status_code == 303
    topics = [t["id"] for t in curriculum.topics_for("school_russia", 4, "reading")]
    with connect() as conn:
        assert primary.day_extra(conn, sid, grade=4) == 2
        # базовый слот чтения решён — смена темы его не трогает, счётчик «Ещё» остаётся прежним
        base_reading = conn.execute("SELECT task_id FROM primary_day WHERE student_id = ? AND day = ? AND slot = 2",
                                    (sid, TODAY.isoformat())).fetchone()[0]
        conn.execute("INSERT INTO primary_attempt (student_id, task_id, ok, given, created_at) "
                     "VALUES (?, ?, 1, ?, ?)", (sid, base_reading, "", TODAY.isoformat() + "T12:00:00"))
        current = primary.get_focus_topic(conn, sid, 4, "reading", TODAY)["id"]
        other = next(t for t in topics if t != current)
        assert primary.set_focus(conn, sid, 4, "reading", other, TODAY) is True
        assert primary.day_extra(conn, sid, grade=4) == 2
    # третий «Ещё» уже читательский и нерешённый: его нельзя удалять при смене темы чтения
    assert client.post("/u2/today/more", data={"csrf": csrf}, follow_redirects=False).status_code == 303
    with connect() as conn:
        assert primary.day_extra(conn, sid, grade=4) == 3
        assert primary.today_plan(conn, sid, 4, extra=3)["items"][6]["subject"] == "reading"
        kept = conn.execute("SELECT task_id FROM primary_day WHERE student_id = ? AND day = ? AND slot = 6",
                            (sid, TODAY.isoformat())).fetchone()[0]
        third = next(t for t in topics if t != other)
        assert primary.set_focus(conn, sid, 4, "reading", third, TODAY) is True
        assert conn.execute("SELECT task_id FROM primary_day WHERE student_id = ? AND day = ? AND slot = 6",
                            (sid, TODAY.isoformat())).fetchone()[0] == kept
        assert primary.day_extra(conn, sid, grade=4) == 3


def test_conflicting_slot_insert_keeps_existing_task(client, monkeypatch):  # noqa: F811
    _umedu(monkeypatch)
    sid = _student(client, "yaromir4conflict")
    with connect() as conn:
        first = primary.today_plan(conn, sid, 4, today=TODAY)
        second = primary.today_plan(conn, sid, 4, today=TODAY)
    assert [it["id"] for it in first["items"]] == [it["id"] for it in second["items"]]

    # пока _day_rows читает пустой день, «параллельный запрос» успевает записать слот 1
    conflict = primary.BY_ID["m4-07"]
    real_pick = primary._pick_subject
    inserted = []

    def pick_with_parallel_insert(conn, sid, grade, subj, done, due, focus=None, strict=False):
        task = real_pick(conn, sid, grade, subj, done, due, focus=focus, strict=strict)
        if not inserted:
            inserted.append(True)
            conn.execute("INSERT INTO primary_day (student_id, day, slot, task_id) VALUES (?, ?, ?, ?)",
                         (sid, TODAY.isoformat(), 1, conflict["id"]))
        return task

    monkeypatch.setattr(primary, "_pick_subject", pick_with_parallel_insert)
    with connect() as conn:
        conn.execute("DELETE FROM primary_day WHERE student_id = ? AND day = ?", (sid, TODAY.isoformat()))
        plan = primary.today_plan(conn, sid, 4, today=TODAY)
    assert len(plan["items"]) == primary.day_goal(4)
    assert plan["items"][1]["id"] == conflict["id"]     # вместо выбранного задания — уже лежащее в слоте
    with connect() as conn:
        row = conn.execute("SELECT task_id FROM primary_day WHERE student_id = ? AND day = ? AND slot = ?",
                           (sid, TODAY.isoformat(), 1)).fetchone()
    assert row["task_id"] == conflict["id"]
