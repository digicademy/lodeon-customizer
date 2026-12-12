document.addEventListener("DOMContentLoaded", () => {
  document.querySelector("[data-reopen]")?.closest("dialog")?.showModal();
  const form = document.getElementById("graph-connection");
  const status = document.getElementById("endpoint-status");
  const test = document.getElementById("test-endpoint");
  const footnote = document.getElementById("footnote");
  if (!(form instanceof HTMLFormElement) || !status || !(test instanceof HTMLButtonElement) || !footnote)
    return;

  const values = () => {
    const data = new URLSearchParams();
    for (const [name, value] of new FormData(form)) data.append(name, String(value));
    return data;
  };
  const initial = values().toString();
  const saved = footnote.textContent;
  const update = () => {
    footnote.textContent = values().toString() === initial ? saved : "Connection settings · unsaved changes";
  };
  const ready = status.textContent;
  /** @type {AbortController | null} */
  let pending = null;
  const resetTest = () => {
    pending?.abort();
    pending = null;
    test.disabled = false;
    status.setAttribute("role", "status");
    status.textContent = ready;
  };
  const choices = [...form.querySelectorAll("button")].filter((button) => button.hasAttribute("data-method"));
  const method = form.elements.namedItem("method");
  const endpoint = form.elements.namedItem("endpoint");
  if (!(method instanceof HTMLInputElement) || !(endpoint instanceof HTMLInputElement)) return;
  form.addEventListener("input", (event) => {
    if (event.target === endpoint) resetTest();
    update();
  });
  form.addEventListener("change", update);
  for (const button of choices) {
    button.addEventListener("click", () => {
      const value = button.dataset.method;
      if (value !== "GET" && value !== "POST") return;
      method.value = value;
      for (const choice of choices) choice.setAttribute("aria-pressed", String(choice === button));
      form.dispatchEvent(new Event("change", { bubbles: true }));
      resetTest();
    });
  }
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = values();
    const submitter =
      event.submitter instanceof HTMLButtonElement || event.submitter instanceof HTMLInputElement
        ? event.submitter
        : null;
    if (submitter) submitter.disabled = true;
    try {
      const response = await fetch(form.action, { method: "POST", body: data });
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
      if (values().toString() === data.toString()) {
        form.dispatchEvent(new Event("workspace-leave"));
      }
      location.assign(response.url);
    } catch (error) {
      footnote.textContent = error instanceof Error ? error.message : "Could not save this connection.";
    } finally {
      if (submitter) submitter.disabled = false;
    }
  });
  test.addEventListener("click", async () => {
    if (!endpoint.value.trim() || !endpoint.reportValidity()) {
      endpoint.focus();
      status.setAttribute("role", "alert");
      status.textContent = "Enter the full HTTP or HTTPS address of the query service.";
      return;
    }
    if (!method.value) {
      choices[0]?.focus();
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
    try {
      const current = new FormData(form);
      for (const name of ["id", "revision", "instance", "method", "endpoint"]) {
        const value = current.get(name);
        if (typeof value !== "string")
          throw new Error("The endpoint test is missing its " + name + " field.");
        data.set(name, value);
      }
      const response = await fetch("/graphs/test", { method: "POST", body: data, signal: controller.signal });
      /** @type {unknown} */
      const result = await response.json();
      if (
        !result ||
        typeof result !== "object" ||
        !("message" in result) ||
        typeof result.message !== "string"
      ) {
        throw new Error("The endpoint test did not return a message.");
      }
      if (!response.ok) throw new Error(result.message || "The connection test failed.");
      status.textContent = result.message;
    } catch (error) {
      if (controller.signal.aborted) return;
      status.setAttribute("role", "alert");
      status.textContent = error instanceof Error ? error.message : "The connection test failed.";
    } finally {
      if (pending === controller) {
        pending = null;
        test.disabled = false;
      }
    }
  });
});
