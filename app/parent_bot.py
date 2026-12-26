"""Отчёт родителю в Telegram раз в неделю.

Включается двумя настройками: CQ_TELEGRAM_TOKEN (бот из @BotFather) и CQ_PARENT_BOT=1. Флаг отдельный, потому что
бот читает входящие сообщения (getUpdates): если тот же токен ещё где-то читает обновления, они начнут их отнимать
друг у друга.

Подключение: в кабинете родителя кнопка «Подключить Telegram» выдаёт одноразовую ссылку t.me/<бот>?start=<код>
(живёт час). Родитель жмёт «Start» — бот запоминает его чат. /stop или кнопка в кабинете — отключить.
Отчёт уходит по воскресеньям в 19:00 вместе со сводкой преподавателю (weekly.scheduler); отправка отмечается в
settings, чтобы не повторяться после перезапуска.
"""
import asyncio
import html
import json
import logging
import random
import secrets
import time
import urllib.request
from datetime import datetime, timedelta

from . import config, forecast, game, students, weekly, weak_topics
from .db import connect, get_setting, set_setting

log = logging.getLogger("codequest.parent_bot")

CODE_TTL = timedelta(hours=1)
POLL_TIMEOUT = 25
# Пауза после неудачного опроса: 30 с, дальше вдвое до 10 минут (плюс немного случайности), после успеха — снова 30 с.
BACKOFF_START = 30
BACKOFF_MAX = 600
_me = {}
_last_error = {"error": ""}               # последняя ошибка Bot API — для сводного предупреждения опроса

BOT_NAME = "umedu · Отчёты родителям"
BOT_SHORT_DESCRIPTION = "Еженедельные отчёты о занятиях ребёнка на umedu.ru. Подключается из кабинета родителя."
BOT_DESCRIPTION = (
    "Бот сервиса umedu.ru (школьная программа 3–11 классов, ОГЭ и ЕГЭ).\n\n"
    "Раз в неделю по воскресеньям присылает короткий отчёт о занятиях ребёнка: "
    "сколько дней он занимался, какие темы разобрал и где нужна помощь.\n\n"
    "Чтобы подключить уведомления, откройте кабинет родителя на umedu.ru/family "
    "и нажмите «Подключить Telegram»."
)
BOT_COMMANDS = [
    {"command": "start", "description": "Подключить или проверить уведомления"},
    {"command": "help", "description": "Как работает бот"},
    {"command": "stop", "description": "Отключить еженедельные отчёты"},
]


def enabled():
    return config.PARENT_BOT and bool(config.TELEGRAM_TOKEN)


def _cabinet_url(path="/family"):
    base = (config.BASE_URL or "https://umedu.ru").rstrip("/")
    return base + path


def _cabinet_markup(path="/family", label="Открыть кабинет родителя"):
    return {"inline_keyboard": [[{"text": label, "url": _cabinet_url(path)}]]}


def call(method, quiet=False, **params):
    """Запрос к Bot API. None — если не получилось (ошибка не должна ронять сайт; токен в лог не пишем).

    quiet=True — ошибку не логировать: её учитывает вызывающий (опрос getUpdates считает неудачи подряд сам).
    """
    url = "https://api.telegram.org/bot%s/%s" % (config.TELEGRAM_TOKEN, method)
    req = urllib.request.Request(url, data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=params.get("timeout", 0) + 15).read())
    except Exception as e:
        _last_error["error"] = "%s %s" % (type(e).__name__, getattr(e, "code", "") or "")
        if not quiet:
            log.warning("telegram %s failed: %s", method, _last_error["error"].strip())
        return None


def setup_profile():
    """Заполнить имя, описание и команды бота через Telegram Bot API. Ошибка сети не роняет старт."""
    calls = (
        ("setMyName", {"name": BOT_NAME}),
        ("setMyShortDescription", {"short_description": BOT_SHORT_DESCRIPTION}),
        ("setMyDescription", {"description": BOT_DESCRIPTION}),
        ("setMyCommands", {"commands": BOT_COMMANDS}),
    )
    ok_all = True
    for method, params in calls:
        try:
            r = call(method, quiet=True, **params)
            if not (r and r.get("ok")):
                ok_all = False
        except Exception:
            ok_all = False
    return ok_all


