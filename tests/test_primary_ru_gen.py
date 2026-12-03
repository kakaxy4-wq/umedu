"""Генераторы русского языка 4 класса: падежные окончания существительных и прилагательных, спряжение
глаголов, местоимения, синтаксис. Ответ пересчитываем по банку и индексам из id, перебираем все id
целиком (пространства маленькие) плюс случайные варианты make_random с фиксированным seed."""
import random

from test_app import client  # noqa: F401  (фикстура TestClient с временной базой)

from app import primary
from app.content import curriculum, primary_gen, primary_ru_banks as banks

RU_NEW = ("nend", "aend", "conj", "pron", "syn")
RU_ALL = ("rud",) + RU_NEW
TOPIC_OF = {"nend": "Падежи", "aend": "Падежные окончания прилагательных", "conj": "Спряжение глаголов",
            "pron": "Местоимения", "syn": "Синтаксис"}
# дополнение RU_WORDS[4] — словарные 4 класса
NEW_WORDS = ("аквариум", "алфавит", "богатство", "железо", "километр", "мебель", "пейзаж", "север", "товарищ", "человек")


def _key(s):
    return primary.norm(s)


def _kind(t):
    return t["id"].split("-")[1]


def _variants(kind, seed, n=120):
    random.seed(seed)
    return [primary_gen.make_random(4, "russian", kinds=(kind,)) for _ in range(n)]


def _all_ids():
    ids = ["gen-nend-%d-%d" % (i, c) for i in range(len(banks.NOUNS)) for c in range(2, 7)]
    ids += ["gen-aend-%d-%d-%d" % (i, g, c) for i in range(len(banks.ADJECTIVES))
            for g in range(3) for c in range(2, 7)]
    ids += ["gen-conj-%d-%d-%d" % (i, p, n) for i in range(len(banks.VERBS)) for p in (1, 2, 3) for n in (0, 1)]
    ids += ["gen-pron-%d" % i for i in range(len(banks.PRONOUNS))]
    ids += ["gen-syn-%d" % i for i in range(len(banks.SYNTAX))]
    return ids


def _answer(task_id):
    """Независимый пересчёт ответа по индексам из id и банку."""
    kind, *p = task_id.split("-")[1:]
    if kind == "nend":
        i, c = int(p[0]), int(p[1])
        assert 2 <= c <= 6, task_id
        return banks.NOUNS[i][5][c - 1]
    if kind == "aend":
        i, g, c = map(int, p)
        _, stem, endings, _ = banks.ADJECTIVES[i]
        assert 0 <= g <= 2 and 2 <= c <= 6, task_id
        return stem + endings[g][c - 1]
    if kind == "conj":
        i, person, number = map(int, p)
        assert 1 <= person <= 3 and 0 <= number <= 1, task_id
        return banks.VERBS[i][3][number * 3 + person - 1]
    assert kind in ("pron", "syn") and len(p) == 1, task_id
    return (banks.PRONOUNS if kind == "pron" else banks.SYNTAX)[int(p[0])][2]


