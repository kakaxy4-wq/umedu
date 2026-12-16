"""Проверка 4 класса пятью тестовыми учениками (16.12.2026): два найденных недочёта.

1. Разбор словарного слова отмечал первое вхождение буквы, а не пропущенную: «обложка» → «(«о»бложка)».
2. «Дальше» в литературном чтении уводило из выбранного раздела, пока в нём ещё оставались
   нерешённые карточки: случайные попытки не попадали в остаток, и включался общий выбор по предмету.
"""
import random

from app import primary
from app.content import curriculum, primary_gen
from app.content.primary_lit_banks import BANKS as LIT_BANKS


def test_rud_explain_marks_the_missing_letter():
    for grade, words in primary_gen.RU_WORDS.items():
        for word, idx, _bad in words:
            task = primary_gen.task_by_id("gen-rud-%s" % word)
            assert task is not None, word
            marked = word[:idx] + "«%s»" % word[idx] + word[idx + 1:]
            assert "(%s)" % marked in task["explain"], (word, task["explain"])


def test_rud_explain_examples():
    assert "(обл«о»жка)" in primary_gen.task_by_id("gen-rud-обложка")["explain"]
    assert "(алф«а»вит)" in primary_gen.task_by_id("gen-rud-алфавит")["explain"]


def test_reading_next_stays_in_chosen_section_until_it_is_done():
    focus = curriculum.topic_by_id("r4poet1")
    kinds = curriculum.kinds_for(focus)
    assert tuple(kinds) == ("lpoet1",)
    bank = ["gen-lpoet1-%d" % i for i in range(len(LIT_BANKS["lpoet1"]))]
    rng = random.Random(20261216)
    for solved_n in range(1, len(bank)):
        for _ in range(40):
            solved = set(rng.sample(bank, solved_n))
            current = rng.choice(sorted(solved))
            nxt = primary.next_open(4, "reading", current, solved, focus=focus, exclude=())
            assert nxt is not None
            assert nxt["id"].startswith("gen-lpoet1-"), (solved_n, nxt["id"])
            assert nxt["id"] not in solved


def test_reading_make_random_finds_last_cards_of_section():
    bank = ["gen-ltales-%d" % i for i in range(len(LIT_BANKS["ltales"]))]
    last = bank[-1]
    exclude = set(bank) - {last}
    for seed in range(30):
        task = primary_gen.make_random(4, "reading", exclude, tries=6, kinds=("ltales",),
                                       rng=random.Random(seed))
        assert task is not None and task["id"] == last
    # весь раздел решён — None, дальше решает вызывающий код
    assert primary_gen.make_random(4, "reading", set(bank), tries=6, kinds=("ltales",)) is None
