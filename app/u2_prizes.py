import html

from . import game, parent_bot, u2_gamification

PRESETS = [
    "Поход в кино",
    "Домашняя пицца",
    "Настольная игра",
    "Выбор фильма на вечер",
    "Поездка на каток или в зоопарк",
    "Прогулка и какао",
]

ERRORS = {
    "title": "Введите название приза длиной от 1 до 120 символов.",
    "stars": "Укажите целое число звёзд от 1 до 500.",
}


def create_prize(conn, parent_id, student_id, title, target_stars):
    linked = conn.execute("SELECT 1 FROM parent_children WHERE parent_id = ? AND student_id = ?",
                          (parent_id, student_id)).fetchone()
    if not linked:
        return None, "Такого ребёнка нет в вашем кабинете."
    title = title.strip() if isinstance(title, str) else ""
    if not 1 <= len(title) <= 120:
        return None, ERRORS["title"]
    if isinstance(target_stars, str) and target_stars.strip().isdecimal():
        try:
            target_stars = int(target_stars)
        except ValueError:
            return None, ERRORS["stars"]
    if type(target_stars) is not int or not 1 <= target_stars <= 500:
        return None, ERRORS["stars"]
    cur = conn.execute(
        "INSERT INTO u2_parent_prize (parent_id, student_id, title, target_stars, created_at) VALUES (?, ?, ?, ?, ?)",
        (parent_id, student_id, title, target_stars, game.now_iso()))
    return cur.lastrowid, None


def list_for_student(conn, student_id, parent_id=None, include_closed=False):
    statuses = "('active', 'claimed', 'fulfilled')" if include_closed else "('active', 'claimed')"
    query = "SELECT * FROM u2_parent_prize WHERE student_id = ? AND status IN " + statuses
    params = [student_id]
    if parent_id is not None:
        query += " AND parent_id = ?"
        params.append(parent_id)
    stars = u2_gamification.total_stars(conn, student_id)
    return [dict(row, current_stars=stars, pct=min(100, max(0, 100 * stars // row["target_stars"])),
                 can_claim=row["status"] == "active" and stars >= row["target_stars"])
            for row in conn.execute(query + " ORDER BY id DESC", params)]


def claimed_counts_by_student(conn, parent_id):
    return dict(conn.execute(
        "SELECT student_id, COUNT(*) FROM u2_parent_prize WHERE parent_id = ? AND status = 'claimed' GROUP BY student_id",
        (parent_id,)))


def claim_prize(conn, student_id, prize_id):
    stars = u2_gamification.total_stars(conn, student_id)
    cur = conn.execute(
        "UPDATE u2_parent_prize SET status = 'claimed', claimed_at = ? "
        "WHERE id = ? AND student_id = ? AND status = 'active' AND target_stars <= ?",
        (game.now_iso(), prize_id, student_id, stars))
    if not cur.rowcount:
        return None, "Приз недоступен или пока не хватает звёзд."
    return dict(conn.execute("SELECT * FROM u2_parent_prize WHERE id = ?", (prize_id,)).fetchone()), None


def notify_parent_claimed(conn, prize_dict):
    if not parent_bot.enabled():
        return
    row = conn.execute(
        "SELECT p.tg_chat_id, u.display_name FROM parent_children c JOIN parents p ON p.id = c.parent_id "
        "JOIN users u ON u.id = c.student_id WHERE c.parent_id = ? AND c.student_id = ?",
        (prize_dict["parent_id"], prize_dict["student_id"])).fetchone()
    if not row or not row["tg_chat_id"]:
        return
    text = (f'<b>{html.escape(row["display_name"])}</b> заслуживает приз «{html.escape(prize_dict["title"])}»! '
            f'Цель в звёздах: {html.escape(str(prize_dict["target_stars"]))}.')
    markup = parent_bot._cabinet_markup(f'/family/child/{prize_dict["student_id"]}', "Посмотреть приз")
    try:
        parent_bot.send(row["tg_chat_id"], text, reply_markup=markup)
    except Exception:
        return


def fulfill_prize(conn, parent_id, student_id, prize_id):
    return conn.execute(
        "UPDATE u2_parent_prize SET status = 'fulfilled', fulfilled_at = ? WHERE parent_id = ? AND student_id = ? "
        "AND id = ? AND status IN ('active', 'claimed')", (game.now_iso(), parent_id, student_id, prize_id)).rowcount == 1


def cancel_prize(conn, parent_id, student_id, prize_id):
    return conn.execute(
        "UPDATE u2_parent_prize SET status = 'canceled' WHERE parent_id = ? AND student_id = ? AND id = ? "
        "AND status IN ('active', 'claimed')", (parent_id, student_id, prize_id)).rowcount == 1
