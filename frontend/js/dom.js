// Small helpers for building pages. Text always goes in as text, so names from the menu can never run as HTML.

export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key in el && typeof value === "boolean") el[key] = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(3).filter((c) => c != null && c !== false));
  return el;
}

/** Turns our own drawings into an element. Never pass it text from the API or the user. */
export function art(markup) {
  const box = document.createElement("template");
  box.innerHTML = markup.trim();
  return box.content.firstElementChild;
}

const ICONS = {
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',
  tiffin: '<path d="M7 7V5a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v2"/><rect x="5" y="7" width="14" height="4.5" rx="1"/><rect x="5" y="11.5" width="14" height="4.5" rx="1"/><rect x="5" y="16" width="14" height="4.5" rx="1"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4.5 20.5c.7-4 3.6-6 7.5-6s6.8 2 7.5 6"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  star: '<path d="m12 3.5 2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.9l-5.2 2.8 1-5.9-4.3-4.1 5.9-.8z" fill="currentColor"/>',
  back: '<path d="M15 5l-7 7 7 7"/>',
};

export const icon = (name) =>
  art(`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`);

export const rupees = (n) => "₹" + n.toLocaleString("en-IN");
export const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
export const clamp = (n, low = 0, high = 1) => Math.min(high, Math.max(low, n));
export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Runs fn now and once per frame while the page scrolls or resizes, until the page is left. */
export function onScroll(fn, signal) {
  let waiting = false;
  const run = () => {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => {
      waiting = false;
      if (!signal.aborted) fn();
    });
  };
  addEventListener("scroll", run, { passive: true, signal });
  addEventListener("resize", run, { signal });
  run();
}

let toastTimer;
export function toast(message, isError = false) {
  const box = document.getElementById("toast");
  box.textContent = message;
  box.className = "show" + (isError ? " bad" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (box.className = ""), isError ? 6000 : 3000);
}

/** A modal panel. Escape, the backdrop and the close button all shut it. */
export function sheet(label, content, className = "") {
  const dialog = h("dialog", { class: `sheet glass ${className}`, "aria-label": label });
  dialog.append(
    h("button", { class: "round close", type: "button", "aria-label": "Close", onclick: () => dialog.close() }, icon("close")),
    content,
  );
  dialog.addEventListener("click", (e) => e.target === dialog && dialog.close());
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}
