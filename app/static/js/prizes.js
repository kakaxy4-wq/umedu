document.querySelectorAll("[data-prize-preset]").forEach((button) => {
  button.addEventListener("click", () => {
    const title = button.form.elements.title;
    title.value = button.dataset.prizePreset;
    title.focus();
  });
});
