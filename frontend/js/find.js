// Search, filters and restaurant pages.
import { api, state } from "./api.js";
import { bowl, mark, NAMES, pane } from "./art.js";
import { addDish, why } from "./cart.js";
import { calm, clamp, h, icon, onScroll, plural, rupees } from "./dom.js";
import { friendsButton, withFriends } from "./group.js";
import { allergenNames, DIETS } from "./profile.js";

const FILTERS = [
  ["max_price", "Under ₹200", 200], ["max_price", "Under ₹400", 400],
  ["max_delivery_minutes", "Within 30 min", 30],
  ["min_rating", "Rated 4 and up", 4],
  ["max_spice", "Mild", 1], ["min_spice", "Spicy", 4],
];
const SPICE = ["Not spicy", "Mild", "Gently spiced", "Medium spicy", "Spicy", "Very spicy"];

const stars = (rating) => h("span", { class: "rating" }, icon("star"), h("span", { class: "sr" }, "Rated "), rating.toFixed(1));

export function dishRow(dish, restaurant, showReason = true, add = addDish) {
  const facts = SPICE[dish.spice_level] + (dish.orderable ? `, ${dish.delivery_minutes} min` : "");
  // Not for this user, but they may be ordering for someone else. In a group order each friend picks for themselves.
  const forOther = add === addDish && restaurant.is_open && restaurant.city === state.user?.city && ["ALLERGEN", "DIET"].includes(dish.blocked_by);
  return h("li", { class: "dish" + (dish.orderable || forOther ? "" : " no") },
    mark(dish.veg_type),
    h("div", {}, h("b", {}, dish.name),
      h("small", {}, facts),
      h("small", {}, dish.allergens.length ? "Contains " + allergenNames(dish.allergens) : "No listed allergens"),
      !dish.orderable && showReason && h("small", { class: "why" }, why(dish.blocked_reason))),
    h("span", { class: "price" }, rupees(dish.price)),
    dish.orderable
      ? h("button", { class: "add", type: "button", "aria-label": `Add ${dish.name}`, onclick: (e) => add(dish, restaurant, e.currentTarget) }, "Add")
      : forOther ? h("button", { class: "add other", type: "button", "aria-label": `Add ${dish.name} for someone else. ${why(dish.blocked_reason)}`, onclick: (e) => add(dish, restaurant, e.currentTarget) }, "For someone else")
      : h("span", { class: "cant" }, "Can’t add"));
}

export function findPage({ params, signal }) {
  document.title = "Find food – Twiggy";
  const { user } = state;
  const box = h("input", { type: "search", name: "query", "aria-label": "Search for food", maxlength: 200, value: params.get("query") || "",
    placeholder: "Something spicy under 300, in 30 minutes", enterkeyhint: "search", autocomplete: "off" });
  const results = h("div", { class: "results", "aria-live": "polite", "aria-busy": "true" });
  let request;

  const cuisines = NAMES.map((name) => h("button", { type: "button", "aria-pressed": "false", onclick: () => set("cuisine", name) }, bowl(name), name));
  const chips = FILTERS.map(([key, label, value]) => h("button", { class: "chip", type: "button", "aria-pressed": "false", onclick: () => set(key, String(value)) }, label));
  const sync = () => {
    cuisines.forEach((el, i) => el.setAttribute("aria-pressed", params.get("cuisine") === NAMES[i]));
    chips.forEach((el, i) => el.setAttribute("aria-pressed", params.get(FILTERS[i][0]) === String(FILTERS[i][2])));
  };

  function set(key, value) {
    // Choosing the same thing again takes it off.
    params.get(key) === value || !value ? params.delete(key) : params.set(key, value);
    if (key === "min_spice") params.delete("max_spice");
    if (key === "max_spice") params.delete("min_spice");
    load();
  }

  async function load(limit = 8) {
    sync();
    history.replaceState(null, "", params.size ? "/?" + params : "/");
    request?.abort();
    const mine = (request = new AbortController());
    signal.addEventListener("abort", () => mine.abort(), { once: true });
    results.setAttribute("aria-busy", "true");
    try {
      const found = await api(`/restaurants?${params}${params.size ? "&" : ""}limit=${limit}`, { signal: mine.signal });
      results.replaceChildren(...show(found, limit));
    } catch (error) {
      if (error.name === "AbortError") return;
      results.replaceChildren(h("p", { class: "note" }, error.message), h("button", { class: "btn", type: "button", onclick: () => load(limit) }, "Try again"));
    }
    if (request === mine) results.setAttribute("aria-busy", "false");
  }

  function show(found, limit) {
    const clear = params.size > 0 && h("button", { class: "text", type: "button", onclick: () => {
      [...params.keys()].forEach((key) => params.delete(key));
      box.value = "";
      load();
    } }, "Clear search and filters");
    const blocked = found.blocked.length > 0 && h("details", { class: "blocked" },
      h("summary", {}, `${plural(found.blocked.length, "match", "matches")} you can’t order`),
      h("ul", {}, found.blocked.map((b) => h("li", {}, h("b", {}, b.dish), ` from ${b.restaurant}. ${b.reason}`))));
    if (!found.restaurants.length) {
      return [h("h2", {}, "Nothing here fits"),
        h("p", { class: "note" }, found.note || "Try fewer filters, or a dish name on its own."),
        found.similar_names.length > 0 && h("p", { class: "note" }, "Did you mean ", found.similar_names.join(" or "), "?"),
        blocked, clear].filter(Boolean);
    }
    return [
      h("div", { class: "row spread" }, h("h2", {}, !params.size ? "Open near you" : found.exact_match ? "What you can order" : "Close to what you asked for"), clear),
      found.note && h("p", { class: "note" }, found.note),
      h("div", { class: "trays" }, found.restaurants.map(tray)),
      blocked,
      found.restaurants.length === limit && limit < 20 && h("button", { class: "btn quiet", type: "button", onclick: () => load(20) }, "Show more restaurants"),
    ].filter(Boolean);
  }

  // The bowls turn a little as the page moves, so they slide past behind the glass.
  if (!calm()) onScroll(() => results.style.setProperty("--roll", scrollY / 9 + "deg"), signal);
  load();
  return h("div", { class: "wrap page find" },
    h("h1", {}, "What are you hungry for?"),
    h("form", { class: "search glass", role: "search", onsubmit: (e) => {
      e.preventDefault();
      box.value.trim() ? params.set("query", box.value.trim()) : params.delete("query");
      load();
    } }, icon("search"), box, h("button", { class: "btn" }, "Search")),
    h("p", { class: "soft rules" }, `Showing food for ${user.diet === "nonveg" ? "someone who eats everything" : "a " + DIETS[user.diet].toLowerCase() + " diet"}`,
      user.allergens.length > 0 && `, without ${allergenNames(user.allergens)}`, `, in ${user.city}. `, h("a", { href: "/profile" }, "Change")),
    h("p", { class: "together" }, h("b", {}, "Eating together? "), state.cart?.group_id
      ? [`Your group order from ${state.cart.restaurant} is open. `, h("a", { href: "/group/" + state.cart.group_id }, "See your group order")]
      : "Tap “Order with friends” on a restaurant and share the link. Everyone adds their own dishes, and the bill is split by person."),
    h("div", { class: "rail", role: "group", "aria-label": "Cuisine" }, cuisines),
    h("div", { class: "chips", role: "group", "aria-label": "Filters" }, chips),
    results);
}

