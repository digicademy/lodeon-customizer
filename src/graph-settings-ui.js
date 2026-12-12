// Controls shared by the graph's Search and Graph Explorer settings.
const graphSettingsUi = (() => {
  function escape(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }
  function help(label, text) {
    return `<button type="button" class="info" aria-label="Help for ${escape(label)}" aria-haspopup="dialog"
      data-help-label="${escape(label)}" data-help-text="${escape(text)}">i</button>`;
  }
  function button(label, action, value = "", cls = "ld-button", iconName = "") {
    return `<button type="button" class="${escape(cls)}" data-setting-action="${escape(action)}" data-setting-value="${escape(value)}">${iconName ? workspaceUiIcon(iconName) : ""}${escape(label)}</button>`;
  }
  function choice(label, action, value, selected, cls = "ui-segment") {
    return `<button type="button" class="${escape(cls)}" aria-pressed="${Boolean(selected)}" data-setting-action="${escape(action)}" data-setting-value="${escape(value)}">${escape(label)}</button>`;
  }
  function section(title, content, explanation = "") {
    return `<section class="setting-box"><header class="ui-section-heading"><h2>${escape(title)}</h2>${explanation ? help(title, explanation) : ""}</header><div class="setting-content">${content}</div></section>`;
  }
  function choices(title, content) {
    return `<div class="setting-choices" role="group" aria-label="${escape(title)}">${content}</div>`;
  }
  function line(label, value, controls) {
    return `<div class="setting-line"><div><b>${escape(label)}</b><small>${escape(value)}</small></div>${controls}</div>`;
  }
  function field(key, label, value, explanation = "", type = "text", options = []) {
    const attrs = `id="gs-field-${escape(key)}" data-setting-field="${escape(key)}"`;
    let control;
    if (type === "textarea" || type === "area")
      control = `<textarea ${attrs} rows="4">${escape(value)}</textarea>`;
    else if (type === "select")
      control = `<select ${attrs}>${options.map(([id, text]) => `<option value="${escape(id)}"${id === value ? " selected" : ""}>${escape(text)}</option>`).join("")}</select>`;
    else control = `<input ${attrs} type="${escape(type)}" value="${escape(value)}">`;
    return `<div class="fieldline"><div class="fl"><label for="gs-field-${escape(key)}">${escape(label)}</label>${explanation ? help(label, explanation) : ""}</div>${control}</div>`;
  }
  return { escape, icon: workspaceUiIcon, help, button, choice, choices, section, line, field };
})();
