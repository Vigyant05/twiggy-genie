import { api, loadUser, state } from "./api.js";
import { pane } from "./art.js";
import { h, toast } from "./dom.js";
import { form, profileFields, startGuest } from "./profile.js";

const visit = (path) => dispatchEvent(new CustomEvent("go", { detail: path }));

function login(isNew) {
  return [
    h("div", { class: "field" }, h("label", { for: "email" }, "Email"),
      h("input", { id: "email", name: "email", type: "email", required: true, maxlength: 254, autocomplete: "email" })),
    h("div", { class: "field" }, h("label", { for: "password" }, "Password"),
      h("input", { id: "password", name: "password", type: "password", required: true, minlength: 8, maxlength: 128,
        autocomplete: isNew ? "new-password" : "current-password", "aria-describedby": isNew && "password-help" }),
      isNew && h("small", { id: "password-help" }, "At least 8 characters.")),
  ];
}

export function signInPage({ params }) {
  if (state.user) {
    queueMicrotask(() => visit("/"));
    return h("div");
  }
  const isNew = params.has("new");
  document.title = isNew ? "Create an account – Twiggy" : "Sign in – Twiggy";
  const profile = isNew && profileFields();
  const enter = async (path, body) => {
    await api(path, { method: "POST", body });
    await loadUser();
    const then = params.get("then") || "";
    visit(/^\/group\/[\w-]+$/.test(then) ? then : "/"); // back to a friend's link, and nowhere else
  };
  const email = (el) => ({ email: el.elements.email.value, password: el.elements.password.value });
  return h("div", { class: "narrow page" },
    h("h1", {}, isNew ? "Create an account" : "Sign in"),
    h("p", { class: "soft swap" }, isNew ? "Already have one? " : "New here? ",
      h("a", { href: isNew ? "/signin" : "/signin?new=1" }, isNew ? "Sign in" : "Create an account"), ", or ",
      h("button", { class: "text", type: "button", onclick: () => startGuest() }, "try as guest"), "."),
    pane(["Desserts", "Healthy"], isNew
      ? form([login(true), profile.fields], "Create account", (el) => enter("/signup", { ...email(el), ...profile.read(el) }))
      : form(login(false), "Sign in", (el) => enter("/login", email(el)))));
}

export function profilePage() {
  document.title = "Your profile – Twiggy";
  const { fields, read } = profileFields(state.user);
  return h("div", { class: "narrow page" },
    h("h1", {}, "Your profile"),
    h("p", { class: "soft swap" }, "Every search and every order follows this, on this site and through AI assistants."),
    pane(["Street Food", "North Indian"], form(fields, "Save changes", async (el) => {
      await api("/profile", { method: "PUT", body: read(el) });
      await loadUser();
      toast("Changes saved");
      visit("/");
    })));
}