def send(chat_id, text, reply_markup=None):
    params = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup:
        params["reply_markup"] = reply_markup
    r = call("sendMessage", **params)
    return bool(r and r.get("ok"))


def bot_username():
    if "username" not in _me:
        r = call("getMe")
        if r and r.get("ok"):
            _me["username"] = r["result"]["username"]
    return _me.get("username")


def _link(username, code):
    return {"web": "https://t.me/%s?start=%s" % (username, code),
            "app": "tg://resolve?domain=%s&start=%s" % (username, code),
            "username": username}


def active_link(fam):
    """Ссылка, выданная родителю в кабинете, пока код свежий и чат ещё не подключён; иначе None.

    Код проверяется раньше обращения к Telegram: без свежего кода страница кабинета не ждёт сеть.
    """
    if fam["tg_chat_id"] or not fam.get("tg_code") or not fam.get("tg_code_at"):
        return None
    if datetime.fromisoformat(fam["tg_code_at"]) < config.now() - CODE_TTL:
        return None
    username = bot_username()
    return _link(username, fam["tg_code"]) if username else None


def new_link(conn, pid):
    """Одноразовая ссылка на бота для родителя pid или None, если бот недоступен. Вызывать внутри `with conn:`."""
    username = bot_username()
    if not username:
        return None
    code = secrets.token_urlsafe(12)
    conn.execute("UPDATE parents SET tg_code = ?, tg_code_at = ? WHERE id = ?", (code, game.now_iso(), pid))
    return _link(username, code)


def disconnect(conn, pid):
    conn.execute("UPDATE parents SET tg_chat_id = NULL, tg_code = NULL WHERE id = ?", (pid,))


def _help_text():
    url = html.escape(_cabinet_url("/family"))
    site = html.escape(config.SITE_NAME)
    return (
        f"<b>{site} · отчёты родителям</b>\n\n"
        "По воскресеньям в 19:00 присылаю короткую сводку о занятиях ребёнка "
        "(3–11 классы, ОГЭ и ЕГЭ): сколько дней занимался, что разобрал и где нужна помощь.\n\n"
        "<b>Команды:</b>\n"
        "• /start — подключить или проверить уведомления\n"
        "• /help — как работает бот\n"
        "• /stop — отключить еженедельные отчёты\n\n"
        f"Кабинет родителя: <a href=\"{url}\">{url}</a>"
    )


def handle(conn, update):
    """Одно обновление от Telegram → (chat_id, HTML-ответ) или None. Отвечаем только в личных чатах."""
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    if chat.get("type") != "private" or "id" not in chat:
        return None
    cid, text = str(chat["id"]), (msg.get("text") or "").strip()
    url = html.escape(_cabinet_url("/family"))

    if text.startswith("/start ") and text[7:].strip():
        code = text[7:].strip()
        row = conn.execute(
            "SELECT id, display_name, tg_code_at FROM parents WHERE tg_code = ? AND active = 1",
            (code,),
        ).fetchone()
        if not row or datetime.fromisoformat(row["tg_code_at"]) < config.now() - CODE_TTL:
            return cid, (
                "<b>Ссылка устарела</b>\n\n"
                "Одноразовая ссылка действует один час. Откройте кабинет родителя "
                f"<a href=\"{url}\">{url}</a> и нажмите «Подключить Telegram» ещё раз."
            )
        with conn:
            conn.execute("UPDATE parents SET tg_chat_id = NULL WHERE tg_chat_id = ?", (cid,))
            conn.execute("UPDATE parents SET tg_chat_id = ?, tg_code = NULL WHERE id = ?", (cid, row["id"]))
        name = html.escape(row["display_name"])
        return cid, (
            f"<b>Готово, {name}! Уведомления подключены.</b>\n\n"
            "Каждое воскресенье вечером пришлю короткий отчёт о занятиях ребёнка: "
            "сколько дней он занимался, какие темы прошёл и где нужна поддержка.\n\n"
            "Подсказка по командам — /help, отключить отчёты — /stop."
        )

    if text == "/start":
        linked = conn.execute(
            "SELECT display_name FROM parents WHERE tg_chat_id = ? AND active = 1", (cid,)
        ).fetchone()
        if linked:
            name = html.escape(linked["display_name"])
            return cid, (
                f"<b>{name}, уведомления уже работают.</b>\n\n"
                "Отчёт приходит по воскресеньям в 19:00. "
                "Если нужно отключить рассылку, нажмите /stop. Подробности — /help."
            )
        return cid, (
            f"<b>Здравствуйте! Это бот {html.escape(config.SITE_NAME)}.</b>\n\n"
            "Я присылаю родителям короткий еженедельный отчёт о занятиях ребёнка.\n"
            f"Чтобы подключить уведомления, откройте кабинет родителя <a href=\"{url}\">{url}</a> "
            "и нажмите «Подключить Telegram»."
        )

    if text == "/help":
        return cid, _help_text()

    if text == "/stop":
        with conn:
            n = conn.execute("UPDATE parents SET tg_chat_id = NULL WHERE tg_chat_id = ?", (cid,)).rowcount
        if n:
            return cid, (
                "<b>Отчёты отключены.</b>\n\n"
                f"Вернуть уведомления можно в любой момент в кабинете родителя: <a href=\"{url}\">{url}</a>"
            )
        return cid, (
            "Отчёты сейчас не подключены. "
            f"Если захотите включить их, откройте кабинет родителя: <a href=\"{url}\">{url}</a>"
        )

    return cid, (
        f"Я присылаю родителям еженедельный отчёт о занятиях на {html.escape(config.SITE_NAME)}.\n"
        f"Подключить уведомления можно в кабинете родителя: <a href=\"{url}\">{url}</a>\n"
        "Список команд — /help."
    )


