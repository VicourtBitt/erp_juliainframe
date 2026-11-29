/* Copy buttons: data-copy="#input" copies an input's value, data-copy-text="#el" a textarea's text. */
document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-copy], [data-copy-text]");
  if (!button) return;
  const target = document.querySelector(button.dataset.copy || button.dataset.copyText);
  if (!target) return;
  const original = button.innerHTML;
  try {
    await navigator.clipboard.writeText(target.value);
  } catch (e) {
    target.select();
    document.execCommand("copy");
  }
  button.textContent = "Copiado!";
  setTimeout(() => (button.innerHTML = original), 1500);
});
