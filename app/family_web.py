"""Родителям: страница по секретной ссылке, кабинет родителя, политика ПДн, лендинг.

Маршруты вынесены из main.py; общие функции берутся оттуда. Подключается в конце main.py.
"""
from datetime import timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from . import (account, auth, certificates, challenge, config, family, forecast, game, learn_aid, parent_bot, perevod, primary,
               recovery, russian, school_assign, students, subjects, theme, u2_gamification, u2_prizes, u2_theme,
               weak_topics, weekly_check)
from .db import get_db
from .content.checks import CHECK_BY_ID
from .main import FamilyLogin, after_login, back, cert_signer, oge_progress, render

router = APIRouter()


@router.get("/welcome", response_class=HTMLResponse)
def welcome(request: Request, conn=Depends(get_db)):
    """Лендинг публичного сайта: что это, для кого, как устроено. На семейном сайте не нужен."""
    if theme.THEME != "public":
        return back("/login")
    ctx = {"contact": config.CONTACT, "student_name": ""}
    if config.UMEDU2 and not config.CHEM_SITE:
        from . import offer
        ctx.update(offer_rows=offer.landing_rows(), offer_transfer=offer.transfer_line(), senior_note=offer.SENIOR_NOTE)
    return render(request, "landing.html", conn, None, **ctx)


def _parent_student(conn, token):
    st = students.by_parent_token(conn, token)
    if not st:
        raise HTTPException(404, "Ссылка устарела. Попросите у преподавателя новую.")
    return st


@router.get("/parent/{token}", response_class=HTMLResponse)
def parent_page(token: str, request: Request, conn=Depends(get_db)):
    st = _parent_student(conn, token)
    sid = st["id"]
    if config.CHEM_SITE:
        from . import chem
        return render(request, "chem/parent.html", conn, None, st=st, card=chem.student_card(conn, sid),
                      lessons=chem.lessons(conn, sid, limit=40), pays=chem.payments(conn, sid, 20),
                      hw=chem.hw_list(conn, sid)[:20], statuses=chem.STATUSES, grades=chem.GRADES,
                      files=chem.lesson_files(conn, sid), token=token)
    fam = family.load(request, conn)
    linked = bool(fam and conn.execute("SELECT 1 FROM parent_children WHERE parent_id = ? AND student_id = ?",
                                       (fam["id"], sid)).fetchone())
    return render(request, "parent.html", conn, None, token=token, cert_base="/parent/" + token, fam=fam,
                  linked=linked, **_parent_ctx(conn, st))


def _u2_cards(conn, sid, st=None):
    """umedu 2.0 для родителя: прогноз, цель, дни до экзамена, слабые номера и активность за неделю.
    Показываем только при включённом флаге. Переводной в 9 класс у восьмиклассника на младшем пути
    (связка 1.6.11) считает отдельная карточка perevod.parent_view, здесь этот экзамен пропускаем,
    чтобы карточка не дублировалась."""
    if not config.UMEDU2:
        return []
    from . import u2_web                      # импорт здесь: u2_web сам импортирует main
    today = config.today()
    skip = {perevod.EXAM_ID} if perevod.linked(st) else ()
    out = []
    for enr in u2_web.kn.exams_of(conn, sid):
        if enr["exam_id"] in skip:
            continue
        row = u2_web._class_row(conn, {"id": sid, "display_name": ""}, enr, today)
        out.append({**row["c"], "weak": row["weak"], "week": row["week"]})
    return out


def _active_days(conn, sid, since):
    """Даты занятий начиная с `since` (ISO-дата): события игры или ответы школьных заданий. Ученик 3–8 класса
    пишет только primary_attempt, поэтому по одному журналу xp_events у него всегда выходил бы ноль."""
    days = {r[0] for r in conn.execute(
        "SELECT DISTINCT substr(created_at, 1, 10) FROM xp_events WHERE student_id = ? AND created_at >= ?", (sid, since))}
    days |= {r[0] for r in conn.execute(
        "SELECT DISTINCT substr(created_at, 1, 10) FROM primary_attempt WHERE student_id = ? AND created_at >= ?",
        (sid, since))}
    return days


