"""Подбор для 3 класса по журналу попыток. Единица прогресса — тема предмета."""

import random
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime

from . import learn_aid
from .content import primary_gen
from .content.primary_tasks import TASKS

LEVEL_MIN, LEVEL_MAX = 1, 3     # уровень темы 3 класса: три верных подряд — выше, две ошибки подряд — ниже


@dataclass
class TopicProgress:
    level: int = 1
    streak: int = 0
    last_seen: dict = field(default_factory=dict)

    def answer(self, tid, attempt, ok, hinted):
        self.last_seen[tid] = attempt
        if ok:
            self.streak = 0 if hinted else max(0, self.streak) + 1
        else:
            self.streak = min(0, self.streak) - 1
        if self.streak == 3:
            self.level = min(LEVEL_MAX, self.level + 1)
            self.streak = 0
        elif self.streak == -2:
            self.level = max(LEVEL_MIN, self.level - 1)
            self.streak = 0


def _generated_ids():
    """Возможные базовые карточки тех же четырёх видов, что у make_random(3)."""
    factors = range(2, 10)
    return {
        "mul": [f"gen-mul-{a}-{b}" for a in factors for b in factors],
        "div": [f"gen-div-{a*b}-{b}" for a in factors for b in factors],
        "ord": [f"gen-ord-{a*b+n}-{a}-{b}" for a in factors for b in factors for n in range(1, 31)],
        "rud": [f"gen-rud-{word}" for word, _, _ in primary_gen.RU_WORDS[3]],
    }


GENERATED = _generated_ids()
STATIC = {t["id"]: t for t in TASKS if t["grade"] == 3}
TOPIC_OF = {tid: task["topic"] for tid, task in STATIC.items()}
for _kind, _ids in GENERATED.items():
    TOPIC_OF.update(dict.fromkeys(_ids, primary_gen.TOPICS[_kind]))


def history(conn, sid, subject):
    """Серии ответов — в порядке id. Успешная проверка действует с момента сдачи."""
    scope = learn_aid.school_scope(3, subject, True)
    progress = defaultdict(TopicProgress)
    checks = defaultdict(deque)
    for title, finished in conn.execute(
            "SELECT topic, finished_at FROM entry_check WHERE student_id = ? AND scope = ? "
            "AND status = 'know' AND finished_at IS NOT NULL ORDER BY id", (sid, scope)):
        checks[title].append(datetime.fromisoformat(finished).timestamp())

    # У старых ответов нет связи с hint_log точнее секунды. Если один и тот же
    # id верно решили дважды за эту секунду, ни один из двух не считаем самостоятельным.
    old_hints = {(tid, int(datetime.fromisoformat(closed).timestamp())) for tid, closed in conn.execute(
        "SELECT DISTINCT task_id, closed_at FROM hint_log WHERE student_id = ? AND scope = ? "
        "AND closed_at IS NOT NULL AND ok = 1", (sid, scope))}

    def apply_checks(title, until):
        while checks[title] and checks[title][0] <= until:
            checks[title].popleft()
            state = progress[title]
            if state.level == 1:
                state.level, state.streak = 2, 0

    titles = {t["topic"] for t in STATIC.values() if t["subject"] == subject}
    for attempt, tid, ok, hinted, created in conn.execute(
            "SELECT id, task_id, ok, hint_level, created_at FROM primary_attempt WHERE student_id = ? ORDER BY id", (sid,)):
        title = TOPIC_OF.get(tid)
        if title not in titles:
            continue
        stamp = datetime.fromisoformat(created).timestamp()
        apply_checks(title, stamp)
        if hinted is None and ok:
            hinted = (tid, int(stamp)) in old_hints
        progress[title].answer(tid, attempt, ok, hinted)
    for title in checks:
        apply_checks(title, float("inf"))
    return progress


def pick(conn, sid, subject, topics, *, pinned=False, reserved=(), due=()):
    """Без выбора темы ищем новое в порядке программы. При явном выборе topics содержит одну тему."""
    progress = history(conn, sid, subject)
    reserved = set(reserved)
    titles = {topic["title"] for topic in topics}
    for task in due:
        if task["topic"] in titles and task["subject"] == subject and task["id"] not in reserved:
            return task, "повтори"

    repeat_pool = []
    for topic in topics:
        title = topic["title"]
        state = progress[title]
        cards = [t for t in STATIC.values() if t["subject"] == subject and t["topic"] == title]
        pool = [t["id"] for t in cards if t.get("level", 1) == state.level and not t.get("format")]
        fresh = [tid for tid in pool if tid not in state.last_seen and tid not in reserved]
        if state.level == 1 and topic["kinds"]:
            variants = [tid for kind in topic["kinds"] for tid in GENERATED[kind]]
            gen = [tid for tid in variants if tid not in state.last_seen and tid not in reserved]
            # При свободном выборе чередуем задачи банка и варианты генератора.
            if gen and (pinned or not fresh or len(state.last_seen) % 2):
                return primary_gen.task_by_id(random.choice(gen)), "новое"
            pool.extend(variants)
        if fresh:
            return STATIC[fresh[0]], "новое"
        if not repeat_pool:
            # На верхнем уровне в теме одна задача со звездой. Между её повторами
            # закрепляем другие открытые задачи этой темы.
            if len(pool) == 1:
                pool.extend(t["id"] for t in cards if t.get("level", 1) == state.level - 1 and not t.get("format"))
            repeat_pool = [(tid, state.last_seen.get(tid, 0)) for tid in pool]

    if repeat_pool:
        tid, _ = min(repeat_pool, key=lambda pair: (pair[0] in reserved, pair[1]))
        task = STATIC.get(tid) or primary_gen.task_by_id(tid)
        return task, "повтори"
    return None, None
