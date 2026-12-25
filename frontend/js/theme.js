import { calm, h } from "./dom.js";

const root = document.documentElement;

export function themeToggle() {
  const button = h(
    "button",
    { class: "sky", type: "button", role: "switch", "aria-label": "Dark theme", onclick: flip },
    h("i", { class: "hill" }), h("i", { class: "orb" }), h("i", { class: "star" }), h("i", { class: "star" }), h("i", { class: "star" }),
  );
  const sync = () => button.setAttribute("aria-checked", root.dataset.theme === "dark");

  function flip() {
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("theme", next); } catch {}
    const apply = () => {
      root.dataset.theme = next;
      sync();
    };
    if (!document.startViewTransition || calm()) return apply();

    // The new theme spreads out from the toggle.
    const { left, top, width, height } = button.getBoundingClientRect();
    const [x, y] = [left + width / 2, top + height / 2];
    const reach = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    document.startViewTransition(apply).ready.then(() =>
      root.animate(
        { clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${reach}px at ${x}px ${y}px)`] },
        { duration: 650, easing: "cubic-bezier(.5, 0, .2, 1)", pseudoElement: "::view-transition-new(root)" },
      ),
    ).catch(() => {});
  }
  sync();
  return button;
}
