import { api, loadUser, state } from "./api.js";
import { h, sheet, toast } from "./dom.js";

export const DIETS = { veg: "Vegetarian", jain: "Jain", eggetarian: "Eggetarian", nonveg: "Everything" };
export const ALLERGENS = { peanut: "Peanuts", tree_nut: "Tree nuts", dairy: "Dairy", gluten: "Gluten", soy: "Soy", egg: "Egg", shellfish: "Shellfish" };
/** "tree nuts, dairy", for use inside a sentence. */
export const allergenNames = (list) => list.map((a) => (ALLERGENS[a] || a.replaceAll("_", " ")).toLowerCase()).join(", ");
const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];

const visit = (path) => dispatchEvent(new CustomEvent("go", { detail: path }));

/** The diet and allergies from a form with profileFields. */
export function readFood(data) {
  const extra = data.get("others").split(",").map((a) => a.trim()).filter(Boolean);
  return { diet: data.get("diet"), allergens: [...data.getAll("allergen"), ...extra] };
}

/** The questions every account answers. Returns the fields, and a function that reads them. */
export function profileFields(values = {}) {
  const chosen = new Set(values.allergens || []);
  const others = [...chosen].filter((a) => !(a in ALLERGENS)).map((a) => a.replaceAll("_", " ")).join(", ");
  const fields = [
    h("fieldset", {}, h("legend", {}, "What do you eat?"),
      h("div", { class: "chips" }, Object.entries(DIETS).map(([value, label]) =>
        h("label", { class: "chip" }, h("input", { type: "radio", name: "diet", value, required: true, checked: values.diet === value }), label)))),
    h("fieldset", {}, h("legend", {}, "What can't you eat?"),
      h("div", { class: "chips" }, Object.entries(ALLERGENS).map(([value, label]) =>
        h("label", { class: "chip" }, h("input", { type: "checkbox", name: "allergen", value, checked: chosen.has(value) }), label)))),
    h("div", { class: "field" }, h("label", { for: "others" }, "Anything else"),
      h("input", { id: "others", name: "others", placeholder: "Mustard, sesame", value: others, maxlength: 200, "aria-describedby": "others-help" }),
      h("small", { id: "others-help" }, "Restaurants only label the seven above. For anything else, Twiggy warns you before you order.")),
    h("div", { class: "pair" },
      h("div", { class: "field" }, h("label", { for: "city" }, "City"),
        h("select", { id: "city", name: "city" }, CITIES.map((c) => h("option", { selected: c === values.city }, c)))),
      h("div", { class: "field" }, h("label", { for: "budget" }, "Budget for one order (optional)"),
        h("input", { id: "budget", name: "budget", type: "number", min: 1, max: 100000, inputmode: "numeric", placeholder: "₹500", value: values.budget }))),
    h("div", { class: "field" }, h("label", { for: "address" }, "Delivery address"),
      h("input", { id: "address", name: "address", maxlength: 200, autocomplete: "street-address", placeholder: "Flat, street and area", value: values.address })),
  ];
  const read = (form) => {
    const data = new FormData(form);
    const city = data.get("city");
    const address = data.get("address").trim();
    return {
      ...readFood(data),
      city,
      // Coordinates and "city centre" belong to the old city, so a move starts them afresh.
      address: city !== values.city && address === values.address ? null : address || null,
      budget: Number(data.get("budget")) || null,
      ...(city === values.city && { lat: values.lat, lng: values.lng }),
    };
  };
  return { fields, read };
}

/** A form that shows its own error and cannot be sent twice at once. */
export function form(children, label, submit) {
  const error = h("p", { class: "error", role: "alert" });
  const button = h("button", { class: "btn wide" }, label);
  const el = h("form", { class: "stack", onsubmit: async (e) => {
    e.preventDefault();
    if (button.getAttribute("aria-busy") === "true") return;
    error.textContent = "";
    button.setAttribute("aria-busy", "true");
    try {
      await submit(el);
    } catch (problem) {
      error.textContent = problem.message;
    } finally {
      button.removeAttribute("aria-busy");
    }
  } }, children, error, button);
  return el;
}

/** Asks a new visitor what they eat, then lets them in without an email. */
export function startGuest(values = {}, then = "/") {
  const { fields, read } = profileFields(values);
  const dialog = sheet("Try as guest", h("div", {},
    h("h2", {}, "What should Twiggy know?"),
    form(fields, "Start ordering", async (el) => {
      await api("/guest", { method: "POST", body: read(el) });
      await loadUser();
      dialog.close();
      visit(then);
    }),
  ));
}