def _parent_ctx(conn, st, parent_id=None):
    """Всё для страницы успехов ребёнка: и по секретной ссылке, и в кабинете родителя. parent_id — родитель
    в кабинете: его заданиям внизу страницы ставим «От вас» и кнопку «Снять»; на странице по ссылке его нет."""
    sid = st["id"]
    lessons = [l for l in game.lesson_list_with_state(conn, sid) if l["open"]]
    states = {r["num"]: r for r in conn.execute("SELECT * FROM lesson_state WHERE student_id = ?", (sid,))}
    results = conn.execute("SELECT check_id, right_count, total, skipped, finished_at FROM check_results "
                           "WHERE student_id = ? ORDER BY finished_at", (sid,)).fetchall()
    subj = subjects.of(st)
    since = (config.today() - timedelta(days=13)).isoformat()
    days = _active_days(conn, sid, since)
    activity = [{"day": d, "on": d.isoformat() in days} for d in
                (config.today() - timedelta(days=i) for i in range(13, -1, -1))]
    plans = conn.execute("SELECT COUNT(*) FROM xp_events WHERE student_id = ? AND kind = 'drop' AND ref LIKE 'today:%' "
                         "AND created_at >= ?", (sid, since)).fetchone()[0]
    is_primary = students.is_primary_grade(st.get("grade"))
    is_junior = students.is_junior_path(st)
    primary = is_primary or is_junior
    jr = None
    school = None
    school_title = "Начальная школа"
    school_lead = "Математика, русский язык и окружающий мир. ОГЭ, программирование и модели этому классу не показываются."
    if is_primary:
        from . import primary as primary_mod
        jr = primary_mod.summary(conn, sid, st["grade"])
        school_lead = primary_mod.subjects_line(st["grade"]) + ". ОГЭ, программирование и модели этому классу не показываются."
        if config.UMEDU2 and not config.CHEM_SITE:
            school = primary_mod.school_view(conn, sid, st["grade"])   # классу без программы — None, блок не показываем
    elif is_junior:
        from . import junior as junior_mod
        jr = junior_mod.summary(conn, sid, st["grade"])
        if config.UMEDU2 and not config.CHEM_SITE:
            school = junior_mod.school_view(conn, sid, st["grade"])
        school_title = "Младший путь"
        short = {"math": "математика", "geom": "геометрия", "phys": "физика", "chem": "химия",
                 "russian": "русский", "inf": "информатика", "eng": "английский", "bio": "биология",
                 "geo": "география", "hist": "история", "lit": "литература", "soc": "обществознание"}
        names = [short.get(s["id"], s["title"].lower()) for s in junior_mod.subjects_for(st["grade"])]
        if names:
            line = names[0].capitalize() + (", ".join([""] + names[1:-1]) + " и " + names[-1] if len(names) > 1 else "")
        else:
            line = "Математика и русский"
        school_lead = line + ", без ОГЭ и ЕГЭ. Каждый день короткие задания и шаг «Разобраться»."
    return dict(st=st, aid=learn_aid.parent_block(conn, sid), me=game.stats(conn, sid), lessons=lessons, states=states,
                u2=_u2_cards(conn, sid, st),
                # переводной в 9 класс (связка 1.6.11): карточка у восьмиклассника на младшем пути, остальным None
                perevod=perevod.parent_view(conn, sid, st, config.today()),
                # недельная проверка 3–7 классов (1.6.39): 8 классу с переводным и 9–10 классам не показываем
                weekly=weekly_check.parent_view(conn, sid, st, config.today()),
                # 1.6.45: вызов недели 3–8 классов школьного пути
                challenge=challenge.parent_view(conn, sid, st, config.today()),
                # 1.6.35: слабые темы школьника 3–8 класса (та же функция, что в воскресном отчёте); экзаменационному
                # пути и ребёнку без ответов — None, блока нет
                weak=weak_topics.view(conn, st) if primary else None,
                # 1.6.36: задания по темам (от учителя и от родителя) и программа класса для формы; экзаменационному
                # пути, ChemSite и КодКвесту без UMEDU2 — None, блока нет
                school_assign=(school_assign.parent_view(conn, st, parent_id=parent_id)
                               if (config.UMEDU2 and not config.CHEM_SITE) else None),
                primary=primary, jr=jr, school=school, school_title=school_title, school_lead=school_lead,
                fc=forecast.forecast(oge_progress(conn, sid)) if "python" in subj else None,
                ru_ov=russian.overview(conn, sid) if "russian" in subj else None, activity=activity, plans=plans,
                results=[(CHECK_BY_ID[r["check_id"]], r) for r in results if r["check_id"] in CHECK_BY_ID],
                certs=certificates.earned(conn, sid),
                recent=conn.execute("SELECT * FROM xp_events WHERE student_id = ? ORDER BY id DESC LIMIT 10",
                                    (sid,)).fetchall())