def _check_ru_task(t):
    """Всё, что должно выполняться для любого нового русского задания: детерминизм, ответ по банку,
    три разные кнопки, верная среди них, неверные не принимаются, подсказка без ответа, разбор с ответом."""
    kind = _kind(t)
    assert kind in RU_NEW, t["id"]
    assert primary_gen.task_by_id(t["id"]) == t and primary.get_task(t["id"]) == t, t["id"]
    assert t["grade"] == 4 and t["subject"] == "russian" and t["topic"] == primary_gen.TOPICS[kind] == TOPIC_OF[kind]
    answer = _answer(t["id"])
    assert t["accept"] == [answer], (t["id"], t["accept"], answer)
    if kind == "aend":        # существительное в условии — из списка самого прилагательного (подходит по смыслу), в том же падеже
        i, g, c = map(int, t["id"].split("-")[2:])
        noun_forms = [banks.NOUN_BY_NAME[name][5][c - 1] for name in banks.ADJECTIVES[i][3][banks.GENDERS[g]]]
        assert any(f in t["prompt"] and f in t["explain"] for f in noun_forms), t["id"]
    if kind == "conj":         # среди неверных — классическая ошибка с окончанием другого спряжения, если она есть в банке
        i, p, n = map(int, t["id"].split("-")[2:])
        classic = banks.VERBS[i][4][n * 3 + p - 1]
        assert classic is None or classic in t["choices"], t["id"]
    if kind in ("nend", "aend"):   # неверные кнопки — настоящие формы того же слова (другой падеж или род), а не выдуманные
        bank = {f for f in (banks.NOUNS[int(t["id"].split("-")[2])][5] if kind == "nend" else
                            (f for g in banks.adjective_forms(int(t["id"].split("-")[2])) for f in g))}
        assert all(c in bank for c in t["choices"]), t["id"]
    assert len(t["choices"]) == 3 and answer in t["choices"], t["id"]
    assert len({_key(c) for c in t["choices"]}) == 3, "кнопки совпадают после norm: " + t["id"]
    assert primary.check(t, answer) and primary.check(t, "  %s  " % answer.upper()), t["id"]      # norm: регистр, пробелы
    for wrong in t["choices"]:
        assert not primary.check(t, wrong) or wrong == answer, (t["id"], wrong)
    assert not primary.check(t, "") and not primary.check(t, "___нет___"), t["id"]
    # подсказка — до решения, без ответа; разбор — с ответом
    assert t["prompt"] and t["hint"] and t["explain"], t["id"]
    assert answer in t["explain"] and _key(answer) in _key(t["explain"]), t["id"]
    assert _key(answer) not in _key(t["hint"]), "подсказка раскрывает ответ: %s (%s)" % (t["id"], answer)
    assert _key(t["hint"]) != _key(t["explain"]) and answer not in primary.hint_for(t), t["id"]
    pub = primary.public(t)
    assert not pub["numeric"] and not pub["letter"] and pub["choices"] == t["choices"] and pub["hint"] == t["hint"], t["id"]


# ---------------------------------------------------------------------- банки

