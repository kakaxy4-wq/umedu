/* Показать и скопировать пароль, который сайт придумал при регистрации.
   Отдельный файл: на страницах нельзя вставлять скрипт в HTML, это режет CSP. */
(function () {
  var input = document.getElementById("join-password");
  var show = document.getElementById("join-show");
  var copy = document.getElementById("join-copy");
  var status = document.getElementById("join-copy-status");
  if (!input || !show || !copy || !status) return;
  show.parentElement.hidden = false;
  show.addEventListener("click", function () {
    var hidden = input.type === "password";
    input.type = hidden ? "text" : "password";
    show.textContent = hidden ? "Скрыть" : "Показать";
    show.setAttribute("aria-pressed", String(hidden));
  });
  function resetCopy() {
    copy.textContent = "Скопировать";
    status.textContent = "";
  }
  input.addEventListener("input", resetCopy);
  copy.addEventListener("click", async function () {
    resetCopy();
    var value = input.value;
    try {
      await navigator.clipboard.writeText(value);
      if (value === input.value) {
        copy.textContent = "Скопировано";
        status.textContent = "Пароль в буфере обмена.";
      }
    } catch {
      status.textContent = "Не удалось скопировать. Покажите пароль и скопируйте его вручную.";
    }
  });
})();