@router.get("/parent/{token}/certificate/{kind}/{ref}", response_class=HTMLResponse)
def parent_certificate(token: str, kind: str, ref: str, request: Request, conn=Depends(get_db)):
    st = _parent_student(conn, token)
    cert = certificates.find(conn, st["id"], kind, ref)
    if not cert:
        raise HTTPException(404)
    return render(request, "certificate.html", conn, None, cert=cert, holder=certificates.holder_name(conn, st["id"]),
                  teacher_name=cert_signer(conn), year=(cert["date"] or game.now_iso())[:4],
                  back_url="/parent/%s" % token)


def _client_ip(request):
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "?")


def _family_only(request, conn):
    fam = family.load(request, conn)
    if not fam:
        raise FamilyLogin()
    family.touch(conn, fam["id"])
    return fam


@router.get("/parent/{token}/account", response_class=HTMLResponse)
def family_join_page(token: str, request: Request, conn=Depends(get_db)):
    st = family.by_token(conn, token)
    return render(request, "family/join.html", conn, None, st=st, token=token, fam=family.load(request, conn),
                  suggested=students.generate_password(), form={})


@router.post("/parent/{token}/account", response_class=HTMLResponse)
def family_join(token: str, request: Request, name: str = Form(""), login: str = Form(""), password: str = Form(""),
                consent: str = Form(""), conn=Depends(get_db)):
    st = family.by_token(conn, token)
    ip = _client_ip(request)
    err = None
    if auth.too_many_fails(ip):
        err = "Слишком много попыток. Подождите 15 минут."
    else:
        with conn:
            pid, err = family.signup(conn, name, login, password, consent == "1")
            if pid:
                family.link(conn, pid, st["id"])
                game.tell_teacher(conn, st["id"], "👪 Родитель завёл кабинет: %s" % name.strip()[:60],
                                  "/teacher/student/%d#parent" % st["id"])
        if err:
            auth.register_fail(ip)
    if err:
        return render(request, "family/join.html", conn, None, st=st, token=token, fam=None, error=err,
                      suggested=students.generate_password(), form={"name": name, "login": login})
    resp = back("/family")
    family.set_cookie(resp, family.create_session(conn, pid))
    return resp


@router.post("/parent/{token}/link")
def family_link(token: str, request: Request, csrf: str = Form(""), conn=Depends(get_db)):
    st = family.by_token(conn, token)
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    with conn:
        err = family.link(conn, fam["id"], st["id"])
    if err:
        raise HTTPException(400, err)
    return back("/family")


@router.get("/family/login", response_class=HTMLResponse)
def family_login_page(request: Request, conn=Depends(get_db)):
    if family.load(request, conn):
        return back("/family")
    return render(request, "family/login.html", conn, None)


@router.post("/family/login", response_class=HTMLResponse)
def family_login(request: Request, username: str = Form(""), password: str = Form(""), conn=Depends(get_db)):
    ip = _client_ip(request)
    if auth.too_many_fails(ip):
        return render(request, "family/login.html", conn, None, error="Слишком много попыток. Подождите 15 минут.")
    pid = family.check_login(conn, username, password)
    if not pid:
        # ученик зашёл через вход для родителей: логин и пароль верны только у него — пускаем в его кабинет
        row = conn.execute("SELECT id, password_hash, active, role FROM users WHERE username = ?",
                           (username.strip().lower(),)).fetchone()
        if row and row["active"] and auth.verify_password(password, row["password_hash"]):
            resp = back(after_login(row))
            auth.set_cookie(resp, auth.create_session(conn, row["id"]))
            return resp
        auth.register_fail(ip)
        return render(request, "family/login.html", conn, None,
                      error="Неверный логин или пароль. Если вы ученик, откройте вход для учеников (вкладка «Я ученик»).")
    resp = back("/family")
    family.set_cookie(resp, family.create_session(conn, pid))
    return resp


@router.post("/family/logout")
def family_logout(request: Request, csrf: str = Form(""), conn=Depends(get_db)):
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    resp = back("/family/login")
    family.drop_session(conn, request, resp)
    return resp


def _local_next(raw):
    """Адрес возврата только на свой сайт: как в u2_web._local_next."""
    raw = str(raw or "").strip()
    if not raw.startswith("/") or raw.startswith("//") or "\\" in raw or any(ord(ch) < 33 for ch in raw):
        return ""
    return raw


def _wants_json(request):
    return ("application/json" in request.headers.get("accept", "")
            or request.headers.get("x-requested-with", "").lower() == "fetch")


