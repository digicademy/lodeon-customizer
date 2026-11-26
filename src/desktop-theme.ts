import { bindThemeToggle, initializeTheme, renderThemeToggleButton } from "./ui/theme";

import { BookOpen, Check, CircleHelp, File, LayoutGrid, Lightbulb, Link, ListTree, Search, X } from "lucide";
import { renderIcon } from "./ui/icons";

const theme = initializeTheme();
document.addEventListener("DOMContentLoaded", () => {
  const icons = {book: BookOpen, check: Check, file: File, grid: LayoutGrid, bulb: Lightbulb, link: Link, route: ListTree, search: Search};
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
  help.querySelector("[data-help-close]")!.innerHTML = renderIcon(X);
  helpButton.addEventListener("click", () => help.showModal());
  help.addEventListener("close", () => helpButton.focus());
  help.addEventListener("click", event => { if (event.target === help) help.close(); });

  const favicon = document.querySelector<HTMLLinkElement>("link[rel=icon]");
  if (favicon) {
    const sync = () => {
      const url = document.documentElement.dataset.theme === "night" ? favicon.dataset.night : favicon.dataset.day;
      if (url) favicon.href = url;
    };
    sync();
    slot.addEventListener("click", sync);
  }

  const shell = document.querySelector<HTMLElement>(".kg-shell");
  if (shell && !document.getElementById("graph-canvas")) {
    const selectSection = () => {
      const section = location.hash.slice(1).split("/")[0];
      const guided = ["classes", "class", "new-class", "ontology", "term", "relationship", "search", "sources"].includes(section);
      const view = location.pathname.includes("/graphs/edit/") ? "access" : section === "search" ? "search" : "vocabulary";
      for (const menu of shell.querySelectorAll<HTMLElement>("[data-kg-menu]")) {
        menu.hidden = (menu.dataset.kgMenu === "guided") !== guided;
        for (const entry of menu.querySelectorAll<HTMLElement>("[data-kg-view]")) {
          if (entry.dataset.kgView === view) entry.setAttribute("aria-current", "page");
          else entry.removeAttribute("aria-current");
        }
      }
    };
    if (!document.getElementById("resource-screen")) {
      selectSection();
      window.addEventListener("hashchange", selectSection);
    }
  }
  const instance = shell && document.querySelector<HTMLInputElement>(".instance-url");
  instance?.addEventListener("input", () => instance.form?.toggleAttribute("data-edited", instance.value !== instance.defaultValue));

  const folder = document.querySelector<HTMLInputElement>("#field-folder");
  const folderAction = document.querySelector<HTMLButtonElement>("[data-folder-action]");
  if (folder && folderAction) {
    const current = folder.form?.querySelector<HTMLInputElement>('[name="current"]')?.value;
    folder.addEventListener("input", () => {
      folderAction.textContent = folder.value === current ? "Reload configuration" : "Use folder";
    });
  }

  const status = document.querySelector<HTMLElement>("[data-connection-status]");
  if (!status) return;
  let pending = false;
  async function refresh() {
    if (!status || document.hidden || pending) return;
    pending = true;
    let connected = false;
    let label = "Disconnected";
    try {
      const reply = await fetch("/connection-status", { mode: "same-origin", cache: "no-store" });
      if (!reply.ok) throw Error();
      const current = await reply.json();
      connected = current.connected && current.instance === status.dataset.instance;
      if (connected) label = "Connected";
    } catch {
      label = "Unavailable";
    } finally {
      pending = false;
    }
    status.dataset.state = connected ? "ready" : "checking";
    if (status.textContent !== label) status.textContent = label;
  }
  document.addEventListener("visibilitychange", refresh);
  window.setInterval(refresh, 3000);
});