def test_ru_banks_are_big_enough_and_consistent():
    assert len(banks.NOUNS) >= 16 and len(banks.ADJECTIVES) >= 8 and len(banks.VERBS) >= 10
    assert len(banks.PRONOUNS) >= 12 and len(banks.SYNTAX) >= 12
    words = [n[0] for n in banks.NOUNS]
    assert len(set(words)) == len(words)
    assert {n[2] for n in banks.NOUNS} == {1, 2, 3}                              # все три склонения
    assert {n[1] for n in banks.NOUNS} == set(banks.GENDERS)                      # м, ж, с
    for word, gender, decl, animate, stem, forms in banks.NOUNS:
        assert forms[0] == word and len(forms) == 6, word
        assert len({_key(f) for f in forms}) >= 3, word                           # из чего выбрать 3 кнопки
        for c, form in enumerate(forms[1:], start=2):
            # косвенные падежи — основа + окончание; В. п. может совпасть с И. п. (нулевое окончание)
            assert form.startswith(stem) and len(form) > len(stem) or (c == 4 and form == word), (word, form)
        if decl == 1:
            assert forms[0].endswith(("а", "я")) and gender in ("ж", "м"), word   # дядя — м. р. 1-го склонения
        if decl == 2:
            assert forms[0].endswith(("о", "е")) == (gender == "с"), word
        if decl == 3:
            assert forms[0].endswith("ь") and gender == "ж", word
        # одушевлённость: у одушевлённых м. р. 2-го склонения В. п. = Р. п., у остальных — нет
        if decl == 2 and gender == "м":
            assert (forms[3] == forms[1]) == animate, word
    assert {v[1] for v in banks.VERBS} == {1, 2} and any("исключение" in v[2] for v in banks.VERBS)
    for infinitive, conj, why, forms, wrong in banks.VERBS:
        assert len(forms) == 6 and len(set(forms)) == 6 and len(wrong) == 6, infinitive
        assert "I спряжение" in why and ("II" in why) == (conj == 2), infinitive
        for form, bad in zip(forms, wrong):
            if bad is not None:       # та же основа, другое окончание, и это не настоящая форма глагола
                assert bad not in forms and _key(bad) != _key(form) and len(bad) == len(form), (infinitive, bad)
                assert sum(x != y for x, y in zip(bad, form)) == 1, (infinitive, bad, form)
    for i, (word, stem, endings, nouns) in enumerate(banks.ADJECTIVES):
        forms = banks.adjective_forms(i)
        assert word == stem + endings[0][0] and len(forms) == 3 and all(len(f) == 6 for f in forms), word
        assert endings in (banks._HARD, banks._SOFT, banks._SIBILANT, banks._GUTTURAL), word
        for gender in (forms[0], forms[2]):            # м. и с. р. после шипящих и к/г/х: -ого (не «-ово»), -им (не «-ым»)
            if stem[-1] in "жшчщкгх" and endings is not banks._SOFT:
                assert forms[0][0].endswith(("ой", "ий")) and not forms[0][0].endswith("ый"), word   # не «высокый»
                assert gender[1].endswith("ого") and gender[4].endswith("им"), (word, gender)
        assert forms[0][3] == forms[0][0] and forms[2][3] == forms[2][0]     # В. п. неодушевлённых = И. п.
        assert forms[0][2] == forms[2][2] and forms[0][4] == forms[2][4]     # м. р. и с. р. в Д./Т. п. одинаковы
        assert set(nouns) == set(banks.GENDERS) and all(nouns.values()), word
        for g, names in nouns.items():                 # существительные для «к … полю» — из банка, того же рода, неодушевлённые
            assert all(name in banks.NOUN_BY_NAME and banks.NOUN_BY_NAME[name][1] == g and not banks.NOUN_BY_NAME[name][3]
                       for name in names), (word, g)
    for bank in (banks.PRONOUNS, banks.SYNTAX):
        for prompt, choices, answer, hint, explain in bank:
            assert len(choices) == 3 and answer in choices and len(set(choices)) == 3, prompt
            assert _key(answer) not in _key(hint) and answer in explain, prompt
            assert prompt and hint and explain and hint != explain, prompt


