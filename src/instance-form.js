// Switching instance returns to the overview. Preserve edits if the user cancels.
(() => {
  const connection = document.querySelector(".instance-connection");
  if (!connection) return;
  const forms = [...document.forms].filter((form) => form.closest("main"));
  /** @param {HTMLFormElement} form */
  const snapshot = (form) =>
    JSON.stringify([...new FormData(form)].map(([name, value]) => [name, String(value)]));
  const initial = forms.map(snapshot);
  connection.addEventListener("submit", (event) => {
    if (
      forms.some((form, index) => snapshot(form) !== initial[index]) &&
      !window.confirm("Discard your unsaved edits and save the instance connection?")
    ) {
      event.preventDefault();
    }
  });
})();
