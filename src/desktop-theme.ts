import { bindThemeToggle, initializeTheme, renderThemeToggleButton } from "./ui/theme";

import { BookOpen, Check, CircleHelp, File, LayoutGrid, Lightbulb, Link, ListTree, Search } from "lucide";
import { renderIcon } from "./ui/icons";

const theme = initializeTheme();
document.addEventListener("DOMContentLoaded", () => {
  const icons = {
    book: BookOpen,
    check: Check,
    file: File,
    grid: LayoutGrid,
    bulb: Lightbulb,
    link: Link,
    route: ListTree,
    search: Search
  };
  for (const mark of document.querySelectorAll<HTMLElement>("[data-kg-icon]")) {
    const glyph = icons[mark.dataset.kgIcon as keyof typeof icons];
    if (glyph) mark.innerHTML = renderIcon(glyph);
  }
  const slot = document.querySelector<HTMLElement>("[data-customizer-theme]");
  if (!slot) return;
  const text = (key: string) =>
    key === "topbar.themeSwitchDay" ? "Switch to day theme" : "Switch to night theme";
  slot.innerHTML = renderThemeToggleButton(theme, text);
  bindThemeToggle(slot, text);
  const help = document.querySelector<HTMLDialogElement>("#customizer-help")!;
  const helpButton = document.querySelector<HTMLButtonElement>("[data-help]")!;
  helpButton.innerHTML = renderIcon(CircleHelp);
  helpButton.addEventListener("click", () => help.showModal());
  help.addEventListener("close", () => helpButton.focus());
  help.addEventListener("click", (event) => {
    if (event.target === help) help.close();
  });

  const contextHelp = document.querySelector<HTMLDialogElement>("#context-help")!;
  document.addEventListener("click", (event) => {
    if (!(event.target instanceof Element)) return;
    const button = event.target.closest<HTMLButtonElement>("button");
    if (!button) return;
    if (button.hasAttribute("data-dialog-close")) {
      button.closest("dialog")?.close();
    } else if (button.dataset.dialogOpen) {
      const dialog = document.getElementById(button.dataset.dialogOpen);
      if (dialog instanceof HTMLDialogElement) dialog.showModal();
    } else if (button.dataset.helpText) {
      const owner = button.closest("dialog");
      if (owner) {
        const previous = owner.querySelector<HTMLElement>('[data-help-text][aria-expanded="true"]');
        previous?.setAttribute("aria-expanded", "false");
        owner.querySelector(".dialog-help-note")?.remove();
        if (previous !== button) {
          const note = document.createElement("p");
          note.className = "dialog-help-note";
          note.setAttribute("role", "status");
          note.textContent = button.dataset.helpText;
          (button.closest(".fieldline, .field") || button.parentElement)?.after(note);
          button.setAttribute("aria-expanded", "true");
        }
      } else {
        contextHelp.querySelector("h2")!.textContent = button.dataset.helpLabel || "About this setting";
        contextHelp.querySelector("[data-help-body]")!.textContent = button.dataset.helpText;
        contextHelp.showModal();
      }
    }
  });
  for (const dialog of document.querySelectorAll<HTMLDialogElement>(".workspace-dialog")) {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
    const tips = dialog.querySelectorAll<HTMLElement>("[data-help-text]");
    for (const tip of tips) {
      tip.removeAttribute("aria-haspopup");
      tip.setAttribute("aria-expanded", "false");
    }
    dialog.addEventListener("close", () => {
      dialog.querySelector(".dialog-help-note")?.remove();
      for (const tip of tips) tip.setAttribute("aria-expanded", "false");
    });
  }

  for (const form of document.querySelectorAll<HTMLFormElement>("form[data-workspace-save]")) {
    const values = () => JSON.stringify(Array.from(new FormData(form).entries()));
    const saved = values();
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    const check = () => {
      if (form.hasAttribute("data-tab-draft") || values() === saved)
        window.removeEventListener("beforeunload", warn);
      else window.addEventListener("beforeunload", warn);
    };
    form.addEventListener("input", check);
    form.addEventListener("change", check);
    const allowLeave = () => window.removeEventListener("beforeunload", warn);
    document.addEventListener("submit", (event) => {
      if (event.target === form && !event.defaultPrevented) allowLeave();
    });
    form.addEventListener("workspace-leave", allowLeave);

    const label = form.dataset.workspaceSave;
    const save = document.querySelector<HTMLButtonElement>('button[form="instance-link"]');
    const address = document.querySelector<HTMLInputElement>("#field-instance");
    const formId = form.getAttribute("id");
    if (label && formId && save && address) {
      const instanceLabel = save.title;
      const update = () => {
        const instanceChanged = address.value !== address.defaultValue;
        save.setAttribute("form", instanceChanged ? "instance-link" : formId);
        save.title = instanceChanged ? instanceLabel : label;
        save.setAttribute("aria-label", save.title);
      };
      update();
      address.addEventListener("input", update);
    }
  }

  const favicon = document.querySelector<HTMLLinkElement>("link[rel=icon]");
  if (favicon) {
    const sync = () => {
      const url =
        document.documentElement.dataset.theme === "night" ? favicon.dataset.night : favicon.dataset.day;
      if (url) favicon.href = url;
    };
    sync();
    slot.addEventListener("click", sync);
  }

  const graphNav = document.querySelector<HTMLSelectElement>("[data-graph-nav]");
  if (graphNav) {
    graphNav.addEventListener("change", () => location.assign(graphNav.value));
    // The existing graph designer serves several sections from the same document.
    const updateSection = () => {
      const section = location.hash.slice(1).split("/")[0];
      let view: string;
      if (location.pathname.startsWith("/graphs/design/")) {
        if (section === "resource") {
          const query = new URLSearchParams(decodeURIComponent(location.hash.slice("#resource/".length)));
          view = query.get("kind") === "prompts" && !query.has("fromRule") ? "prompts" : "rules";
        } else {
          view = ["questions", "question"].includes(section) ? "questions" : "query-builder";
        }
      } else if (location.pathname.startsWith("/graphs/details/")) {
        view = section === "search" ? "search" : "query-builder";
      } else return;
      for (const link of document.querySelectorAll<HTMLAnchorElement>("[data-kg-view]")) {
        if (link.dataset.kgView !== view) {
          link.removeAttribute("aria-current");
          continue;
        }
        link.setAttribute("aria-current", "page");
        graphNav.value = link.getAttribute("href")!;
        document.querySelector("[data-graph-section]")!.textContent = link.textContent;
      }
    };
    updateSection();
    window.addEventListener("hashchange", updateSection);
  }
  const statuses = document.querySelectorAll<HTMLElement>("[data-connection-status]");
  if (!statuses.length) return;
  const storyList = document.querySelector<HTMLElement>("[data-editor-stories]");
  const instanceGroup = document.querySelector<HTMLElement>(".instance-group");
  async function refreshInstanceGroup() {
    if (!instanceGroup) return;
    const reply = await fetch(location.pathname, { mode: "same-origin", cache: "no-store" });
    if (!reply.ok) return;
    const page = new DOMParser().parseFromString(await reply.text(), "text/html");
    const updated = page.querySelector(".instance-group");
    if (!updated || instanceGroup.isEqualNode(updated)) return;
    // Keep the help opener mounted, including when its dialog is already open.
    const rows = instanceGroup.querySelector(".overview-grid, .overview-empty")!;
    const focused = document.activeElement;
    const href =
      focused instanceof HTMLAnchorElement && rows.contains(focused) ? focused.getAttribute("href") : null;
    instanceGroup.querySelector("h2")!.replaceChildren(...updated.querySelector("h2")!.childNodes);
    rows.replaceWith(updated.querySelector(".overview-grid, .overview-empty")!);
    if (href) {
      const links = instanceGroup.querySelectorAll<HTMLAnchorElement>("a");
      (
        Array.from(links).find((link) => link.getAttribute("href") === href) ||
        instanceGroup.querySelector("button")
      )?.focus();
    }
  }
  let pending = false;
  let refreshRoster = false;
  async function localStatus(path: "/connection-status" | "/stories/status") {
    const reply = await fetch(path, { mode: "same-origin", cache: "no-store" });
    if (!reply.ok) throw Error();
    const data: unknown = await reply.json();
    if (
      typeof data !== "object" ||
      data === null ||
      !("connected" in data) ||
      typeof data.connected !== "boolean" ||
      !("instance" in data) ||
      typeof data.instance !== "string"
    ) {
      throw new Error("Invalid Customizer connection status.");
    }
    return { ...data, connected: data.connected, instance: data.instance };
  }
  async function refresh() {
    if (document.hidden || pending) return;
    pending = true;
    let current: { connected: boolean; instance: string } | undefined;
    if (storyList) {
      try {
        const result = await localStatus("/stories/status");
        current = result;
        const detail = result.instance === statuses[0].dataset.instance ? result : { status: "disconnected" };
        storyList.dispatchEvent(new CustomEvent("stories-status", { detail }));
      } catch {
        storyList.dispatchEvent(new CustomEvent("stories-status"));
      }
    }
    if (!current) {
      try {
        current = await localStatus("/connection-status");
      } catch {
        current = undefined;
      }
    }
    for (const status of statuses) {
      const connected = current?.connected && current.instance === status.dataset.instance;
      const label = current ? (connected ? "Connected" : "Disconnected") : "Unavailable";
      status.dataset.state = connected ? "ready" : "checking";
      if (status.textContent !== label) {
        status.textContent = label;
        refreshRoster = true;
      }
    }
    if (instanceGroup && refreshRoster && current) {
      try {
        await refreshInstanceGroup();
        refreshRoster = false;
      } catch {
        // Retry when the local app is reachable again.
      }
    }
    pending = false;
  }
  function resume() {
    if (!document.hidden) {
      refreshRoster = true;
      void refresh();
    }
  }
  document.addEventListener("visibilitychange", resume);
  if (instanceGroup || storyList) window.addEventListener("focus", resume);
  if (storyList) void refresh();
  window.setInterval(refresh, 3000);
});
