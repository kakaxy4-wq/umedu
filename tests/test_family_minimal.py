"""LOW-02: кабинет родителя получает от users только нужные колонки."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from test_account import client  # noqa: F401   # фикстура с отдельной чистой БД


PRIVATE_KEYS = {"password_hash", "parent_token", "notes", "username"}


def test_child_and_children_do_not_return_private_columns(client):
    import manage
    from app import family
    from app.db import connect

    conn = connect()
    pid, err = family.signup(conn, "Мама", "mama-min", "dlinnyi-parol", True)
    assert pid and not err
    sid = manage.create_user(conn, "student", "kid-min", "Петя", "kot-luna-27")
    assert family.link(conn, pid, sid) is None

    one = family.child(conn, pid, sid)
    many = family.children(conn, pid)
    conn.close()

    assert len(many) == 1
    for st in (one, *many):
        assert st["id"] == sid and st["display_name"] == "Петя"
        assert PRIVATE_KEYS.isdisjoint(st)