def poll_once(conn):
    """Забрать новые сообщения и ответить. Номер последнего обновления — в settings."""
    offset = int(get_setting(conn, "tg_offset") or 0)
    r = call("getUpdates", quiet=True, offset=offset, timeout=POLL_TIMEOUT, allowed_updates=["message"])
    if not r or not r.get("ok"):
        if r is not None:                  # Telegram ответил, но не ok (например, 409 — токен читает кто-то ещё)
            _last_error["error"] = "api %s %s" % (r.get("error_code", ""), r.get("description", ""))
        return False
    for u in r["result"]:
        with conn:
            set_setting(conn, "tg_offset", str(u["update_id"] + 1))
        try:
            reply = handle(conn, u)
            if reply:
                send(reply[0], reply[1], reply_markup=_cabinet_markup())
        except Exception:
            log.exception("telegram update failed")
    return True


def next_delay(failures):
    """Пауза перед следующей попыткой после failures неудач подряд (failures >= 1)."""
    base = min(BACKOFF_MAX, BACKOFF_START * 2 ** (failures - 1))
    return base + random.uniform(0, base / 10)


def should_warn(failures):
    """Предупреждаем на 1-й, 2-й, 4-й, 8-й… неудаче подряд, чтобы долгий сбой сети не засорял журнал."""
    return failures & (failures - 1) == 0


async def poller():
    try:
        await asyncio.to_thread(setup_profile)
    except Exception:
        pass
    failures = 0
    while True:
        conn = connect()
        try:
            ok = await asyncio.to_thread(poll_once, conn)
        except Exception:
            log.exception("telegram poll failed")
            ok = False
        finally:
            conn.close()
        if ok:
            if failures:
                log.info("telegram getUpdates снова работает после %d неудач подряд", failures)
            failures = 0
            continue
        failures += 1
        delay = next_delay(failures)       # сеть или токен — не долбим API
        if should_warn(failures):
            log.warning("telegram getUpdates failed (%d подряд): %s; повтор через %d с",
                        failures, _last_error["error"].strip() or "unknown", delay)
        await asyncio.sleep(delay)


def _plural(n, one, few, many):
    return weekly._plural(n, one, few, many)


def _weak_lines(data):
    """Что стоит повторить и что ждёт повторения — одна-две строки о слабых темах школьника 3–8 класса
    (weak_topics.view: те же темы, что в блоке кабинета). Тем нет — пустой список, отчёт как раньше."""
    if not data or not data["topics"]:
        return []
    names, rest = weak_topics.telegram_topics(data)
    line = "• Стоит повторить: " + ", ".join(html.escape(n) for n in names)
    if rest == 1:
        line += ", и ещё одна тема."
    elif rest:
        line += ", и ещё %s." % _plural(rest, "тема", "темы", "тем")
    else:
        line += "."
    lines = [line]
    n = data["waiting"]
    if n == 1:
        lines.append("• Ждёт повторения 1 задание — повтор придёт в плане дня.")
    elif n:
        lines.append("• Ждут повторения %s — повторы придут в плане дня." % _plural(n, "задание", "задания", "заданий"))
    return lines


