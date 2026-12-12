function graphAuthoringPost(graphKey, getRevision, view = "query-builder") {
  const url = "/graphs/" + view + "/" + encodeURIComponent(graphKey);
  return async (action, fields = {}, options = {}) => {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...fields, action, revision: getRevision() }),
      ...options
    });
    const value = await response.json();
    if (!response.ok)
      throw Object.assign(new Error(value.message || "The operation could not be completed."), {
        status: response.status
      });
    return value;
  };
}

// One graph-scoped model choice and the same review for every authoring action.
function createGraphAuthoring({ state, post, onSelection }) {
  const chooser = document.getElementById("author-model-dialog");
  const review = document.getElementById("author-input-dialog");
  const list = chooser.querySelector(".author-model-list");
  const errorNote = chooser.querySelector("[data-author-error]");
  const recipient = review.querySelector("[data-author-recipient]");
  const messages = review.querySelector("[data-author-messages]");
  const progress = review.querySelector("[data-author-progress]");
  const send = review.querySelector("[data-author-send]");
  let active = null;
  let choosing = false;
  let rosterRequest = 0;

  const element = (tag, text) => {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  };
  const choice = () => state.models.find((row) => row.id === state.model);
  const selected = () => (choice()?.available === false ? null : choice() || null);
  const cancelled = () => new DOMException("Suggestion cancelled.", "AbortError");

  function sourceLabel(model) {
    return model.source === "instance" ? "Instance model" : "Personal model";
  }
  function chooserLabels() {
    const label = selected()?.label || (state.model ? "Model unavailable" : "Manual editing");
    for (const name of document.querySelectorAll("[data-author-name]")) name.textContent = label;
  }
  function drawChoices() {
    list.replaceChildren();
    if (!state.models.length)
      list.append(element("p", "Add a model under Models or connect a workbench that shares its models."));
    for (const row of [...state.models, { id: "", label: "Manual editing" }]) {
      const button = element("button", "");
      button.type = "button";
      button.className = "ui-list-row author-choice";
      button.disabled = row.available === false;
      button.setAttribute("aria-pressed", String(row.id === state.model));
      const copy = element("span", "");
      copy.className = "rowcopy";
      let detail = row.id ? sourceLabel(row) : "Draw and write directly";
      if (row.provider) detail += " · " + row.provider;
      if (row.id && state.models.some((other) => other.id !== row.id && other.label === row.label))
        detail += " · " + (row.profileId || row.id);
      if (row.available === false) detail += " · Unavailable";
      copy.append(element("strong", row.label), element("small", detail));
      button.append(copy, element("span", row.id === state.model ? "✓" : ""));
      button.addEventListener("click", async () => {
        if (choosing) return;
        if (row.id === state.model) {
          chooser.close();
          return;
        }
        choosing = true;
        list.inert = true;
        try {
          Object.assign(state, await post("choose-model", { model: row.id }));
          chooserLabels();
          onSelection?.();
          if (chooser.open) chooser.close();
        } catch (error) {
          errorNote.textContent = error.message;
          errorNote.hidden = false;
        } finally {
          choosing = false;
          list.inert = false;
        }
      });
      list.append(button);
    }
  }
  async function choose() {
    if (chooser.open) return;
    const seq = ++rosterRequest;
    errorNote.hidden = true;
    list.replaceChildren(element("p", "Loading available models…"));
    chooser.showModal();
    try {
      const roster = await post("authoring-models");
      if (!chooser.open || seq !== rosterRequest) return;
      const before = selected()?.id;
      Object.assign(state, roster);
      chooserLabels();
      if (before !== selected()?.id) onSelection?.();
      drawChoices();
    } catch (error) {
      if (!chooser.open || seq !== rosterRequest) return;
      list.replaceChildren();
      errorNote.textContent = error.message;
      errorNote.hidden = false;
    }
  }

  function cancelTicket(task) {
    if (task.requestId) post("cancel", { requestId: task.requestId }, { keepalive: true }).catch(() => {});
  }
  function finish(task, result, error) {
    if (active !== task) return;
    active = null;
    if (review.open) review.close();
    if (error) task.reject(error);
    else task.resolve(result);
  }
  function cancel() {
    if (!active) return;
    const task = active;
    cancelTicket(task);
    task.controller.abort();
    finish(task, null, cancelled());
  }
  function showInput(prepared) {
    const model = prepared.model;
    recipient.textContent =
      "Send to " + model.label + " · " + sourceLabel(model) + (model.provider ? " · " + model.provider : "");
    const disclosure = review.querySelector("[data-author-instance]");
    disclosure.hidden = model.source !== "instance";
    if (!disclosure.hidden)
      disclosure.textContent =
        "Your workbench at " +
        model.instance +
        " will send these messages to its model provider. Its trace settings may record them.";
    messages.replaceChildren();
    for (const [index, call] of prepared.calls.entries()) {
      if (prepared.calls.length > 1) messages.append(element("h3", index + 1 + ". " + call.label));
      for (const message of call.messages) {
        const block = document.createElement("section");
        const heading = element(
          prepared.calls.length > 1 ? "h4" : "h3",
          message.role === "system" ? "System instruction" : "User message"
        );
        const content = element("pre", message.content);
        content.tabIndex = 0;
        content.setAttribute("aria-label", heading.textContent);
        block.append(heading, content);
        messages.append(block);
      }
    }
    progress.textContent = "";
    send.disabled = false;
  }
  async function prepare(task, suggestion, fields) {
    try {
      // If the dialog closes during preparation, release the returned ticket.
      const prepared = await post("prepare", { ...fields, model: task.model.id, suggestion });
      task.requestId = prepared.requestId;
      if (active !== task) {
        cancelTicket(task);
        return;
      }
      showInput(prepared);
    } catch (error) {
      finish(task, null, error);
    }
  }
  function request(suggestion, fields) {
    const model = selected();
    if (!model) {
      choose();
      return Promise.reject(new Error("Choose an authoring model, then request a suggestion."));
    }
    if (active) return Promise.reject(new Error("Finish or cancel the current suggestion first."));
    return new Promise((resolve, reject) => {
      const task = { model, resolve, reject, controller: new AbortController() };
      active = task;
      recipient.textContent = model.label + " · " + sourceLabel(model);
      review.querySelector("[data-author-instance]").hidden = true;
      messages.replaceChildren();
      send.disabled = true;
      progress.textContent = "Preparing the input for review…";
      review.showModal();
      prepare(task, suggestion, fields);
    });
  }
  send.addEventListener("click", async () => {
    const task = active;
    if (!task?.requestId || send.disabled) return;
    send.disabled = true;
    progress.textContent = "Waiting for " + task.model.label + "…";
    try {
      const result = await post(
        "generate",
        { requestId: task.requestId },
        { signal: task.controller.signal }
      );
      finish(task, result);
    } catch (error) {
      finish(task, null, error);
    }
  });
  review.addEventListener("click", (event) => {
    if (event.target === review || event.target.closest("[data-dialog-close]")) cancel();
  });
  review.addEventListener("cancel", (event) => {
    event.preventDefault();
    cancel();
  });
  review.addEventListener("close", () => {
    if (!review.open) cancel();
  });
  window.addEventListener("pagehide", cancel);
  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-author-choose]")) choose();
  });
  chooserLabels();
  return { choose, selected, request, cancel, sourceLabel };
}
