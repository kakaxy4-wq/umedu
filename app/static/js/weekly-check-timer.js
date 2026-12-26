(function () {
  var node = document.getElementById("u2-timer");
  if (!node) return;
  var left = (+node.dataset.minutes || 15) * 60;
  function tick() {
    var m = Math.floor(left / 60), s = left % 60;
    node.textContent = "Осталось " + m + ":" + (s < 10 ? "0" : "") + s + (left <= 300 ? " · осталось меньше 5 минут" : "");
    if (left <= 0) { node.textContent = "Время вышло. Можно сдавать."; return; }
    left -= 1;
    setTimeout(tick, 1000);
  }
  tick();
})();
