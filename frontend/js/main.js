import { loadUser, state } from "./api.js";
import { header } from "./header.js";
import { h, onScroll, toast } from "./dom.js";
import { landing } from "./landing.js";
import { profilePage, signInPage } from "./account.js";
import { findPage, restaurantPage } from "./find.js";
import { orderPage, ordersPage } from "./orders.js";
import { geniePage } from "./genie.js";
import { groupPage } from "./group.js";

const main = document.getElementById("main");
const bar = document.getElementById("bar");

// Pattern, page, and whether it needs someone signed in.
const ROUTES = [
  [/^\/$/, (args) => (state.user ? findPage : landing)(args)],
  [/^\/restaurant\/([^/]+)$/, restaurantPage, true],
  [/^\/genie$/, geniePage, true],
  [/^\/group\/([^/]+)$/, groupPage],
  [/^\/orders$/, ordersPage, true],
  [/^\/orders\/([^/]+)$/, orderPage, true],
  [/^\/signin$/, signInPage],
  [/^\/profile$/, profilePage, true],
];

let leaving = new AbortController();

async function show(focus = true) {
  leaving.abort();
  leaving = new AbortController();
  const { signal } = leaving;
  const [pattern, page, needsUser] = ROUTES.find(([p]) => p.test(location.pathname)) || [/^/, notFound];
  if (needsUser && !state.user) return go("/signin", true);
  const [, id] = location.pathname.match(pattern);
  document.title = "Twiggy";
  header(bar);
  document.getElementById("pill").hidden = !/^\/($|restaurant)/.test(location.pathname);
  let content;
  try {
    content = await page({ id: id && decodeURIComponent(id), params: new URLSearchParams(location.search), signal });
  } catch (error) {
    if (signal.aborted || error.name === "AbortError") return;
    content = h("div", { class: "narrow page" }, h("h1", {}, "This page did not load"), h("p", {}, error.message),
      h("p", { class: "row" }, h("button", { class: "btn", type: "button", onclick: () => show() }, "Try again")));
  }
  if (signal.aborted) return;
  main.replaceChildren(content);
  if (focus) {
    scrollTo({ top: 0, behavior: "instant" });
    main.focus({ preventScroll: true });
  }
}

function notFound() {
  return h("div", { class: "narrow page" }, h("h1", {}, "There is no page here"), h("p", {}, h("a", { href: "/" }, "Go to the home page")));
}

export function go(path, replace = false) {
  history[replace ? "replaceState" : "pushState"](null, "", path);
  return show();
}

document.addEventListener("click", (e) => {
  const link = e.target.closest?.("a[href^='/']");
  if (!link || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || link.target || link.pathname.startsWith("/docs")) return;
  e.preventDefault();
  go(link.getAttribute("href"));
});
addEventListener("popstate", () => show());
addEventListener("go", (e) => go(e.detail));
addEventListener("userchange", () => header(bar));
addEventListener("signedout", () => {
  toast("You were signed out. Sign in to carry on.", true);
  go("/signin");
});

onScroll(() => bar.classList.toggle("lifted", scrollY > 12), new AbortController().signal);

await loadUser().catch((error) => toast(error.message, true));
show(false);