def test_ru_forms_warned_about():
    """Формы, на которых чаще всего ошибаются: землю (не земли), в степи, о дочери, синего/синей, дышат (не дышут),
    держат (не держут)."""
    def idx(bank, name):
        return [b[0] for b in bank].index(name)

    def noun(word, case):
        return primary.get_task("gen-nend-%d-%d" % (idx(banks.NOUNS, word), case))["accept"][0]

    def adj(word, g, case):
        return primary.get_task("gen-aend-%d-%d-%d" % (idx(banks.ADJECTIVES, word), g, case))["accept"][0]

    def verb(word, person, number):
        return primary.get_task("gen-conj-%d-%d-%d" % (idx(banks.VERBS, word), person, number))["accept"][0]

    assert [noun("земля", c) for c in range(2, 7)] == ["земли", "земле", "землю", "землёй", "земле"]
    assert [noun("школа", c) for c in range(2, 7)] == ["школы", "школе", "школу", "школой", "школе"]
    assert [noun("степь", c) for c in range(2, 7)] == ["степи", "степи", "степь", "степью", "степи"]      # в степи
    assert [noun("дочь", c) for c in range(2, 7)] == ["дочери", "дочери", "дочь", "дочерью", "дочери"]    # о дочери
    assert [noun("тетрадь", c) for c in range(2, 7)] == ["тетради", "тетради", "тетрадь", "тетрадью", "тетради"]
    assert [noun("конь", c) for c in range(2, 7)] == ["коня", "коню", "коня", "конём", "коне"]            # мягкое 2-е
    assert [noun("дядя", c) for c in range(2, 7)] == ["дяди", "дяде", "дядю", "дядей", "дяде"]
    assert [noun("окно", c) for c in range(2, 7)] == ["окна", "окну", "окно", "окном", "окне"]
    assert [noun("словарь", c) for c in range(2, 7)] == ["словаря", "словарю", "словарь", "словарём", "словаре"]
    assert [noun("солнце", c) for c in range(2, 7)] == ["солнца", "солнцу", "солнце", "солнцем", "солнце"]
    assert "думаю об окне" in primary.get_task("gen-nend-%d-6" % idx(banks.NOUNS, "окно"))["explain"]
    assert "думаю о степи" in primary.get_task("gen-nend-%d-6" % idx(banks.NOUNS, "степь"))["explain"]
    assert "Верно: вижу землю." in primary.get_task("gen-nend-%d-4" % idx(banks.NOUNS, "земля"))["explain"]
    assert adj("синий", 0, 2) == "синего" and adj("синий", 1, 2) == "синей" and adj("синий", 2, 2) == "синего"
    assert adj("синий", 1, 4) == "синюю" and adj("синий", 2, 3) == "синему" and adj("синий", 0, 6) == "синем"
    assert adj("большой", 0, 2) == "большого" and adj("большой", 1, 4) == "большую" and adj("большой", 2, 5) == "большим"
    assert adj("высокий", 0, 5) == "высоким" and adj("высокий", 2, 3) == "высокому" and adj("высокий", 1, 6) == "высокой"
    assert adj("широкий", 0, 5) == "широким" and adj("широкий", 1, 2) == "широкой" and adj("широкий", 2, 4) == "широкое"
    assert adj("новый", 0, 3) == "новому" and adj("новый", 2, 3) == "новому" and adj("новый", 1, 3) == "новой"
    assert adj("зимний", 1, 6) == "зимней" and adj("весенний", 0, 5) == "весенним" and adj("школьный", 2, 4) == "школьное"
    assert verb("дышать", 3, 1) == "дышат" and verb("держать", 3, 1) == "держат" and verb("смотреть", 3, 1) == "смотрят"
    assert verb("говорить", 3, 1) == "говорят" and verb("любить", 1, 0) == "люблю" and verb("учить", 3, 1) == "учат"
    assert verb("писать", 3, 1) == "пишут" and verb("читать", 1, 0) == "читаю" and verb("решать", 2, 1) == "решаете"
    assert verb("видеть", 3, 0) == "видит" and verb("рисовать", 3, 0) == "рисует"
    conj_answers = {primary_gen.task_by_id(i)["accept"][0] for i in _all_ids() if i.startswith("gen-conj-")}
    assert not conj_answers & {"дышут", "держут", "говорют", "смотрют", "любют", "видют", "пишат", "учут"}
    nend_answers = {primary_gen.task_by_id(i)["accept"][0] for i in _all_ids() if i.startswith("gen-nend-")}
    assert "земли" in nend_answers and not nend_answers & {"степе", "дочерьи", "о дочери"}   # «земли» — верный Р. п.


# ---------------------------------------------------------------------- все id и случайные варианты

def test_all_ru_ids_pass_common_checks():
    ids = _all_ids()
    assert len(set(ids)) == len(ids) == (5 * len(banks.NOUNS) + 15 * len(banks.ADJECTIVES) + 6 * len(banks.VERBS)
                                         + len(banks.PRONOUNS) + len(banks.SYNTAX))
    kinds = set()
    for task_id in ids:
        t = primary_gen.task_by_id(task_id)
        assert t and t["id"] == task_id, task_id
        _check_ru_task(t)
        kinds.add(_kind(t))
    assert kinds == set(RU_NEW)


