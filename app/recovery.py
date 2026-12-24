"""Код восстановления доступа: запасной вход, когда пароль забыт, а почты для письма нет.

Ученик с 14 лет, преподаватель и родитель создают код заранее в кабинете; показываем его один раз, в базе —
только хеш (pbkdf2, как у пароля) и даты. Новый код заменяет старый. Забыл пароль — вводит логин, код и новый
пароль на /forgot: пароль меняется, все сеансы закрываются, код расходуется. Ребёнку младше 14 лет, за которого
отвечает родитель, код не нужен: пароль ему меняет родитель в своём кабинете.
"""
import re
import secrets
import time

from . import auth, config

USER, PARENT = "user", "parent"
ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"   # без 0/O и 1/I: код записывают от руки и диктуют по телефону
GROUP, GROUPS = 4, 3                             # XXXX-XXXX-XXXX — 60 бит; перебор закрыт лимитом попыток
FRESH_TTL = 600                                  # столько секунд можно показать только что созданный код
MIN_PASSWORD = {USER: 6, PARENT: 8}              # как при регистрации ученика и заведении кабинета родителя
_TABLE = {USER: ("user_recovery_code", "user_id"), PARENT: ("parent_recovery_code", "parent_id")}
ACTION = {USER: "/account/recovery-code", PARENT: "/family/recovery-code"}   # куда отправляет форма карточки
MISMATCH = "Логин или код не подходят."          # единый ответ /forgot: есть ли такой логин, не показываем
_fresh = {}                                      # nonce → (kind, id, код, до какого момента): в адресе страницы только nonce
_DUMMY = auth.hash_password("no-such-code")      # нет аккаунта или кода — сверяем с ним: ответ одинаков и по времени
# кодированные разделители и якорь в next не нужны: прокси/браузер может развернуть их в «//чужой-сайт»,
# а «?rc=» после «#» уже не станет параметром; %25 — двойное кодирование (%252f и друзья)
_BAD_NEXT = re.compile(r"(?i)%2f|%5c|%0[ad09]|%25|#")


def normalize(code):
    """Код без дефисов и пробелов, заглавными: как его ни записали в форме."""
    return re.sub(r"[^A-Z0-9]", "", str(code or "").upper())[:64]


def generate():
    return "".join(secrets.choice(ALPHABET) for _ in range(GROUP * GROUPS))


def format_code(raw):
    return "-".join(raw[i:i + GROUP] for i in range(0, len(raw), GROUP))


def _purge_fresh():
    now = time.monotonic()
    for nonce, row in list(_fresh.items()):
        if row[3] < now:
            _fresh.pop(nonce, None)


def issue(conn, kind, owner_id):
    """Создать код: старый перестаёт действовать. Возвращает (код, nonce) — по nonce код покажем один раз."""
    code = generate()
    table, col = _TABLE[kind]
    with conn:
        conn.execute("INSERT INTO %s (%s, code_hash, created_at, used_at) VALUES (?, ?, ?, NULL) "
                     "ON CONFLICT(%s) DO UPDATE SET code_hash = excluded.code_hash, "
                     "created_at = excluded.created_at, used_at = NULL" % (table, col, col),
                     (owner_id, auth.hash_password(code), config.now().isoformat(timespec="seconds")))
    _purge_fresh()
    nonce = secrets.token_urlsafe(24)
    _fresh[nonce] = (kind, owner_id, format_code(code), time.monotonic() + FRESH_TTL)
    return code, nonce


def take_fresh(kind, owner_id, nonce):
    """Код для показа после создания: один раз, только тому, кто его создал, и пока не истёк срок.
    Чужой nonce не расходуем: иначе тот, кто его подсмотрел, лишил бы владельца показа кода."""
    nonce = str(nonce) if nonce else ""
    row = _fresh.get(nonce)
    if not row or row[0] != kind or row[1] != owner_id or row[3] < time.monotonic():
        return None
    _fresh.pop(nonce, None)
    return row[2]


def allowed(conn, kind, owner_id):
    """Можно ли создавать код. Нет — ребёнку младше 14 лет с привязанным родителем: пароль меняет родитель."""
    if kind != USER:
        return True
    row = conn.execute("SELECT minor FROM users WHERE id = ?", (owner_id,)).fetchone()
    if not row or not row["minor"]:
        return True
    return not conn.execute("SELECT 1 FROM parent_children WHERE student_id = ?", (owner_id,)).fetchone()