def child_text(conn, w):
    st = w["student"]
    name = html.escape(st["display_name"])
    lines = [f"<b>{name}</b>"]
    child_url = html.escape(_cabinet_url("/family/child/%d" % st["id"]))

    if students.is_primary_grade(st.get("grade")) or students.is_junior_path(st):
        n, ok = w.get("primary_n") or 0, w.get("primary_ok") or 0
        label = "Младший путь" if students.is_junior_path(st) else "Начальная школа"
        if not n:
            lines.append("На этой неделе заданий ещё не было. Пары коротких заданий в день уже достаточно.")
        else:
            lines.append("• %s, %s класс: %s, верно %d." % (
                label, html.escape(str(st["grade"])), _plural(n, "задание", "задания", "заданий"), ok))
        # 1.6.35: слабые темы — где ошибки повторяются и что ждёт повторения; тем нет — строк не будет
        lines.extend(_weak_lines(weak_topics.view(conn, st)))
        lines.append(f'<a href="{child_url}">Открыть в кабинете</a>')
        return "\n".join(lines)

    if not w["days"]:
        lines.append("На этой неделе занятий не было. 10–15 минут в день хватает: откройте «План на сегодня».")
    else:
        lines.append("• Дней с занятиями: %d из 7" % w["days"])
        if w["tasks"]:
            lines.append("• Решено задач по программированию: %d" % w["tasks"])
        if w["oge"]:
            lines.append("• Тренажёр ОГЭ: %s" % _plural(w["oge"], "вариант", "варианта", "вариантов"))
        if w["ru"][0]:
            lines.append("• Русский: %s, верно %d%%" % (_plural(w["ru"][0], "ответ", "ответа", "ответов"), w["ru"][1]))
        if w["lessons"]:
            lines.append("• Пройдены уроки: " + html.escape(", ".join(map(str, w["lessons"]))))
        for cid, right, total in w["checks"]:
            lines.append("• Проверка: %d из %d" % (right, total))
    if w["fc"]:
        lines.append("• Прогноз ОГЭ по информатике: " + html.escape(forecast.report_points(w["fc"])))
    lines.append(f'<a href="{child_url}">Открыть в кабинете</a>')
    return "\n".join(lines)


def _truncate_html_blocks(blocks, limit=4000):
    """Собрать блоки через пустую строку, не обрывая HTML-теги посередине."""
    out = []
    size = 0
    for block in blocks:
        sep = 2 if out else 0
        if size + sep + len(block) <= limit - 20:
            out.append(block)
            size += sep + len(block)
        else:
            out.append("<i>Полная сводка — в кабинете родителя.</i>")
            break
    return "\n\n".join(out)


def report(conn, pid, today=None):
    """Текст отчёта для родителя (HTML) или None, если детей нет."""
    from . import family
    today = today or config.today()
    since = (today - timedelta(days=6)).isoformat()
    kids = family.children(conn, pid)
    if not kids:
        return None
    head = "<b>%s · неделя %s – %s</b>" % (
        html.escape(config.SITE_NAME),
        (today - timedelta(days=6)).strftime("%d.%m"),
        today.strftime("%d.%m"),
    )
    blocks = [head] + [child_text(conn, weekly.student_week(conn, st, since)) for st in kids]
    return _truncate_html_blocks(blocks, limit=4000)


def send_reports(conn):
    """Разослать отчёты всем подключённым родителям. Возвращает число отправленных."""
    sent = 0
    markup = _cabinet_markup()
    for p in conn.execute("SELECT id, tg_chat_id FROM parents WHERE tg_chat_id IS NOT NULL AND active = 1").fetchall():
        text = report(conn, p["id"])
        if text and send(p["tg_chat_id"], text, reply_markup=markup):
            sent += 1
        time.sleep(0.05)                   # лимит Telegram — 30 сообщений в секунду
    return sent


def send_if_due():
    if not enabled():
        return False
    conn = connect()
    try:
        now = config.now()
        if not weekly.due(now, get_setting(conn, "parent_weekly_sent")):
            return False
        with conn:
            set_setting(conn, "parent_weekly_sent", weekly.week_key(now.date()))
        send_reports(conn)
        return True
    finally:
        conn.close()