def test_ru_random_variants_by_seed():
    """Не меньше 30 случайных вариантов каждого нового вида из make_random (seed фиксирован); разных id —
    сколько позволяет банк (у pron и syn карточек меньше 30, у остальных видов не меньше 30 разных)."""
    sizes = {"nend": 5 * len(banks.NOUNS), "aend": 15 * len(banks.ADJECTIVES), "conj": 6 * len(banks.VERBS),
             "pron": len(banks.PRONOUNS), "syn": len(banks.SYNTAX)}
    for n, kind in enumerate(RU_NEW):
        per_kind = set()
        variants = _variants(kind, 810000 + n)
        assert len(variants) == 120 and all(variants), kind
        for t in variants:
            assert _kind(t) == kind
            per_kind.add(t["id"])
            _check_ru_task(t)
        assert len(per_kind) >= min(30, sizes[kind]), (kind, len(per_kind))
    # exclude работает: не возвращаем решённое, пока есть другие карточки
    random.seed(81999)
    seen = set()
    for _ in range(len(banks.SYNTAX) - 1):
        t = primary_gen.make_random(4, "russian", kinds=("syn",), exclude=seen)
        assert t and t["id"] not in seen
        seen.add(t["id"])
    assert len(seen) == len(banks.SYNTAX) - 1


def test_ru_texts_are_child_friendly():
    nouns = [n[0] for n in banks.NOUNS]
    t = primary.get_task("gen-nend-%d-4" % nouns.index("земля"))
    assert t["prompt"] == "Выбери верную форму слова «земля»: вижу … (кого? что?)?"
    assert "землю" in t["choices"] and t["accept"] == ["землю"]
    assert "1-го склонения" in t["hint"] and "земл" not in _key(t["hint"])
    assert "Верно: вижу землю." in t["explain"] and "окончание -ю" in t["explain"]
    assert "совпадает с именительным" not in t["explain"]                # «землю» ≠ «земля»
    t = primary.get_task("gen-nend-%d-4" % nouns.index("конь"))
    assert "окончание -я" in t["explain"] and "похож на родительный" in t["explain"]
    t = primary.get_task("gen-nend-%d-4" % nouns.index("стол"))
    assert "окончание нулевое" in t["explain"] and "совпадает с именительным" in t["explain"]
    t = primary.get_task("gen-nend-%d-6" % nouns.index("окно"))
    assert "думаю … (о ком? о чём?)?" in t["prompt"]            # предлог не пишем: верная форма — «об окне»
    assert "Верно: думаю об окне." in t["explain"] and "(думаю о ком? о чём?)" in t["explain"]
    t = primary.get_task("gen-nend-%d-6" % nouns.index("школа"))
    assert "Верно: думаю о школе." in t["explain"]
    t = primary.get_task("gen-nend-%d-5" % nouns.index("степь"))
    assert t["accept"] == ["степью"] and "Верно: перед степью." in t["explain"]
    adj = [a[0] for a in banks.ADJECTIVES]
    t = primary.get_task("gen-aend-%d-2-3" % adj.index("синий"))
    assert t["prompt"] == "Выбери верную форму слова «синий»: к … озеру (кому? чему?)?"
    assert t["accept"] == ["синему"] and {"синего", "синей"} <= set(t["choices"])
    assert "Верно: к синему озеру." in t["explain"] and "окончание -ему" in t["explain"]
    t = primary.get_task("gen-aend-%d-0-4" % adj.index("высокий"))
    assert t["accept"] == ["высокий"] and "форма совпадает с начальной — высокий" in t["explain"]
    t = primary.get_task("gen-aend-%d-1-2" % adj.index("синий"))
    assert t["accept"] == ["синей"] and "нет синей " in t["explain"]
    verbs = [v[0] for v in banks.VERBS]
    t = primary.get_task("gen-conj-%d-3-1" % verbs.index("дышать"))
    assert t["prompt"] == "Выбери верную форму глагола «дышать»: они …?"
    assert t["accept"] == ["дышат"] and "дышут" in t["choices"] and "исключение" in t["explain"]
    assert primary.get_task("gen-pron-0")["prompt"] == "Замени слово «папа» местоимением: «Папа читает газету»."
    assert primary.get_task("gen-syn-0")["topic"] == "Синтаксис" and primary.get_task("gen-pron-0")["topic"] == "Местоимения"


