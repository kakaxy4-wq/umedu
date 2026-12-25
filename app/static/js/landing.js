/* Лендинг: переключатель треков в превью «Сегодня» — 3–4 класс, 5–8 класс, 9–10 · ОГЭ/ЕГЭ.
   Отдельный файл: на страницах нельзя вставлять скрипт в HTML, это режет CSP.
   Без JavaScript остаётся первый трек: панели второго и третьего скрыты атрибутом hidden в самой разметке. */
(function () {
  var list = document.querySelector("[data-ld-tracks]");
  if (!list) return;
  var tabs = Array.prototype.slice.call(list.querySelectorAll('[role="tab"]'));
  if (tabs.length < 2) return;

  function show(tab) {
    tabs.forEach(function (other) {
      var on = other === tab;
      other.setAttribute("aria-selected", on ? "true" : "false");
      other.tabIndex = on ? 0 : -1;
      var panel = document.getElementById(other.getAttribute("aria-controls") || "");
      if (panel) panel.hidden = !on;
    });
  }

  tabs.forEach(function (tab, index) {
    tab.addEventListener("click", function () { show(tab); });
    // клавиатура, как в привычных вкладках: ← → ходят по трекам и сразу переключают, Home и End — в края
    tab.addEventListener("keydown", function (event) {
      var last = tabs.length - 1;
      var next = event.key === "ArrowRight" ? tabs[(index + 1) % tabs.length]
        : event.key === "ArrowLeft" ? tabs[(index - 1 + tabs.length) % tabs.length]
        : event.key === "Home" ? tabs[0]
        : event.key === "End" ? tabs[last]
        : null;
      if (!next) return;
      event.preventDefault();
      next.focus();
      show(next);
    });
  });
})();
