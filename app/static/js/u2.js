// umedu 2.0: тема оформления. Выбор хранится в браузере; без выбора — как в системе (prefers-color-scheme).
(function () {
  var KEY = "u2-theme";
  function get() { try { return localStorage.getItem(KEY) || ""; } catch (e) { return ""; } }
  function apply(t) {
    if (t) document.documentElement.setAttribute("data-theme", t);
    else document.documentElement.removeAttribute("data-theme");
  }
  apply(get());   // скрипт в <head> — тема ставится до отрисовки, без вспышки
  document.addEventListener("DOMContentLoaded", function () {
    var btns = document.querySelectorAll("[data-theme-set]");
    function mark() {
      var cur = get();
      btns.forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-theme-set") === cur ? "true" : "false"); });
    }
    btns.forEach(function (b) {
      b.addEventListener("click", function () {
        var t = b.getAttribute("data-theme-set");
        try { t ? localStorage.setItem(KEY, t) : localStorage.removeItem(KEY); } catch (e) { /* приватный режим */ }
        apply(t);
        mark();
      });
    });
    mark();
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