# ---------------------------------------------------------------------- плохие id

def test_ru_bad_ids_return_none():
    n, a, v = len(banks.NOUNS), len(banks.ADJECTIVES), len(banks.VERBS)
    bad = [
        "gen-nend-%d-2" % n, "gen-nend-0-1", "gen-nend-0-0", "gen-nend-0-7", "gen-nend-0", "gen-nend-0-2-3",
        "gen-nend-01-2", "gen-nend-x-2", "gen-nend--1-2", "gen-nend-0-02", "gen-nend-+0-2",
        "gen-aend-%d-0-2" % a, "gen-aend-0-3-2", "gen-aend-0-0-1", "gen-aend-0-0-7", "gen-aend-0-0", "gen-aend-0-0-2-1",
        "gen-aend-0-0-x", "gen-aend-0--1-2", "gen-aend-0",
        "gen-conj-%d-1-0" % v, "gen-conj-0-0-0", "gen-conj-0-4-0", "gen-conj-0-1-2", "gen-conj-0-1", "gen-conj-0-1-0-1",
        "gen-conj-0-1-02", "gen-pron-%d" % len(banks.PRONOUNS), "gen-pron-", "gen-pron-x", "gen-pron-1-2", "gen-pron-01",
        "gen-syn-%d" % len(banks.SYNTAX), "gen-syn-", "gen-syn-x", "gen-syn-0-1",
        "gen-nend", "gen-aend", "gen-conj", "gen-pron", "gen-syn", "gen-nend-", "gen-pron-0-", "gen-pron--1",
        "gen-nend-0-2 ", " gen-nend-0-2", "GEN-NEND-0-2", "m4-ncase", "",
    ]
    for task_id in bad:
        assert primary_gen.task_by_id(task_id) is None, task_id
        assert primary.get_task(task_id) is None, task_id
    # соседние с границами — нормальные id
    assert primary_gen.task_by_id("gen-nend-0-2") and primary_gen.task_by_id("gen-nend-%d-6" % (n - 1))
    assert primary_gen.task_by_id("gen-aend-0-0-2") and primary_gen.task_by_id("gen-aend-%d-2-6" % (a - 1))
    assert primary_gen.task_by_id("gen-conj-0-1-0") and primary_gen.task_by_id("gen-conj-%d-3-1" % (v - 1))
    assert primary_gen.task_by_id("gen-pron-0") and primary_gen.task_by_id("gen-pron-%d" % (len(banks.PRONOUNS) - 1))
    assert primary_gen.task_by_id("gen-syn-0") and primary_gen.task_by_id("gen-syn-%d" % (len(banks.SYNTAX) - 1))


# ---------------------------------------------------------------------- виды, темы, make_random

def test_ru_kinds_follow_curriculum_and_topics():
    kinds = {k for topic in curriculum.topics_for("school_russia", 4, "russian") for k in topic["kinds"]}
    # порядок как в задаче: rud, nend, aend, conj, pron, syn (в реестре темы идут по четвертям — там pron раньше conj)
    assert primary_gen.KINDS_BY_SUBJECT[(4, "russian")] == ("rud", "nend", "aend", "conj", "pron", "syn")
    assert kinds == set(RU_ALL) and len(kinds) == 6
    assert all(k in primary_gen.GEN and k in primary_gen._RANDOM for k in RU_NEW)
    assert primary_gen.TOPICS["nend"] == "Падежи" and any(t["topic"] == "Падежи" for t in primary.tasks_for(4, "russian"))
    assert primary_gen.TOPICS["aend"] == "Падежные окончания прилагательных"
    assert primary_gen.TOPICS["conj"] == "Спряжение глаголов" and primary_gen.TOPICS["pron"] == "Местоимения"
    assert primary_gen.TOPICS["syn"] == "Синтаксис"
    assert curriculum.kinds_for("m4ncase") == ("nend",)
    done = {"gen-%s-x" % k for k in RU_ALL} | {"gen-mul-6-7", "r4-19"}
    assert primary_gen.count_solved(done, 4, "russian") == len(RU_ALL)
    assert primary_gen.count_solved(done, 3, "russian") == 1
    assert primary_gen.has_kinds(4, "russian") and not primary_gen.has_kinds(4, "world")
    first = primary.get_task("gen-pron-0")
    nxt = primary.next_open(4, "russian", first["id"], {first["id"]})
    assert _kind(nxt) in RU_ALL and nxt["id"] != first["id"]