def block(conn, request, kind, owner_id):
    """Для карточки «Код восстановления»: fresh — только что созданный код, created_at — действующий."""
    table, col = _TABLE[kind]
    ok = allowed(conn, kind, owner_id)
    row = conn.execute("SELECT created_at FROM %s WHERE %s = ? AND used_at IS NULL" % (table, col),
                       (owner_id,)).fetchone() if ok else None
    return {"allowed": ok, "created_at": row[0] if row else None,
            "fresh": take_fresh(kind, owner_id, request.query_params.get("rc")) if ok else None}


def context(conn, request, kind, owner_id, next_path, csrf):
    """Переменные для карточки «Код восстановления» (account/_recovery_code.html): данные, адрес формы,
    токен и страница, на которую вернуться после создания. Классы оформления задаёт сама страница."""
    return {"rc": block(conn, request, kind, owner_id), "rc_action": ACTION[kind], "rc_next": next_path,
            "rc_csrf": csrf}


def local_next(raw, default, allowed=()):
    """Адрес возврата — только свой сайт: путь начинается с «/», но не с «//чужой-сайт» (как u2_web._local_next).
    Кодированные разделители, двойное кодирование, управляющие символы и якорь тоже отвергаем.
    allowed — страницы, где есть карточка кода: свой путь мимо них не покажет одноразовый код, поэтому
    ведём на страницу по умолчанию. Возвращаем с «?» или «&» в конце — осталось дописать параметр."""
    raw = str(raw or "").strip()
    if (not raw.startswith("/") or raw.startswith("//") or "\\" in raw
            or any(ord(ch) < 33 for ch in raw) or _BAD_NEXT.search(raw)
            or (allowed and raw.split("?", 1)[0] not in allowed)):
        raw = default
    return raw + ("&" if "?" in raw else "?")


def start(conn, kind, owner_id, next_path, default, allowed=()):
    """POST «Создать код»: создаёт код и возвращает адрес возврата — на ту же страницу, к карточке с кодом.
    default и allowed — куда идти без next и какие страницы с карточкой разрешены (local_next)."""
    _, nonce = issue(conn, kind, owner_id)
    return local_next(next_path, default, allowed) + "rc=" + nonce + "#recovery-code"


def _owner(conn, kind, login):
    """Активный аккаунт по логину. Гости приложения (API без учётки) сюда не входят: у них нет пароля."""
    if kind == PARENT:
        return conn.execute("SELECT id FROM parents WHERE username = ? AND active = 1", (login,)).fetchone()
    return conn.execute("SELECT id FROM users WHERE username = ? AND active = 1 AND guest = 0 "
                        "AND role IN ('student', 'teacher')", (login,)).fetchone()


def reset(conn, kind, login, code, password):
    """Сменить пароль по коду. None — получилось; иначе текст ошибки. Пароль уже проверен на длину.

    Неудача одна на все случаи («Логин или код не подходят»): существует ли такой логин, по ответу не видно."""
    login = str(login or "").strip().lower()
    row = _owner(conn, kind, login)
    stored = None
    if row:
        table, col = _TABLE[kind]
        stored = conn.execute("SELECT code_hash FROM %s WHERE %s = ? AND used_at IS NULL" % (table, col),
                              (row["id"],)).fetchone()
    match = auth.verify_password(normalize(code), stored[0] if stored else _DUMMY)
    if not row or not stored or not match or not allowed(conn, kind, row["id"]):
        return MISMATCH
    with conn:
        new_hash = auth.hash_password(password)
        if kind == PARENT:
            conn.execute("UPDATE parents SET password_hash = ? WHERE id = ?", (new_hash, row["id"]))
            conn.execute("DELETE FROM parent_sessions WHERE parent_id = ?", (row["id"],))
        else:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, row["id"]))
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["id"],))
            conn.execute("DELETE FROM api_logins WHERE user_id = ?", (row["id"],))      # вход в приложении
            conn.execute("DELETE FROM api_sessions WHERE user_id = ?", (row["id"],))
        conn.execute("UPDATE %s SET used_at = ? WHERE %s = ? AND used_at IS NULL" % (table, col),
                     (config.now().isoformat(timespec="seconds"), row["id"]))
    return None
