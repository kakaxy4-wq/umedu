"""Скриншоты литературного чтения 4 класса в /workspace/umedu-g4/shots/ (1280 и 375)."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SHOTS = ROOT / "shots"
SHOTS.mkdir(exist_ok=True)

data = Path(tempfile.mkdtemp(prefix="umedu-g4-reading-"))
os.environ["CQ_DATA_DIR"] = str(data)
os.environ["CQ_UMEDU2"] = "1"
os.environ["CQ_SIGNUP"] = "1"
os.environ["CQ_SIGNUP_OPEN"] = "1"
os.environ["CQ_CHEM_SITE"] = "0"

sys.path.insert(0, str(ROOT))
from app import config  # noqa: E402
config.DATA_DIR = data
config.DB_PATH = data / "t.db"
config.UPLOAD_DIR = data / "up"
config.COOKIE_SECURE = False
config.UMEDU2 = True
config.CHEM_SITE = False
config.SIGNUP = True
config.OPEN_SIGNUP = True

from app.db import init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.content.primary_lit_banks import BANKS  # noqa: E402
import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

init_db()
PORT = 8779
ready = threading.Event()

# задание с цитатой: строки в prompt разделены « / » (как в учебнике)
TASK_IDX = next(i for i, card in enumerate(BANKS["lclas"]) if " / " in card[1])
TASK_ID = "gen-lclas-%d" % TASK_IDX
CHOICES, ANSWER = BANKS["lclas"][TASK_IDX][2], BANKS["lclas"][TASK_IDX][3]
WRONG = next(c for c in CHOICES if c != ANSWER)


def serve():
    ready.set()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


threading.Thread(target=serve, daemon=True).start()
ready.wait(2)
time.sleep(0.5)
BASE = "http://127.0.0.1:%d" % PORT


def check_width(page, name):
    """Горизонтальный скролл на узком экране: scrollWidth не должен быть больше ширины окна."""
    size = page.evaluate("""() => ({scroll: document.documentElement.scrollWidth,
                                   client: document.documentElement.clientWidth})""")
    ok = size["scroll"] <= size["client"]
    print("width", name, "scrollWidth=%d clientWidth=%d" % (size["scroll"], size["client"]),
          "OK" if ok else "OVERFLOW")
    if not ok:
        bad = page.evaluate("""() => {
          const vw = document.documentElement.clientWidth, out = [];
          document.querySelectorAll('body *').forEach(el => {
            const r = el.getBoundingClientRect();
            if (r.right > vw + 1 || r.left < -1) {
              out.push(el.tagName.toLowerCase() + (el.className ? '.' + String(el.className).split(' ').join('.') : '')
                       + ' [' + Math.round(r.left) + '..' + Math.round(r.right) + ']');
            }
          });
          return out.slice(0, 8);
        }""")
        print("  offenders:", bad)
    return ok


def check_clipping(page, name):
    """Текст кнопок и ссылок не обрезан: содержимое не шире самого элемента."""
    bad = page.evaluate("""() => {
      const out = [];
      document.querySelectorAll('button, .u2-btn, .jr-chip, .jr-choice, .jr-list a').forEach(el => {
        const cs = getComputedStyle(el);
        if (cs.display === 'none' || cs.visibility === 'hidden' || !el.clientWidth) return;
        if (el.scrollWidth > el.clientWidth + 1) {
          out.push((el.className || el.tagName) + ' [scrollWidth=' + el.scrollWidth
                   + ' clientWidth=' + el.clientWidth + ']: ' + el.textContent.trim().slice(0, 60));
        }
      });
      return out.slice(0, 8);
    }""")
    print("clip", name, "OK" if not bad else bad)


def shot(page, name, w=1280, h=900):
    page.set_viewport_size({"width": w, "height": h})
    path = SHOTS / name
    # на 375 full_page склеивает fixed-таббар посередине страницы — на время снимка делаем его обычным
    if w <= 420:
        page.evaluate("""() => {
          document.querySelectorAll('*').forEach(el => {
            const p = getComputedStyle(el).position;
            if (p === 'fixed' || p === 'sticky') {
              el.setAttribute('data-shot-pos', el.style.position);
              el.style.position = 'static';
            }
          });
        }""")
        check_width(page, name)
        check_clipping(page, name)
    else:
        check_width(page, name)
    page.screenshot(path=str(path), full_page=True)
    if w <= 420:
        page.evaluate("""() => {
          document.querySelectorAll('[data-shot-pos]').forEach(el => {
            el.style.position = el.getAttribute('data-shot-pos');
            el.removeAttribute('data-shot-pos');
          });
        }""")
    print("wrote", path, path.stat().st_size)


def wait(page):
    page.wait_for_load_state("networkidle")


with sync_playwright() as p:
    try:
        browser = p.chromium.launch(channel="chrome", headless=True)
    except Exception:
        browser = p.chromium.launch(headless=True)

    # родитель — в своём контексте, чтобы вход ребёнка не сменил его сессию
    parent_ctx = browser.new_context(locale="ru-RU")
    parent_page = parent_ctx.new_page()
    parent_page.goto(BASE + "/family/new-child", wait_until="domcontentloaded")
    parent_page.fill('input[name="pname"]', "Александр")
    parent_page.fill('input[name="plogin"]', "papa4reading")
    parent_page.fill('input[name="ppassword"]', "dlinnyi-parol")
    parent_page.fill('input[name="name"]', "Яромир")
    parent_page.check('input[name="grade"][value="4"]')
    parent_page.fill('input[name="login"]', "yaromir4reading")
    parent_page.fill('input[name="password"]', "kot-luna-27")
    parent_page.check('input[name="consent"]')
    parent_page.locator('button:has-text("Завести аккаунт")').click()
    parent_page.wait_for_url("**/family**", timeout=15000)
    child_href = "/family/child/1"  # временная база: первый ребёнок получает id 1

    # ребёнок — отдельный контекст
    ctx = browser.new_context(locale="ru-RU")
    page = ctx.new_page()
    page.goto(BASE + "/login", wait_until="domcontentloaded")
    page.fill('input[name="username"]', "yaromir4reading")
    page.fill('input[name="password"]', "kot-luna-27")
    page.locator('button[type="submit"], button:has-text("Войти")').first.click()
    page.wait_for_url("**/u2/**", timeout=10000)

    page.goto(BASE + "/u2/today", wait_until="networkidle")
    print("today has reading card:", "Литературное чтение" in page.inner_text("body"))
    shot(page, "reading-today.png")
    shot(page, "reading-today-375.png", 375, 812)

    # выбрать раздел «Чудесный мир классики» — тогда на странице предмета есть «Выбрано» и «Тренировать»
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(BASE + "/u2/p/reading", wait_until="networkidle")
    chip = page.locator('button.jr-chip:has-text("Чудесный мир классики")').first
    if chip.count():
        chip.click()
        wait(page)
    page.goto(BASE + "/u2/p/reading", wait_until="networkidle")
    subject_text = page.inner_text("body")
    print("subject has chosen/train:", "Выбрано: Чудесный мир классики" in subject_text,
          "Тренировать эту тему" in subject_text)
    shot(page, "reading-subject.png")
    shot(page, "reading-subject-375.png", 375, 812)

    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(BASE + "/u2/p/reading/" + TASK_ID, wait_until="networkidle")
    print("task prompt:", page.locator("h1.jr-prompt").inner_text().replace("\n", " | ")[:140])
    shot(page, "reading-task.png")
    shot(page, "reading-task-375.png", 375, 812)

    # первая ошибка — подсказка (ответ ещё не раскрыт)
    page.locator("button.jr-choice", has_text=WRONG).first.click()
    wait(page)
    print("wrong answer shows hint:", "Почти!" in page.inner_text("body"))
    shot(page, "reading-task-wrong-375.png", 375, 812)

    # верный ответ — разбор
    page.locator("button.jr-choice", has_text=ANSWER).first.click()
    wait(page)
    print("right answer shows explain:", "Верно!" in page.inner_text("body"))
    shot(page, "reading-task-right-375.png", 375, 812)

    parent_page.goto(BASE + child_href, wait_until="networkidle")
    parent_text = parent_page.inner_text("body")
    print("parent has school chips:", "Что сейчас проходим в школе?" in parent_text,
          "Литературное чтение" in parent_text, "Выбрано: Чудесный мир классики" in parent_text)
    shot(parent_page, "reading-parent.png")
    shot(parent_page, "reading-parent-375.png", 375, 812)

    browser.close()

print("done", sorted(p.name for p in SHOTS.glob("reading-*.png")))