@router.post("/family/theme")
async def family_theme(request: Request, conn=Depends(get_db)):
    """Тема родительского кабинета: из меню в шапке (fetch) или обычной отправкой формы без JavaScript.
    Выбор хранится в cookie umedu_family_bg; CSRF — сессионный токен родителя (из формы или заголовка)."""
    if not config.UMEDU2 or config.CHEM_SITE:
        raise HTTPException(404)
    fam = _family_only(request, conn)
    if "application/json" in request.headers.get("content-type", ""):
        try:
            data = await request.json()
        except ValueError:
            data = None
        form = data if isinstance(data, dict) else {}
    else:
        form = await request.form()
    family.check_csrf(fam, request.headers.get("x-csrf-token") or form.get("csrf"))
    chosen = str(form.get("theme") or "").strip()
    if chosen not in u2_theme.IDS:
        raise HTTPException(400, "Такой темы нет")
    if _wants_json(request):
        resp = JSONResponse({"ok": True, "theme": chosen})
    else:
        resp = back(_local_next(form.get("next")) or "/family")
    resp.set_cookie(u2_theme.FAMILY_COOKIE, chosen, max_age=365 * 86400, path="/",
                    secure=config.COOKIE_SECURE, samesite="lax", httponly=True)
    return resp


@router.get("/family", response_class=HTMLResponse)
def family_home(request: Request, conn=Depends(get_db)):
    fam = _family_only(request, conn)
    today = config.today()
    week = (today - timedelta(days=6)).isoformat()
    claimed = u2_prizes.claimed_counts_by_student(conn, fam["id"])
    kids, activity = [], []
    for st in family.children(conn, fam["id"]):
        sid = st["id"]
        days = _active_days(conn, sid, (today - timedelta(days=13)).isoformat())    # две недели — как на странице ребёнка
        is_primary = students.is_primary_grade(st.get("grade"))
        subjects_line = primary.subjects_line(st["grade"]) if is_primary else ""
        kids.append({"st": st, "me": game.stats(conn, sid), "days": sum(1 for d in days if d >= week),
                     "subjects_line": subjects_line, "claimed_prizes": claimed.get(sid, 0),
                     "fc": forecast.forecast(oge_progress(conn, sid)) if "python" in subjects.of(st) else None,
                     # переводной в 9 класс — одна строка в карточке ребёнка; только у восьмиклассника на младшем пути
                     "perevod": perevod.parent_line(conn, sid, st, today),
                     # недельная проверка 3–7 классов — короткая строка, только когда есть сданный пробник
                     "weekly": weekly_check.parent_line(conn, sid, st, today)})
        # занятия за 2 недели — карточка «Активность» боковой панели десктопа
        activity.append({"name": st["display_name"], "count": len(days),
                         "days": [{"day": d, "on": d.isoformat() in days}
                                  for d in (today - timedelta(days=i) for i in range(13, -1, -1))]})
    tg_link = parent_bot.active_link(fam) if parent_bot.enabled() and not fam["tg_chat_id"] else None
    return render(request, "family/home.html", conn, None, fam=fam, kids=kids, tg=parent_bot.enabled(),
                  has_minor=any(k["st"]["minor"] for k in kids), tg_sent=request.query_params.get("tg"), activity=activity,
                  tg_link=tg_link,
                  **recovery.context(conn, request, recovery.PARENT, fam["id"], "/family", fam["csrf"]))


@router.post("/family/recovery-code")
def family_recovery_code(request: Request, next: str = Form(""), csrf: str = Form(""), conn=Depends(get_db)):
    """Создать код восстановления для кабинета родителя: покажем один раз на странице, куда возвращаемся."""
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    return back(recovery.start(conn, recovery.PARENT, fam["id"], next, "/family", ("/family",)))


@router.post("/family/telegram")
def family_telegram(request: Request, action: str = Form("connect"), csrf: str = Form(""), conn=Depends(get_db)):
    """Подключить чат с ботом (одноразовая ссылка), отключить или прислать отчёт сейчас."""
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    if not parent_bot.enabled():
        raise HTTPException(404)
    if action == "off":
        with conn:
            parent_bot.disconnect(conn, fam["id"])
        return back("/family")
    if action == "test":
        text = parent_bot.report(conn, fam["id"])
        ok = bool(fam["tg_chat_id"] and text and parent_bot.send(fam["tg_chat_id"], text))
        return back("/family?tg=%s" % ("sent" if ok else "fail"))
    with conn:
        link = parent_bot.new_link(conn, fam["id"])
    # Ссылку показываем на самой странице: переход формы на t.me блокирует CSP (form-action 'self')
    return back("/family?tg=connect#family-tg" if link else "/family?tg=fail")


