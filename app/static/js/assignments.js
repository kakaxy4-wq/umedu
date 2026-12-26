// Задания по темам (1.6.36): в форме выдачи предметы зависят от класса, темы — от предмета.
// Учителю класс берётся из выбранного «Кому» (класс или ученик), родителю класс известен — там список один.
// Без JavaScript форма работает как была: в списках вся программа группы, сервер проверит пару «предмет — тема».
(function () {
  var form = document.querySelector("[data-assign]");
  var block = document.querySelector("[data-assign-catalog]");
  if (!form || !block) return;
  var data;
  try { data = JSON.parse(block.textContent); } catch (e) { return; }
  var teacher = form.getAttribute("data-assign") === "teacher";
  var subject = form.elements.subject, topic = form.elements.topic;
  var target = teacher ? form.elements.target : null;

  function subjectsFor(grade) {
    if (!teacher) return Array.isArray(data) ? data : [];
    return (data.grades && data.grades[grade]) || [];
  }

  function gradeOf() {
    var parts = (target && target.value || "").split(":");
    if (parts[0] === "grade") return parts[1];
    if (parts[0] === "student") return String((data.students || {})[parts[1]] || "");
    return "";
  }

  function fill(select, items) {
    var keep = select.value, found = false;
    select.textContent = "";
    items.forEach(function (item) {
      select.add(new Option(item.label, item.value));
      if (item.value === keep) found = true;
    });
    select.value = found ? keep : (items.length ? items[0].value : "");
  }

  function fillTopics() {
    var entry = subjectsFor(gradeOf()).filter(function (s) { return s.id === subject.value; })[0];
    fill(topic, (entry ? entry.topics : []).map(function (t) { return { value: t, label: t }; }));
  }

  function fillSubjects() {
    fill(subject, subjectsFor(gradeOf()).map(function (s) { return { value: s.id, label: s.title }; }));
    fillTopics();
  }

  subject.addEventListener("change", fillTopics);
  if (target) target.addEventListener("change", fillSubjects);
  fillSubjects();
  document.documentElement.classList.add("assign-js");
})();
