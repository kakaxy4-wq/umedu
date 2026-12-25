"""Пробное задание для гостя: /try — выбрать класс и решить одно задание без регистрации (аудит 17.12.2026, п. 5).

Только umedu (CQ_UMEDU2, не ХимЛаб); на КодКвесте и ХимЛабе — 404, как раздел /u2. При закрытой регистрации страница
остаётся открытой: она ничего не создаёт, а призыва зарегистрироваться на ней в этом случае нет — как на лендинге,
вместо него кнопка «Написать» (если задан контакт).

Правила страницы:
- ничего не пишет в базу: ни гостевых аккаунтов и сессий, ни попыток, ни событий аналитики. Для этого вошедший
  читается через auth.load_user, а не auth.current_user: тот ставит request.state.user, по которому middleware
  пишет событие на каждый запрос;
- показывает только условие задания из небольшого набора пробных (app/try_pool); правильный ответ и разбор
  приходят после отправки ответа и не кэшируются;
- сессию вошедшего не трогает: cookie остаются на месте, сверху — ссылка в его кабинет. Его ответ в журнал
  не попадает, как и у гостя.
"""
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from starlette.datastructures import FormData

from . import auth, config, family, offer, try_pool
from .db import get_db
from .main import after_login, back, render

router = APIRouter()

MAX_BODY = 4096        # байт: форма из четырёх коротких полей больше не бывает
_BODY_TOO_BIG = "Слишком большой запрос."
_NOT_A_FORM = "Ответ нужно прислать формой со страницы задания."


def _on():
    if not (config.UMEDU2 and not config.CHEM_SITE):
        raise HTTPException(404)


def _int(raw):
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def _field(form, name):
    value = form.get(name)
    return value if isinstance(value, str) else ""


def _url(grade, subject, n=0):
    return "/try?grade=%d&subject=%s&n=%d" % (grade, subject, n)


async def _form(request):
    """Поля формы ответа — обычной формы со страницы (urlencoded, без файлов).

    Тело больше MAX_BODY не читаем целиком: 413 приходит и тогда, когда Content-Length не прислан (запрос
    кусками) или занижен. Файл вместо поля ответа и другой формат тела — 400, а не падение."""
    size = _int(request.headers.get("content-length"))
    if size is not None and size > MAX_BODY:
        raise HTTPException(413, _BODY_TOO_BIG)
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise HTTPException(413, _BODY_TOO_BIG)
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind != "application/x-www-form-urlencoded":
        raise HTTPException(400, _NOT_A_FORM)
    return FormData(parse_qsl(body.decode("utf-8", "replace"), keep_blank_values=True))


def _viewer(request, conn):
    """Вошедший (ученик, преподаватель или родитель) — только читается, сессию не трогаем.

    formal: к родителю и преподавателю на сайте обращаются на «вы», к ученику — на «ты»."""
    user = auth.load_user(request, conn)
    if user:
        return {"name": user["display_name"], "href": after_login(user), "formal": user["role"] != "student"}
    fam = family.load(request, conn)
    return {"name": fam["display_name"], "href": "/family", "formal": True} if fam else None


def _rest(row, trials):
    """Предметы класса, по которым пробного задания нет (строчными): в кабинете их больше, чем в наборе."""
    titles = [t.lower() for t in trials]
    return [s for s in row["subjects"] if not any(s.split(" (")[0] in t for t in titles)]


def _notes(row, trials):
    """(пометка для выбора класса, строка на странице задания) — честно, что пробные задания есть не по всему классу."""
    rest = _rest(row, trials)
    if not rest:
        return "", ""
    if row["exam"]:
        return ("Пробные задания: " + offer.join_ru(trials),
                "Пробные задания без регистрации — %s. Остальные предметы (%s) — в кабинете."
                % (offer.join_ru(trials), offer.join_ru(rest)))
    return "", "В кабинете есть и %s." % offer.join_ru(rest)