def _child_page(request, conn, fam, sid, **extra):
    """Страница ребёнка в кабинете родителя. extra — ошибка формы задания по теме и её поля (post ниже)."""
    st = family.child(conn, fam["id"], sid)
    grades = students.signup_grades() if config.UMEDU2 and not config.CHEM_SITE else None
    return render(request, "parent.html", conn, None, fam=fam, in_family=True, cert_base="/family/child/%d" % sid,
                  prizes=u2_prizes.list_for_student(conn, sid, fam["id"], include_closed=True),
                  prize_presets=u2_prizes.PRESETS, prize_stars=u2_gamification.total_stars(conn, sid),
                  prize_err=u2_prizes.ERRORS.get(request.query_params.get("prize_err")),
                  gallery_on=account.granted(st), grade_choices=grades,
                  reduce_motion=u2_theme.get_prefs(conn, st["id"])["reduce_motion"],
                  pw_state=request.query_params.get("pw", ""), **_parent_ctx(conn, st, parent_id=fam["id"]), **extra)


@router.get("/family/child/{sid}", response_class=HTMLResponse)
def family_child(sid: int, request: Request, conn=Depends(get_db)):
    fam = _family_only(request, conn)
    return _child_page(request, conn, fam, sid)


@router.post("/family/child/{sid}/assignments", response_class=HTMLResponse)
def family_create_assignment(sid: int, request: Request, subject: str = Form(""), topic: str = Form(""),
                             due_day: str = Form(""), note: str = Form(""), csrf: str = Form(""),
                             conn=Depends(get_db)):
    """Родитель задаёт ребёнку тему: предмет и тема из программы его класса, срок, короткий комментарий.
    Ребёнок не на школьном пути 3–8 — 400; ошибка в данных — та же страница с пояснением и заполненной
    формой, тоже 400."""
    if not (config.UMEDU2 and not config.CHEM_SITE):
        raise HTTPException(404)
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    st = family.child(conn, fam["id"], sid)
    try:
        with conn:
            school_assign.create_for_student(conn, school_assign.PARENT, fam["id"], st, subject, topic, due_day, note)
    except school_assign.AssignError as err:
        resp = _child_page(request, conn, fam, sid, assign_error=str(err),
                           assign_form={"subject": subject, "topic": topic, "due_day": due_day, "note": note})
        resp.status_code = 400
        return resp
    return back("/family/child/%d#assignments" % sid)


@router.post("/family/child/{sid}/assignments/{aid}/cancel")
def family_cancel_assignment(sid: int, aid: int, request: Request, csrf: str = Form(""), conn=Depends(get_db)):
    """Снять задание, которое этот родитель выдал этому ребёнку. Задание учителя или другого родителя — 404."""
    if not (config.UMEDU2 and not config.CHEM_SITE):
        raise HTTPException(404)
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    family.child(conn, fam["id"], sid)
    with conn:
        removed = school_assign.archive_assignment(conn, school_assign.PARENT, fam["id"], assignment_id=aid,
                                                   student_id=sid)
    if not removed:
        raise HTTPException(404)
    return back("/family/child/%d#assignments" % sid)


def _prize_parent(request, conn, csrf, sid):
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    family.child(conn, fam["id"], sid)
    return fam["id"]


@router.post("/family/child/{sid}/prizes")
def family_create_prize(sid: int, request: Request, title: str = Form(""), target_stars: str = Form(""),
                        csrf: str = Form(""), conn=Depends(get_db)):
    pid = _prize_parent(request, conn, csrf, sid)
    with conn:
        _, error = u2_prizes.create_prize(conn, pid, sid, title, target_stars)
    if error:
        code = next((key for key, message in u2_prizes.ERRORS.items() if message == error), None)
        if not code:
            raise HTTPException(404)
        return back(f"/family/child/{sid}?prize_err={code}#prizes")
    return back(f"/family/child/{sid}#prizes")


@router.post("/family/child/{sid}/prizes/{prize_id}/fulfill")
def family_fulfill_prize(sid: int, prize_id: int, request: Request, csrf: str = Form(""), conn=Depends(get_db)):
    pid = _prize_parent(request, conn, csrf, sid)
    with conn:
        if not u2_prizes.fulfill_prize(conn, pid, sid, prize_id):
            raise HTTPException(404)
    return back(f"/family/child/{sid}#prizes")


@router.post("/family/child/{sid}/prizes/{prize_id}/cancel")
def family_cancel_prize(sid: int, prize_id: int, request: Request, csrf: str = Form(""), conn=Depends(get_db)):
    pid = _prize_parent(request, conn, csrf, sid)
    with conn:
        if not u2_prizes.cancel_prize(conn, pid, sid, prize_id):
            raise HTTPException(404)
    return back(f"/family/child/{sid}#prizes")


