document.addEventListener("DOMContentLoaded", () => {
  document.querySelector("[data-reopen]")?.closest("dialog")?.showModal();
  const form = document.querySelector("#graph-connection");
  if (!form) return;
  const status = form.querySelector("#endpoint-status");
  const test = form.querySelector("#test-endpoint");
  const initial = new URLSearchParams(new FormData(form)).toString();
  const footnote = document.querySelector("#footnote");
  const saved = footnote.textContent;
  const update = () => {
    footnote.textContent = new URLSearchParams(new FormData(form)).toString() === initial
      ? saved : "Connection settings · unsaved changes";
  };
  const ready = status.textContent;
  let pending;
  function resetTest() {
    pending?.abort();
    pending = null;
    test.disabled = false;
    status.setAttribute("role", "status");
    status.textContent = ready;
  }
  const choices = form.querySelectorAll("[data-method]");
  function selectMethod(value) {
    for (const choice of choices) choice.setAttribute("aria-pressed", String(choice.dataset.method === value));
    form.elements.method.value = value;
  }
  form.addEventListener("input", event => {
    if (event.target.name === "endpoint") resetTest();
    update();
  });
  form.addEventListener("change", update);
  for (const button of choices) {
    button.addEventListener("click", () => {
      selectMethod(button.dataset.method);
      form.dispatchEvent(new Event("change", {bubbles: true}));
      resetTest();
    });
  }
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const data = new URLSearchParams(new FormData(form));
    const submitter = event.submitter;
    if (submitter) submitter.disabled = true;
    try {
      const response = await fetch(form.action, {method:"POST", body:data});
      if (response.status === 409) {
        window.workspaceDrafts.conflict(() => {
          form.dispatchEvent(new Event("workspace-leave"));
          location.replace(location.pathname);
        });
        return;
      }
      if (!response.ok) {
        const page = new DOMParser().parseFromString(await response.text(), "text/html");
        throw Error(page.querySelector('[role="alert"]')?.textContent || "Could not save this connection.");
      }
      if (new URLSearchParams(new FormData(form)).toString() === data.toString()) {
        form.dispatchEvent(new Event("workspace-leave"));
      }
      location.assign(response.url);
    } catch (error) {
      footnote.textContent = error.message;
    } finally { if (submitter) submitter.disabled = false; }
  });
  test.addEventListener("click", async () => {
    const endpoint = form.elements.endpoint;
    if (!endpoint.value.trim() || !endpoint.reportValidity()) {
      endpoint.focus();
      status.setAttribute("role", "alert");
      status.textContent = "Enter the full HTTP or HTTPS address of the query service.";
      return;
    }
    if (!form.elements.method.value) {
      choices[0].focus();
      status.setAttribute("role", "alert");
      status.textContent = "Choose GET or POST to test this endpoint.";
      return;
    }
    const controller = new AbortController();
    pending = controller;
    test.disabled = true;
    status.setAttribute("role", "status");
    status.textContent = "Testing the endpoint…";
    const data = new URLSearchParams();
    for (const name of ["id", "revision", "instance", "method", "endpoint"])
      data.set(name, form.elements.namedItem(name).value);
    try {
      const response = await fetch("/graphs/test", {method: "POST", body: data, signal: controller.signal});
      const result = await response.json();
      if (!response.ok) throw new Error(result.message || "The connection test failed.");
      status.textContent = result.message;
    } catch (error) {
      if (controller.signal.aborted) return;
      status.setAttribute("role", "alert");
      status.textContent = error.message;
    } finally {
      if (pending === controller) { pending = null; test.disabled = false; }
    }
  });
});