def test_make_random_takes_new_ru_kinds():
    random.seed(9001)
    for kind in RU_NEW:
        seen = {_kind(primary_gen.make_random(4, "russian", kinds=(kind,))) for _ in range(60)}
        assert seen == {kind}, kind
    random.seed(9002)
    assert {_kind(primary_gen.make_random(4, "russian", kinds="conj")) for _ in range(20)} == {"conj"}   # строка — один вид
    for tid in ("m4ncase", "m4adj", "m4verb", "m4pron", "m4syn"):
        random.seed(11)
        seen = {_kind(primary_gen.make_random(4, "russian", kinds=curriculum.kinds_for(tid))) for _ in range(40)}
        assert seen == set(curriculum.kinds_for(tid)) and len(seen) == 1, tid
    # без kinds — случай по всем шести русским видам 4 класса
    random.seed(777)
    seen = {_kind(primary_gen.make_random(4, "russian")) for _ in range(600)}
    assert seen == set(RU_ALL)
    # пересечение с доступным для класса и предмета: чужие виды отсеиваются, пусто — None
    assert primary_gen.make_random(3, "russian", kinds=("nend",)) is None           # новый вид не для 3-го класса
    assert primary_gen.make_random(4, "math", kinds=("nend",)) is None
    assert primary_gen.make_random(4, "russian", kinds=("mul2",)) is None
    random.seed(5)
    seen = {_kind(primary_gen.make_random(4, "russian", kinds=("mul2", "nend", "nope"))) for _ in range(20)}
    assert seen == {"nend"}
    first = primary_gen.make_random(4, "russian", kinds=("pron",))
    second = primary_gen.make_random(4, "russian", kinds=("pron",), exclude={first["id"]})
    assert _kind(second) == "pron" and second["id"] != first["id"]


def test_grade4_dictionary_words_extended_without_breaking_old_ids():
    words = [w for w, _, _ in primary_gen.RU_WORDS[4]]
    assert len(set(words)) == len(words) == 37 + len(NEW_WORDS) and set(NEW_WORDS) <= set(words)
    assert not set(NEW_WORDS) & {w for w, _, _ in primary_gen.RU_WORDS[3]}
    for word, idx, bad in primary_gen.RU_WORDS[4]:
        t = primary.get_task("gen-rud-%s" % word)
        assert t and t["id"] == "gen-rud-%s" % word and t["grade"] == 4 and t["subject"] == "russian"
        assert t["choices"] == [word[idx], bad] and word[idx] != bad and word[idx] not in bad
        assert (word[:idx] + "?" + word[idx + 1:]) in t["prompt"]
        assert primary.check(t, word[idx]) and not primary.check(t, bad)
        assert t["hint"] and word.capitalize() in t["explain"]
    for old in ("агроном", "шоссе", "экскурсия", "тетрадь", "соловей", "песок"):
        assert primary.get_task("gen-rud-%s" % old)["grade"] == 4
    random.seed(3)
    assert {_kind(primary_gen.make_random(4, "russian", kinds=("rud",))) for _ in range(10)} == {"rud"}
    assert primary_gen.RU_WORDS[3][0] == ("берег", 1, "а")    # 3 класс не тронут