@router.post("/family/child/{sid}/motion")
def family_child_motion(sid: int, request: Request, reduce_motion: str = Form(""), csrf: str = Form(""),
                        conn=Depends(get_db)):
    """Оформление ребёнка: «Отключить анимацию фона» в кабинете ученика — для тех, кого движение отвлекает.
    Ставит только родитель своего ребёнка (family.child — чужим 404)."""
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    st = family.child(conn, fam["id"], sid)
    u2_theme.set_reduce_motion(conn, st["id"], reduce_motion == "1")
    return back("/family/child/%d" % sid)


@router.post("/family/child/{sid}/password")
def family_child_password(sid: int, request: Request, password: str = Form(""), csrf: str = Form(""),
                          conn=Depends(get_db)):
    """Родитель задаёт ребёнку новый пароль: почты у ученика может не быть, поэтому восстановление — здесь.
    Старый пароль и открытые сеансы ребёнка перестают работать."""
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    st = family.child(conn, fam["id"], sid)
    with conn:
        ok = students.set_password(conn, st["id"], password)
    return back("/family/child/%d?pw=%s" % (sid, "ok" if ok else "short"))


def _forgot_page(request, conn, who, error=None, done=False, typed_login=""):
    who = "parent" if who == "parent" else "student"
    return render(request, "forgot.html", conn, None, who=who, error=error, done=done, typed_login=typed_login,
                  min_length=recovery.MIN_PASSWORD[recovery.PARENT if who == "parent" else recovery.USER],
                  contact=config.CONTACT, student_name="")


@router.get("/forgot", response_class=HTMLResponse)
def forgot(request: Request, who: str = "", done: int = 0, conn=Depends(get_db)):
    """Что делать, если забыт пароль. Почта не нужна: ребёнку младше 14 лет пароль меняет родитель в кабинете,
    остальные возвращают доступ по коду восстановления."""
    return _forgot_page(request, conn, who, done=bool(done))


@router.post("/forgot", response_class=HTMLResponse)
def forgot_recover(request: Request, who: str = Form(""), username: str = Form(""), code: str = Form(""),
                   password: str = Form(""), password2: str = Form(""), website: str = Form(""), conn=Depends(get_db)):
    """Сменить пароль по коду восстановления: логин, код и новый пароль. Ошибка одна на все случаи —
    «Логин или код не подходят»: есть ли такой логин, по ответу не видно. Попытки считаем как на входе."""
    who = "parent" if who == "parent" else "student"
    kind = recovery.PARENT if who == "parent" else recovery.USER
    ip = _client_ip(request)
    error = None
    if auth.too_many_fails(ip):
        error = "Слишком много попыток. Подождите 15 минут."
    elif website:                                 # скрытое поле заполняет только бот: ответ тот же, что на неверный код
        error = recovery.MISMATCH
        auth.register_fail(ip)
    elif password != password2:
        error = "Пароли не совпадают."
    elif not recovery.MIN_PASSWORD[kind] <= len(password) <= 128:
        error = "Пароль — хотя бы %d символов." % recovery.MIN_PASSWORD[kind]
    else:
        error = recovery.reset(conn, kind, username, code, password)
        if error:
            auth.register_fail(ip)
    if error:
        return _forgot_page(request, conn, who, error, typed_login=username)
    return back("/forgot?who=%s&done=1" % who)


@router.get("/about", response_class=HTMLResponse)
def about(request: Request, conn=Depends(get_db)):
    return render(request, "about.html", conn, None, **_legal(conn))


@router.get("/terms", response_class=HTMLResponse)
def terms(request: Request, conn=Depends(get_db)):
    return render(request, "terms.html", conn, None, **_legal(conn))


@router.get("/family/child/{sid}/certificate/{kind}/{ref}", response_class=HTMLResponse)
def family_certificate(sid: int, kind: str, ref: str, request: Request, conn=Depends(get_db)):
    fam = _family_only(request, conn)
    st = family.child(conn, fam["id"], sid)
    cert = certificates.find(conn, st["id"], kind, ref)
    if not cert:
        raise HTTPException(404)
    return render(request, "certificate.html", conn, None, cert=cert, holder=certificates.holder_name(conn, st["id"]),
                  teacher_name=cert_signer(conn), year=(cert["date"] or game.now_iso())[:4],
                  back_url="/family/child/%d" % sid)


@router.post("/family/child/{sid}/unlink")
def family_unlink(sid: int, request: Request, csrf: str = Form(""), conn=Depends(get_db)):
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    with conn:
        family.unlink(conn, fam["id"], sid)
    return back("/family")


