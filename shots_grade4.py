"""Скриншоты 4 класса в /workspace/umedu-g4/shots/ (1280 и 375)."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SHOTS = ROOT / "shots"
SHOTS.mkdir(exist_ok=True)

data = Path(tempfile.mkdtemp(prefix="umedu-g4-shots-"))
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
import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

init_db()
PORT = 8778
ready = threading.Event()


def serve():
    ready.set()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


threading.Thread(target=serve, daemon=True).start()
ready.wait(2)
time.sleep(0.5)
BASE = "http://127.0.0.1:%d" % PORT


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
    page.screenshot(path=str(path), full_page=True)
    if w <= 420:
        page.evaluate("""() => {
          document.querySelectorAll('[data-shot-pos]').forEach(el => {
            el.style.position = el.getAttribute('data-shot-pos');
            el.removeAttribute('data-shot-pos');
          });
        }""")
    print("wrote", path, path.stat().st_size)


with sync_playwright() as p:
    try:
        browser = p.chromium.launch(channel="chrome", headless=True)
    except Exception:
        browser = p.chromium.launch(headless=True)
    context = browser.new_context(locale="ru-RU")
    page = context.new_page()

    page.goto(BASE + "/family/new-child", wait_until="domcontentloaded")
    page.fill('input[name="pname"]', "Александр")
    page.fill('input[name="plogin"]', "papa4shot")
    page.fill('input[name="ppassword"]', "dlinnyi-parol")
    page.fill('input[name="name"]', "Яромир")
    page.check('input[name="grade"][value="4"]')
    page.fill('input[name="login"]', "yaromir4shot")
    page.fill('input[name="password"]', "kot-luna-27")
    page.check('input[name="consent"]')
    page.locator('button:has-text("Завести аккаунт")').click()
    page.wait_for_url("**/family**", timeout=15000)
    page.goto(BASE + "/family/child/1", wait_until="networkidle")
    shot(page, "grade4-parent-focus.png")
    shot(page, "grade4-parent-focus-375.png", 375, 812)

    # войти как ученик
    page.goto(BASE + "/login", wait_until="domcontentloaded")
    page.fill('input[name="username"]', "yaromir4shot")
    page.fill('input[name="password"]', "kot-luna-27")
    page.locator('button[type="submit"], button:has-text("Войти")').first.click()
    page.wait_for_url("**/u2/**", timeout=10000)

    page.goto(BASE + "/u2/today", wait_until="networkidle")
    shot(page, "grade4-today.png")
    shot(page, "grade4-today-375.png", 375, 812)

    # выбрать тему умножения, если чип есть
    chip = page.locator('button.jr-chip:has-text("Умножение и деление")').first
    if chip.count():
        page.set_viewport_size({"width": 1280, "height": 900})
        chip.click()
        page.wait_for_load_state("networkidle")
        shot(page, "grade4-today-focus.png")

    page.goto(BASE + "/u2/p/math", wait_until="networkidle")
    shot(page, "grade4-subject-math.png")
    shot(page, "grade4-subject-math-375.png", 375, 812)

    page.set_viewport_size({"width": 1280, "height": 900})
    task = page.locator('a[href^="/u2/p/math/"]').first
    if task.count():
        task.click()
        page.wait_for_load_state("networkidle")
        shot(page, "grade4-task.png")
        shot(page, "grade4-task-375.png", 375, 812)
        page.set_viewport_size({"width": 1280, "height": 900})
        choice = page.locator("button.jr-choice").nth(1)
        if choice.count():
            choice.click()
        else:
            page.fill('input[name="answer"]', "0")
            page.click('button.u2-btn, button:has-text("Проверить")')
        page.wait_for_load_state("networkidle")
        shot(page, "grade4-task-retry.png")
        shot(page, "grade4-task-retry-375.png", 375, 812)

    page.goto(BASE + "/u2/p/russian", wait_until="networkidle")
    shot(page, "grade4-subject-russian.png")
    shot(page, "grade4-subject-russian-375.png", 375, 812)

    page.set_viewport_size({"width": 1280, "height": 900})
    rtask = page.locator('a[href^="/u2/p/russian/"]').first
    if rtask.count():
        rtask.click()
        page.wait_for_load_state("networkidle")
        shot(page, "grade4-task-russian.png")
        shot(page, "grade4-task-russian-375.png", 375, 812)

    # выбор темы на узком экране
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(BASE + "/u2/today", wait_until="networkidle")
    shot(page, "grade4-today-focus-375.png", 375, 812)

    browser.close()

print("done", list(sorted(p.name for p in SHOTS.glob("*.png"))))