function tray(place) {
  const href = "/restaurant/" + place.restaurant_id;
  return h("article", {}, pane([place.cuisine],
    h("header", {},
      h("div", {}, h("h3", {}, h("a", { href }, place.name)),
        h("p", { class: "facts" }, stars(place.rating), h("span", {}, place.cuisine), h("span", {}, `${place.distance_km.toFixed(1)} km`), h("span", {}, "₹".repeat(place.price_band)))),
    ),
    h("ul", {}, place.dishes.slice(0, 3).map((d) => dishRow(d, place))),
    h("div", { class: "row spread" }, h("a", { class: "more", href }, "See the full menu"), !state.cart?.group_id && friendsButton(place, "text"))));
}

export async function restaurantPage({ id, signal }) {
  const place = await api(`/restaurants/${encodeURIComponent(id)}/menu`, { signal });
  document.title = `${place.name} – Twiggy`;
  const picture = bowl(place.cuisine);
  // A closed or far away restaurant blocks every dish for one reason, so say it once.
  const shut = place.dishes.find((d) => d.blocked_by && !["ALLERGEN", "DIET"].includes(d.blocked_by))?.blocked_reason;
  const list = h("ul", { class: "menu-list" });
  const count = h("p", { class: "soft", role: "status" });
  const box = h("input", { type: "search", "aria-label": "Search this menu", placeholder: "Search this menu", oninput: draw });
  const safe = h("input", { type: "checkbox", onchange: draw });

  function draw() {
    const text = box.value.trim().toLowerCase();
    const shown = place.dishes.filter((d) => (d.orderable || !safe.checked) && d.name.toLowerCase().includes(text));
    shown.sort((a, b) => b.orderable - a.orderable);
    list.replaceChildren(...shown.map((d) => dishRow(d, place, !shut)));
    count.textContent = shown.length ? `${shown.length} of ${plural(place.dishes.length, "dish", "dishes")}` : "No dish fits. Clear the search or show everything.";
  }
  draw();
  if (!calm()) onScroll(() => (picture.style.transform = `rotate(${clamp(scrollY / 5, 0, 180)}deg) scale(${1 - clamp(scrollY / 1400, 0, 0.35)})`), signal);

  return h("div", { class: "wrap page place" },
    h("div", { class: "top" }, h("div", {},
      h("a", { class: "back", href: "/" }, icon("back"), "All restaurants"),
      h("h1", {}, place.name),
      h("p", { class: "facts" }, stars(place.rating), h("span", {}, place.cuisine), h("span", {}, `${place.distance_km.toFixed(1)} km away`), h("span", {}, "₹".repeat(place.price_band)), h("span", {}, `Open ${place.open_hours}`)),
      shut ? h("p", { class: "shut" }, `${shut}. You can look, but not order.`) : withFriends(place)), picture),
    h("div", { class: "tools glass" }, box, !shut && h("label", { class: "chip" }, safe, "Only what I can eat")),
    pane([], count, list));
}