@router.post("/family/child/{sid}/grade")
def family_child_grade(sid: int, request: Request, grade: int = Form(0), csrf: str = Form(""), conn=Depends(get_db)):
    """Родитель меняет класс ребёнка. Старые ответы остаются, набор заданий берётся из нового класса."""
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    st = family.child(conn, fam["id"], sid)
    if not (config.UMEDU2 and not config.CHEM_SITE):
        raise HTTPException(404)
    with conn:
        if not students.set_grade(conn, st["id"], grade):
            raise HTTPException(400, "Выбери класс")
    return back("/family/child/%d" % sid)


@router.post("/family/child/{sid}/topic")
def family_child_topic(sid: int, request: Request, subject: str = Form(""), topic: str = Form(""),
                       csrf: str = Form(""), conn=Depends(get_db)):
    """Родитель и ученик выбирают текущую тему в одном плане."""
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    st = family.child(conn, fam["id"], sid)
    from . import junior, primary
    if not (config.UMEDU2 and not config.CHEM_SITE):
        raise HTTPException(404)
    if students.is_primary_grade(st["grade"]) and subject in primary.TOPIC_SUBJECTS:
        mod = primary
    elif students.is_junior_path(st) and junior.has_focus(st["grade"], subject):
        mod = junior
    else:
        raise HTTPException(404)
    with conn:
        if not mod.set_focus(conn, st["id"], st["grade"], subject, topic):
            raise HTTPException(400, "Такой темы нет")
    return back("/family/child/%d" % sid)


@router.post("/family/child/{sid}/gallery")
def family_child_gallery(sid: int, request: Request, gallery: str = Form(""), csrf: str = Form(""),
                         conn=Depends(get_db)):
    """Ник в галерее за ребёнка младше 14 лет ставит только родитель."""
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    st = family.child(conn, fam["id"], sid)
    if not st["minor"]:
        raise HTTPException(403, "Ученику с 14 лет эту галочку ставит он сам.")
    account.set_gallery(conn, st["id"], gallery == "1", account.BY_PARENT)
    return back("/family/child/%d" % sid)


def _parent_delete_page(request, conn, fam, *, child=None, error=None):
    minors = account.exclusive_minors(conn, fam["id"])
    if child:
        heading = "Удалить аккаунт %s" % child["display_name"]
        lead = ("Аккаунт ребёнка, его ответы, прогресс, проекты и согласие удалятся сразу и без восстановления. "
                "Сделать это можете вы: ребёнку меньше 14 лет.")
        action = "/family/child/%d/delete" % child["id"]
        names = []
    else:
        heading = "Удалить кабинет родителя"
        lead = "Кабинет родителя удалится сразу: имя, логин, пароль и согласие. Восстановить нельзя."
        action = "/family/delete"
        names = [s["display_name"] for s in minors]
    return render(request, "account/delete_form.html", conn, None, fam=fam, heading=heading, lead=lead,
                  action=action, error=error, minors=names, warn_minors=not child, need_login=False,
                  confirm_text="Я понимаю, что данные будут удалены без восстановления",
                  password_label="Ваш пароль", blocked=None, done=False)


@router.get("/family/delete", response_class=HTMLResponse)
def family_delete_page(request: Request, conn=Depends(get_db)):
    fam = _family_only(request, conn)
    return _parent_delete_page(request, conn, fam)


@router.post("/family/delete", response_class=HTMLResponse)
def family_delete(request: Request, password: str = Form(""), confirm: str = Form(""), csrf: str = Form(""),
                  conn=Depends(get_db)):
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    if confirm != "1":
        return _parent_delete_page(request, conn, fam, error="Подтвердите удаление: поставьте галочку.")
    stored = conn.execute("SELECT password_hash FROM parents WHERE id = ?", (fam["id"],)).fetchone()
    if not account.password_ok(stored["password_hash"] if stored else "", password):
        return _parent_delete_page(request, conn, fam, error="Неверный пароль.")
    account.delete_parent(conn, fam["id"])
    resp = render(request, "account/deleted.html", conn, None, parent=True, child_name="")
    family.drop_session(conn, request, resp)
    resp.delete_cookie(family.COOKIE, path="/", secure=config.COOKIE_SECURE, httponly=True, samesite="lax")
    resp.delete_cookie(auth.COOKIE, path="/", secure=config.COOKIE_SECURE, httponly=True, samesite="lax")
    return resp


@router.get("/family/child/{sid}/delete", response_class=HTMLResponse)
def family_child_delete_page(sid: int, request: Request, conn=Depends(get_db)):
    fam = _family_only(request, conn)
    st = family.child(conn, fam["id"], sid)
    if not st["minor"]:
        raise HTTPException(403, "Ученик с 14 лет удаляет аккаунт сам.")
    return _parent_delete_page(request, conn, fam, child=st)


