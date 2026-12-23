// umedu 2.0: темы оформления (1.6.24) — новогодняя, спокойная, ночная и «как в системе».
// Выбор хранится на сервере (u2_prefs.bg_theme, app/u2_theme.py) и приходит с каждой страницей на <html>:
// data-bg — какая тема показана (без явного выбора — сезонный дефолт), data-bg-choice — сам выбор,
// data-theme — светлая/тёмная палитра u2.css. Скрипт стоит в <head> и до отрисовки ничего не переключает:
// вспышки (FOUC) нет. localStorage (u2-bg-theme) — зеркало явного выбора с сервера.
(function () {
  var KEY = "u2-bg-theme", root = document.documentElement;
  root.classList.add("js");   // класс js — переключатель темы в шапке показан только с JavaScript
  function store(t) {
    try { if (t) localStorage.setItem(KEY, t); else localStorage.removeItem(KEY); } catch (e) { /* приватный режим */ }
  }
  try { localStorage.removeItem("u2-theme"); } catch (e) { /* прежний ключ «светлая/тёмная» больше не нужен */ }
  store(root.getAttribute("data-bg-choice") || "");   // сервер — источник истины: его выбор важнее того, что помнил браузер
  function csrf() { return (document.querySelector('meta[name="csrf"]') || {}).content || ""; }
  function apply(theme) {
    // data-theme у кнопок темы — с сервера (u2_theme.LEGACY): calm и ny — light, dark — dark, system — нет атрибута
    var b = document.querySelector('[data-bg-set="' + theme + '"]');
    var legacy = b ? b.getAttribute("data-bg-theme") : "";
    root.setAttribute("data-bg", theme);
    root.setAttribute("data-bg-choice", theme);
    if (legacy) root.setAttribute("data-theme", legacy); else root.removeAttribute("data-theme");
    document.querySelectorAll("[data-bg-set]").forEach(function (el) {
      el.setAttribute("aria-pressed", el.getAttribute("data-bg-set") === theme ? "true" : "false");
    });
  }
  function endpoint() {
    // На /u2 и в кабинете родителя меню отправляет форму на свой адрес (/u2/me/theme или /family/theme).
    var form = document.querySelector("[data-u2-theme] form");
    return (form && form.getAttribute("action")) || "/u2/me/theme";
  }
  function save(theme) {
    // Серверу — выбор, ответ не нужен: тема уже применена, следующую страницу он отдаст с ней.
    var token = csrf();
    if (!token || !window.fetch) return;
    fetch(endpoint(), {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json",
        "X-Requested-With": "fetch", "X-CSRF-Token": token },
      body: "theme=" + encodeURIComponent(theme)
    }).catch(function () { /* сети нет: тема применена только в этом окне, сервер узнает при следующем клике */ });
  }
  document.addEventListener("DOMContentLoaded", function () {
    var sw = document.querySelector("[data-u2-theme]");
    var btn = sw && sw.querySelector(".u2-theme-btn"), menu = sw && sw.querySelector(".u2-theme-menu");
    if (btn && menu) {
      var set_open = function (on) { menu.hidden = !on; btn.setAttribute("aria-expanded", on ? "true" : "false"); };
      var options = function () { return Array.prototype.slice.call(menu.querySelectorAll(".u2-theme-opt")); };
      var current = function () {
        return menu.querySelector('.u2-theme-opt[aria-pressed="true"]') || menu.querySelector(".u2-theme-opt");
      };
      btn.addEventListener("click", function () { set_open(menu.hidden); if (!menu.hidden) current().focus(); });
      // клавиатура: ↓ на кнопке открывает меню, ↑/↓ ходят по темам, Esc закрывает и возвращает фокус кнопке
      sw.addEventListener("keydown", function (e) {
        var opts = options(), i = opts.indexOf(document.activeElement);
        if (e.key === "ArrowDown" && menu.hidden && document.activeElement === btn) {
          e.preventDefault(); set_open(true); current().focus();
        } else if (e.key === "Escape" && !menu.hidden) {
          e.preventDefault(); set_open(false); btn.focus();
        } else if (i >= 0 && e.key === "ArrowDown") {
          e.preventDefault(); opts[(i + 1) % opts.length].focus();
        } else if (i >= 0 && e.key === "ArrowUp") {
          e.preventDefault(); opts[(i - 1 + opts.length) % opts.length].focus();
        }
      });
      // фокус ушёл из переключателя (Tab) или клик мимо — закрыть
      sw.addEventListener("focusout", function (e) { if (!sw.contains(e.relatedTarget)) set_open(false); });
      document.addEventListener("click", function (e) { if (!menu.hidden && !sw.contains(e.target)) set_open(false); });
    }
    // выбор темы — меню в шапке или плитки на «Я»: применить сразу, запомнить, отправить на сервер
    document.addEventListener("click", function (e) {
      var b = e.target.closest && e.target.closest("[data-bg-set]");
      if (!b) return;
      if (!window.fetch || !csrf()) return;   // без fetch форма уйдёт на сервер сама (с перезагрузкой страницы)
      e.preventDefault();
      var theme = b.getAttribute("data-bg-set");
      apply(theme);
      store(theme);
      save(theme);
      if (sw && sw.contains(b) && menu && !menu.hidden) { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); btn.focus(); }
    });
  });
})();

// «Разобраться»: после двух ошибок подряд сервер присылает theory — показываем карточку возврата к теории.
window.u2Theory = function (data) {
  var el = document.querySelector("[data-th-offer]");
  if (el && data && data.theory) el.hidden = false;
};

// «Разобраться»: линия прогресса чтения; кнопка «к заданию» закрепляется, когда ученик дошёл до «Типичных ошибок».
document.addEventListener("DOMContentLoaded", function () {
  var toc = document.querySelector(".th-toc");
  if (!toc) return;
  var tick = function () {
    var max = document.documentElement.scrollHeight - window.innerHeight;
    toc.style.setProperty("--p", max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)).toFixed(3) : 1);
  };
  window.addEventListener("scroll", tick, { passive: true });
  tick();
  var cta = document.querySelector("[data-th-cta]"), mist = document.getElementById("mistakes");
  if (cta && mist && "IntersectionObserver" in window) {
    new IntersectionObserver(function (e) {
      cta.classList.toggle("is-float", e[0].isIntersecting || e[0].boundingClientRect.top < 0);
    }).observe(mist);
  }
});

// «Подсказка» на десктопе (>=1024 px): подсказка раскрывается в прилипающей панели под кнопкой, и прокрутка к якорю
// #hints не нужна — иначе браузер после отправки формы крутил бы страницу (панель уезжала из-под взгляда). Запоминаем
// позицию перед отправкой и возвращаем её после перезагрузки. Без JavaScript — как раньше, якорем.
(function () {
  var KEY = "u2-hint-scroll";
  function wide() { return window.matchMedia("(min-width: 1024px)").matches; }
  function get() { try { return sessionStorage.getItem(KEY); } catch (e) { return null; } }
  if (wide() && window.location.hash === "#hints" && get() !== null) {
    var y = get();
    try { sessionStorage.removeItem(KEY); } catch (e) { /* приватный режим */ }
    window.history.replaceState(null, "", window.location.pathname + window.location.search);   // якоря больше нет
    document.addEventListener("DOMContentLoaded", function () { window.scrollTo(0, Number(y) || 0); });
  }
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (wide() && form && /\/hint$/.test(form.action)) {
      try { sessionStorage.setItem(KEY, String(window.pageYOffset)); } catch (err) { /* ничего */ }
    }
  }, true);
})();
