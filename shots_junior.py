"""Скриншоты младшего пути в /workspace/umedu-f2/shots/."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SHOTS = ROOT / "shots"
SHOTS.mkdir(exist_ok=True)

data = Path(tempfile.mkdtemp(prefix="umedu-f2-shots-"))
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
PORT = 8776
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
    page.screenshot(path=str(path), full_page=True)
    print("wrote", path, path.stat().st_size)


with sync_playwright() as p:
    try:
        browser = p.chromium.launch(channel="chrome", headless=True)
    except Exception:
        browser = p.chromium.launch(headless=True)
    context = browser.new_context(locale="ru-RU")
    page = context.new_page()

    page.goto(BASE + "/join", wait_until="domcontentloaded")
    page.fill('input[name="name"]', "Лена")
    page.check('input[name="grade"][value="6"]')
    page.fill('input[name="login"]', "lena6shot")
    page.fill('input[name="password"]', "kot-luna-27")
    page.check('input[name="consent"]')
    page.check('input[name="age14"]')
    page.locator('button:has-text("Зарегистрироваться")').click()
    page.wait_for_url("**/u2/**", timeout=10000)

    page.goto(BASE + "/u2/today", wait_until="networkidle")
    shot(page, "junior-today-6.png")
    shot(page, "junior-today-6-375.png", 375, 812)

    learn = page.locator('a[href^="/u2/learn/"]').first
    if learn.count():
        learn.click()
        page.wait_for_load_state("networkidle")
        shot(page, "junior-learn.png")
        nxt = page.locator("a.th-go, a:has-text('к заданию')").first
        if nxt.count():
            nxt.click()
            page.wait_for_load_state("networkidle")
            shot(page, "junior-task.png")
            # неверный ответ → «Почти!»
            choice = page.locator("button.jr-choice").nth(1)
            if choice.count():
                choice.click()
            else:
                page.fill('input[name="answer"]', "нет")
                page.click('button.u2-btn, button:has-text("Проверить")')
            page.wait_for_load_state("networkidle")
            shot(page, "junior-task-retry.png")
    else:
        task = page.locator('a[href^="/u2/p/"]').first
        task.click()
        page.wait_for_load_state("networkidle")
        shot(page, "junior-task.png")

    page.goto(BASE + "/u2/me", wait_until="networkidle")
    shot(page, "junior-me.png")

    page.goto(BASE + "/logout")
    # 8 класс, экзаменационный путь: карточка младшего пути на start
    page.goto(BASE + "/join", wait_until="domcontentloaded")
    page.fill('input[name="name"]', "Олег")
    page.check('input[name="grade"][value="8"]')
    page.fill('input[name="login"]', "oleg8shot")
    page.fill('input[name="password"]', "kot-luna-27")
    page.check('input[name="consent"]')
    page.check('input[name="age14"]')
    page.locator('button:has-text("Зарегистрироваться")').click()
    page.wait_for_timeout(800)
    page.goto(BASE + "/u2/start", wait_until="networkidle")
    shot(page, "junior-start-card-8.png")

    browser.close()

print("done", list(sorted(p.name for p in SHOTS.glob("*.png"))))