@router.post("/family/child/{sid}/delete", response_class=HTMLResponse)
def family_child_delete(sid: int, request: Request, password: str = Form(""), confirm: str = Form(""),
                        csrf: str = Form(""), conn=Depends(get_db)):
    fam = _family_only(request, conn)
    family.check_csrf(fam, csrf)
    st = family.child(conn, fam["id"], sid)
    if not st["minor"]:
        raise HTTPException(403, "Ученик с 14 лет удаляет аккаунт сам.")
    if confirm != "1":
        return _parent_delete_page(request, conn, fam, child=st, error="Подтвердите удаление: поставьте галочку.")
    stored = conn.execute("SELECT password_hash FROM parents WHERE id = ?", (fam["id"],)).fetchone()
    if not account.password_ok(stored["password_hash"] if stored else "", password):
        return _parent_delete_page(request, conn, fam, child=st, error="Неверный пароль.")
    name = st["display_name"]
    account.delete_student(conn, st["id"])
    return render(request, "account/deleted.html", conn, None, fam=fam, parent=False, child_name=name)


@router.get("/family/start", response_class=HTMLResponse)
def family_start(request: Request, have: int = 0, conn=Depends(get_db)):
    """Вопрос родителю: есть ли уже аккаунт у ребёнка. «Нет» — форма нового аккаунта, «да» (have=1) — как ребёнок
    присылает ссылку и как добавить его в свой кабинет. После входа страница работает так же."""
    if not config.OPEN_SIGNUP:
        raise HTTPException(404)
    return render(request, "family/start.html", conn, None, fam=family.load(request, conn), have=bool(have))


def _new_child_page(request, conn, fam, error=None, form=None):
    return render(request, "family/new_child.html", conn, None, fam=fam, grades=students.signup_grades(), error=error,
                  form=form or {}, suggested=students.generate_password())


@router.get("/family/new-child", response_class=HTMLResponse)
def new_child_page(request: Request, conn=Depends(get_db)):
    if not config.OPEN_SIGNUP:
        raise HTTPException(404)
    return _new_child_page(request, conn, family.load(request, conn))


@router.post("/family/new-child", response_class=HTMLResponse)
def new_child(request: Request, pname: str = Form(""), plogin: str = Form(""), ppassword: str = Form(""),
              name: str = Form(""), grade: int = Form(0), login: str = Form(""), password: str = Form(""),
              consent: str = Form(""), csrf: str = Form(""), website: str = Form(""), conn=Depends(get_db)):
    """Одна форма: кабинет родителя (если ещё не вошёл) + аккаунт ребёнка. Согласие за обоих даёт родитель."""
    if not config.OPEN_SIGNUP:
        raise HTTPException(404)
    fam = family.load(request, conn)
    if fam:
        family.check_csrf(fam, csrf)
    ip = _client_ip(request)
    form = {"pname": pname, "plogin": plogin, "name": name, "grade": grade, "login": login}
    if website or students.signup_limited(ip):
        return _new_child_page(request, conn, fam, "Не получилось. Попробуйте через час.", form)
    if consent != "1":
        return _new_child_page(request, conn, fam, "Без согласия на обработку данных аккаунт завести нельзя.", form)
    with conn:
        pid, err = (fam["id"], None) if fam else family.signup(conn, pname, plogin, ppassword, True)
        sid = None
        if not err:
            sid, err = students.signup(conn, name, grade, login, password, True, ip, parent_id=pid)
        if not err:
            err = family.link(conn, pid, sid)
        if err:
            conn.rollback()                # не оставляем родителя без ребёнка и ребёнка без родителя
    if err:
        return _new_child_page(request, conn, fam, err, form)
    resp = back("/family")
    if not fam:
        family.set_cookie(resp, family.create_session(conn, pid))
    return resp


def _legal(conn):
    return dict(operator=config.OPERATOR, contact=config.CONTACT, version=family.CONSENT_VERSION,
                gallery_version=account.GALLERY_CONSENT_VERSION, student_name="", tg_bot=parent_bot.enabled())


@router.get("/consent", response_class=HTMLResponse)
def consent(request: Request, conn=Depends(get_db)):
    return render(request, "consent.html", conn, None, **_legal(conn))


@router.get("/privacy", response_class=HTMLResponse)
def privacy(request: Request, conn=Depends(get_db)):
    return render(request, "privacy.html", conn, None, **_legal(conn))