def _resolve(form):
    """Задание набора по полям формы; None — такого сочетания в наборе нет (подделка или опечатка)."""
    grade, index = _int(_field(form, "grade")), _int(_field(form, "n") or 0)
    subject = _field(form, "subject").strip()
    if grade is None or index is None:
        return None
    items = try_pool.pool(grade, subject)
    return items[index] if 0 <= index < len(items) else None


def _render(request, conn, **ctx):
    response = render(request, "try.html", conn, None, contact=config.CONTACT, **ctx)
    response.headers["Cache-Control"] = "no-store"     # страница с правильным ответом не должна остаться в кэше
    return response


def _picker(request, conn):
    grades = []
    for row in offer.by_grades():
        trials = [s["title"] for s in try_pool.subjects(row["grade"])]
        text = row["text"]
        if not row["exam"]:
            text = offer.join_ru([s for s in row["subjects"] if s != "переводной в 9 класс"])
        grades.append({"grade": row["grade"], "title": row["title"], "text": text, "trials": _notes(row, trials)[0]})
    return _render(request, conn, task=None, grades=grades, senior_note=offer.SENIOR_NOTE, viewer=_viewer(request, conn))


def _task_page(request, conn, item, index, res=None):
    grade, subject = item["grade"], item["subject"]
    subjects = try_pool.subjects(grade)
    row = next(r for r in offer.by_grades() if r["grade"] == grade)
    count = len(try_pool.pool(grade, subject))
    return _render(
        request, conn, task=try_pool.public(item), res=res, max_answer=try_pool.MAX_ANSWER,
        exam=row["exam"],
        grades=[{"grade": r["grade"], "title": r["title"]} for r in offer.by_grades()],
        grade=grade, grade_title=row["title"], subjects=subjects, subject=subject,
        subject_title=next(s["title"] for s in subjects if s["id"] == subject),
        index=index, count=count, next_url=_url(grade, subject, (index + 1) % count),
        rest_note=_notes(row, [s["title"] for s in subjects])[1], viewer=_viewer(request, conn))


@router.get("/try", response_class=HTMLResponse)
def try_page(request: Request, grade: str = "", subject: str = "", n: str = "", conn=Depends(get_db)):
    """Без параметров — выбор класса; с классом — задание первого предмета, с предметом и номером — из набора.
    Незнакомый класс, предмет или номер — назад к выбору: таких страниц нет."""
    _on()
    if not str(grade).strip():
        return _picker(request, conn)
    number = _int(grade)
    subjects = try_pool.subjects(number) if number is not None else []
    if not subjects:
        return back("/try")
    subject = str(subject).strip() or subjects[0]["id"]
    index = _int(n) if str(n).strip() else 0
    items = try_pool.pool(number, subject)
    if subject not in {s["id"] for s in subjects} or index is None or not 0 <= index < len(items):
        return back("/try")
    return _task_page(request, conn, items[index], index)


@router.post("/try", response_class=HTMLResponse)
async def try_answer(request: Request, conn=Depends(get_db)):
    """Проверка ответа гостя — функцией кабинеты, без записи в журнал. CSRF-токена нет: у формы нет побочных
    эффектов, а чужой сайт ответа не увидит.

    Чужого задания подменой полей не получить: сочетание «класс · предмет · номер» должно быть из набора пробных,
    иначе — назад к выбору класса. Пустой или слишком длинный ответ, файл вместо ответа — 400."""
    _on()
    form = await _form(request)
    item = _resolve(form)
    if item is None:
        return back("/try")
    index = _int(_field(form, "n") or 0)
    given = form.get("answer")
    if not isinstance(given, str):
        raise HTTPException(400, "Ответ — текст: напиши его в поле и нажми «Проверить».")
    answer = given.strip()
    if len(answer) > try_pool.MAX_ANSWER:
        raise HTTPException(400, "Слишком длинный ответ: нужно не больше %d символов." % try_pool.MAX_ANSWER)
    if not answer:
        raise HTTPException(400, "Напиши ответ и нажми «Проверить».")
    return _task_page(request, conn, item, index, try_pool.reveal(item, answer))