def test_grade4_plan_mixes_new_kinds_with_static(client, monkeypatch):
    """План дня 4 класса по русскому: генератор чередуется со статикой, все выданные задания корректны."""
    from datetime import date, timedelta

    from app import config, students
    from app.db import connect
    from app.primary import get_task, record, today_plan

    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    conn = connect()
    with conn:
        sid = students.create_student(conn, "qa-gen-ru4", "Тест Четвёртый", "parol-6", grade=4)
        conn.execute("UPDATE users SET grade = 4, subjects = 'primary', minor = 1 WHERE id = ?", (sid,))
    seen_gen, seen_static, kinds = 0, 0, set()
    start = date.today() + timedelta(days=600)
    for i in range(24):
        day = today_plan(conn, sid, 4, start + timedelta(days=i))
        ru = [x for x in day["items"] if x["subject"] == "russian"][0]
        task = get_task(ru["id"])
        if ru["id"].startswith("gen-"):
            seen_gen += 1
            kind = _kind(task)
            kinds.add(kind)
            if kind in RU_NEW:
                _check_ru_task(task)
            else:
                assert task["choices"], "у словарных слов кнопки"
        else:
            seen_static += 1
        assert task["grade"] == 4
        with conn:
            record(conn, sid, task, True, task["accept"][0])
    assert seen_gen >= 5 and seen_static >= 5, "чередование генератора и статики по русскому"
    assert kinds <= set(RU_ALL) and kinds & set(RU_NEW), kinds


def test_ru_task_page_renders_choices_and_checks_answer(client, monkeypatch):  # noqa: F811
    """Страница задания нового вида: условие, три кнопки, подсказка без ответа; неверная кнопка — «Почти!» без разбора,
    верная — «Верно!» с разбором; плохой id — 404."""
    import re

    from app import config, students

    monkeypatch.setattr(config, "UMEDU2", True)
    monkeypatch.setattr(config, "CHEM_SITE", False)
    monkeypatch.setattr(config, "SIGNUP", True)
    monkeypatch.setattr(config, "OPEN_SIGNUP", True)
    students._signups.clear()
    client.cookies.clear()
    r = client.post("/family/new-child", follow_redirects=False, data={
        "pname": "Мама", "plogin": "mama4ru", "ppassword": "dlinnyi-parol", "name": "Яромир",
        "grade": 4, "login": "yar4ru", "password": "kot-luna-27", "consent": "1"})
    assert r.status_code == 303, r.text
    client.cookies.clear()
    r = client.post("/login", data={"username": "yar4ru", "password": "kot-luna-27"}, follow_redirects=False)
    assert r.headers["location"] == "/u2/today"
    for task_id in ("gen-nend-%d-4" % [n[0] for n in banks.NOUNS].index("земля"), "gen-conj-%d-3-1" % [v[0] for v in banks.VERBS].index("дышать"),
                    "gen-pron-13", "gen-syn-16"):
        task = primary.get_task(task_id)
        page = client.get("/u2/p/russian/%s" % task_id)
        assert page.status_code == 200 and task["prompt"] in page.text and task["topic"] in page.text, task_id
        assert page.text.count('class="jr-choice"') == 3, task_id
        assert all('value="%s"' % c in page.text for c in task["choices"])
        assert task["hint"] not in page.text and task["explain"] not in page.text, task_id
        csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
        wrong = next(c for c in task["choices"] if c != task["accept"][0])
        retry = client.post("/u2/p/russian/%s" % task_id, data={"csrf": csrf, "answer": wrong})
        assert "Почти" in retry.text and task["explain"] not in retry.text, task_id
        good = client.post("/u2/p/russian/%s" % task_id, data={"csrf": csrf, "answer": task["accept"][0]})
        assert "Верно!" in good.text and task["explain"] in good.text, task_id
    for bad in ("gen-nend-0-1", "gen-aend-0-3-2", "gen-conj-0-0-0", "gen-pron-%d" % len(banks.PRONOUNS), "gen-syn-x"):
        assert client.get("/u2/p/russian/%s" % bad).status_code == 404, bad
