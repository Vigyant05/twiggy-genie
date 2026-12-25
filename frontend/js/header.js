import { api, state } from "./api.js";
import { sprig } from "./art.js";
import { h, icon, rupees, toast } from "./dom.js";
import { allergenNames, DIETS, startGuest } from "./profile.js";
import { themeToggle } from "./theme.js";

const visit = (path) => dispatchEvent(new CustomEvent("go", { detail: path }));
let closeMenu = () => {};

export function header(bar) {
  closeMenu();
  const { user } = state;
  const link = (href, label) => h("a", { class: "navlink", href, "aria-current": location.pathname === href && "page" }, label);
  bar.replaceChildren(
    h("div", { class: "wrap bar" },
      h("a", { class: "logo", href: "/", "aria-label": "Twiggy, home" }, sprig(), h("span", {}, "twiggy")),
      user && link("/", "Find food"),
      user && h("a", { class: "navlink always", href: "/genie", "aria-current": location.pathname === "/genie" && "page" }, "Genie"),
      user && link("/orders", "Orders"),
      themeToggle(),
      profileButton(user),
    ),
  );
}

function profileButton(user) {
  const initial = user?.email?.[0].toUpperCase();
  const button = h("button", {
    class: "avatar" + (user ? "" : " out"), type: "button", "aria-expanded": "false",
    "aria-label": user ? "Your profile" : "Sign in or start as a guest", onclick: () => (box.lastChild === button ? open() : closeMenu()),
  }, initial || icon("user"));
  const box = h("div", { class: "me" }, button);

  function open() {
    const menu = h("div", { class: "menu glass" }, user ? signedIn(user) : signedOut());
    const watch = new AbortController();
    closeMenu = (refocus) => {
      watch.abort();
      menu.remove();
      button.setAttribute("aria-expanded", "false");
      if (refocus === true) button.focus();
    };
    box.append(menu);
    button.setAttribute("aria-expanded", "true");
    const on = { signal: watch.signal };
    document.addEventListener("pointerdown", (e) => box.contains(e.target) || closeMenu(), on);
    document.addEventListener("keydown", (e) => e.key === "Escape" && closeMenu(true), on);
    box.addEventListener("focusout", (e) => e.relatedTarget && !box.contains(e.relatedTarget) && closeMenu(), on);
    menu.addEventListener("click", (e) => e.target.closest(".go") && closeMenu(), on);
  }
  return box;
}

const signedOut = () => [
  h("a", { class: "go", href: "/signin" }, "Sign in"),
  h("a", { class: "go", href: "/signin?new=1" }, "Create an account"),
  h("button", { class: "go", type: "button", onclick: () => startGuest() }, "Try as guest"),
];

function signedIn(user) {
  const facts = {
    Diet: DIETS[user.diet],
    "Can't eat": allergenNames(user.allergens) || "Nothing listed",
    City: user.city,
    Budget: user.budget ? rupees(user.budget) : "No limit",
  };
  return [
    h("strong", {}, user.email || "Guest"),
    h("dl", {}, Object.entries(facts).map(([name, value]) => [h("dt", {}, name), h("dd", {}, value)])),
    h("a", { class: "go", href: "/profile" }, "Edit profile"),
    h("a", { class: "go", href: "/orders" }, "Your orders"),
    h("button", { class: "go", type: "button", onclick: () => signOut(user) }, user.email ? "Log out" : "End guest session"),
  ];
}

async function signOut(user) {
  if (!user.email && !confirm("End this guest session? Its cart and orders cannot be opened again.")) return;
  try {
    await api("/logout", { method: "POST" });
  } catch (error) {
    if (error.status !== 401) return toast(error.message, true);
  }
  state.user = state.cart = null;
  dispatchEvent(new Event("cartchange"));
  visit("/");
}
