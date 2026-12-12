// Only public authoring views opt into drafts. Credentials never enter this store.
(() => {
  const prefix = "lodeon:draft:" + document.documentElement.dataset.packageScope + ":";
  const unsaved = new Set();
  function warn(event) {
    if (unsaved.size) {
      event.preventDefault();
      event.returnValue = "";
    }
  }
  function conflict(reload) {
    const show = () => {
      const dialog = document.getElementById("draft-conflict");
      dialog.querySelector("[data-reload-saved]").onclick = () => {
        dialog.close();
        reload();
      };
      if (!dialog.open) dialog.showModal();
    };
    if (document.readyState === "loading")
      document.addEventListener("DOMContentLoaded", show, { once: true });
    else show();
  }
  window.workspaceDrafts = {
    get(key) {
      try {
        return JSON.parse(sessionStorage.getItem(prefix + key));
      } catch {
        return null;
      }
    },
    set(key, value) {
      try {
        sessionStorage.setItem(prefix + key, JSON.stringify(value));
        unsaved.delete(key);
        return true;
      } catch {
        unsaved.add(key);
        window.addEventListener("beforeunload", warn);
        const note = document.getElementById("footnote");
        if (note)
          note.textContent = "The browser cannot keep this draft when you leave. Save your changes first.";
        return false;
      }
    },
    remove(key) {
      unsaved.delete(key);
      try {
        sessionStorage.removeItem(prefix + key);
      } catch {
        /* Storage is disabled. */
      }
    },
    conflict
  };
  document.addEventListener("DOMContentLoaded", () => {
    const drafts = window.workspaceDrafts;
    for (const mark of document.querySelectorAll("[data-saved-draft]")) {
      const key = mark.dataset.savedDraft;
      if (drafts.get(key)?.submitted) drafts.remove(key);
    }
    for (const form of document.querySelectorAll("form[data-draft-fields]")) {
      const key = form.dataset.draftKey;
      const fields = form.dataset.draftFields.split(" ").map((name) => form.elements.namedItem(name));
      const read = () => fields.map((field) => field.value);
      const revision = form.elements.revision;
      const saved = read(),
        savedRevision = revision.value,
        draft = drafts.get(key);
      const reload = () => {
        drafts.remove(key);
        location.replace(form.dataset.draftReload);
      };
      if (draft) {
        fields.forEach((field, i) => {
          field.value = draft.values[i];
        });
        if (revision.value !== draft.revision || form.hasAttribute("data-draft-conflict")) {
          revision.value = draft.revision;
          conflict(reload);
        }
      }
      const remember = (submitted = false) => {
        const values = read();
        if (
          revision.value === savedRevision &&
          JSON.stringify(values) === JSON.stringify(saved) &&
          !form.hasAttribute("data-draft-conflict")
        )
          drafts.remove(key);
        else drafts.set(key, { values, revision: revision.value, submitted });
      };
      form.addEventListener("input", () => remember());
      form.addEventListener("submit", () => remember(true));
      document.querySelector("[data-discard-draft]")?.addEventListener("click", () => drafts.remove(key));
    }
  });
})();
