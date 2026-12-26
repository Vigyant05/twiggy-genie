// The cart button, the glass cart panel, and the confirm steps before an order.
import { api, setCart, state } from "./api.js";
import { mark } from "./art.js";
import { calm, h, icon, plural, rupees, sheet, toast } from "./dom.js";
import { allergenNames, DIETS } from "./profile.js";

const pill = document.getElementById("pill");
const visit = (path) => dispatchEvent(new CustomEvent("go", { detail: path }));
let panel;

export function drawPill() {
  const { cart } = state;
  const count = cart?.items.reduce((sum, i) => sum + i.quantity, 0) || 0;
  pill.replaceChildren();
  if (!count) return;
  pill.append(h("button", { class: "glass", type: "button", onclick: openCart, "aria-label": `Open your cart, ${plural(count, "item")}, ${rupees(cart.total)}` },
    icon("tiffin"), h("span", {}, plural(count, "item")), h("b", {}, rupees(cart.total)), h("span", { class: "look" }, "View cart")));
}
addEventListener("cartchange", drawPill);
addEventListener("userchange", drawPill);

// ---- Friends in a group order. The cart and orders only number them, so their names are looked up here.

let crew = { id: null, names: {} };
export const meet = (group) => (crew = { id: group.id, names: Object.fromEntries(group.people.map((p) => [p.number, p.name])) });
export const learnNames = async (id) => meet(await api("/groups/" + encodeURIComponent(id)));
const who = (number) => (number ? crew.names[number] || `Friend ${number}` : "You");
/** Text from the API, which is worded for assistants, as said to this person. */
export const said = (text) => text.replace(/Friend (\d+)/g, (_, number) => who(Number(number))).replace("this user is", "you are");
/** The same for a line that already names the dish. */
export const why = (text) => said(text).replace(/^.+ contains (.+), which you are allergic to$/, (_, what) => `You’re allergic to ${what.replaceAll("_", " ")}`)
  .replace(/^.+ does not fit an? (.+) diet$/, (_, diet) => `Not for your ${DIETS[diet]?.toLowerCase() || diet} diet`);

addEventListener("cartchange", async () => {
  const { cart } = state;
  const strangers = () => cart.items.filter((i) => i.friend && !crew.names[i.friend]);
  if (!cart?.group_id || (crew.id === cart.group_id && !strangers().length)) return;
  await learnNames(cart.group_id).catch(() => (crew = { id: cart.group_id, names: {} }));
  strangers().forEach((i) => (crew.names[i.friend] = `Friend ${i.friend}`)); // so this never asks twice
  if (state.cart === cart) dispatchEvent(new Event("cartchange"));
});

/** The rules a cart was checked against. Friends' own are not named, because they are private. */
export const checkedFor = (cart) => [cart.diets.map((d) => DIETS[d]).join(" and "), cart.allergens.length && "no " + allergenNames(cart.allergens)].filter(Boolean).join(", ")
  + (cart.items.some((i) => i.friend) ? ". Each friend’s dishes for their own diet and allergies" : "")
  + (cart.items.some((i) => i.warning) ? ". Not what you added for someone else" : "");

/** What was ordered. In a group order it is split by person, unless `whole` is set. */
export function bill(items, whole) {
  const rows = (list) => h("ul", { class: "receipt" }, list.map((i) => h("li", {}, h("span", {}, `${i.quantity} × ${i.name}`), h("span", {}, rupees(i.quantity * i.price)))));
  const people = [...new Set(items.map((i) => i.friend || 0))];
  if (whole || people.every((n) => !n)) return rows(items);
  return h("div", { class: "split" }, people.map((n) => {
    const theirs = items.filter((i) => (i.friend || 0) === n);
    return h("section", { class: "person" }, h("header", {}, h("h3", {}, who(n)), h("b", {}, rupees(theirs.reduce((sum, i) => sum + i.quantity * i.price, 0)))), rows(theirs));
  }));
}

export async function addDish(dish, restaurant, button, replace = false) {
  const label = dish.orderable ? "Add" : "For someone else";
  button.setAttribute("aria-busy", "true");
  try {
    setCart(await api("/cart/items", { method: "POST", body: { dish_id: dish.dish_id, quantity: 1, replace_cart: replace, for_other: !dish.orderable } }));
    const count = state.cart.items.find((i) => i.dish_id === dish.dish_id && !i.friend).quantity;
    button.textContent = count > 1 ? `Added ${count}` : "Added";
    button.classList.add("in");
    setTimeout(() => {
      button.textContent = label;
      button.classList.remove("in");
    }, 1600);
    if (!calm()) pill.firstChild.animate([{ transform: "scale(1)" }, { transform: "scale(1.07)" }, { transform: "scale(1)" }], 280);
    toast(`${dish.name} is in your cart${dish.orderable ? "" : ", for someone else"}`);
  } catch (error) {
    if (error.code === "DIFFERENT_RESTAURANT") askReplace(dish, restaurant, button);
    else toast(said(error.message), true);
  } finally {
    button.removeAttribute("aria-busy");
  }
}

function askReplace(dish, restaurant, button) {
  const dialog = sheet("Start a new cart?", h("div", { class: "stack" },
    h("h2", {}, "Start a new cart?"),
    h("p", {}, `Your cart has food from ${state.cart.restaurant}. One order can only come from one restaurant, so adding ${dish.name} from ${restaurant.name} empties it first.`),
    h("div", { class: "row" },
      h("button", { class: "btn", type: "button", onclick: () => { dialog.close(); addDish(dish, restaurant, button, true); } }, "Start a new cart"),
      h("button", { class: "btn quiet", type: "button", onclick: () => dialog.close() }, "Keep my cart"))));
}

export async function openCart() {
  const body = h("div", { class: "cart" });
  panel = sheet("Your cart", body, "side");
  showItems(body);
  try {
    setCart(await api("/cart")); // It may have changed through an assistant or another tab.
    if (body.dataset.step === "items") showItems(body);
  } catch (error) {
    toast(error.message, true);
  }
}

function step(body, name, ...content) {
  body.dataset.step = name;
  body.replaceChildren(...content.flat().filter(Boolean));
  const title = body.querySelector("h2");
  title.tabIndex = -1;
  title.focus({ preventScroll: true });
  panel.scrollTop = 0;
}

export async function setQuantity(item, quantity) {
  setCart(await api(`/cart/items/${encodeURIComponent(item.dish_id)}`, { method: "PUT", body: { quantity } }));
}

/** The dishes in a cart. change(item, quantity, label) runs when a button is pressed. Only `mine` can be changed: 0 is the host. */
export function cartLines(cart, change, mine = 0) {
  const act = (item, quantity, label, name) => h("button", { class: "round", type: "button", "aria-label": label, onclick: () => change(item, quantity, label) }, icon(name));
  return h("ul", { class: "lines" }, cart.items.map((item) => h("li", {}, mark(item.veg_type),
    h("div", {}, h("b", {}, item.name), item.blocked_reason ? h("small", { class: "why" }, why(item.blocked_reason)) : h("small", {}, `${rupees(item.price)} each`),
      item.warning && h("small", { class: "why" }, `${why(item.warning)}. For someone else`)),
    (item.friend || 0) !== mine ? h("small", { class: "count for" }, `${item.quantity} for ${who(item.friend)}`) : h("div", { class: "count" }, act(item, item.quantity - 1, item.quantity > 1 ? `One less ${item.name}` : `Remove ${item.name}`, item.quantity > 1 ? "minus" : "close"),
      h("span", { "aria-label": `Quantity ${item.quantity}` }, item.quantity), act(item, item.quantity + 1, `One more ${item.name}`, "plus")),
    h("span", { class: "price" }, rupees(item.line_total)))));
}

function showItems(body, keepFocus) {
  const { cart } = state;
  const group = cart?.group_id && h("p", { class: "note" }, "This is a group order. ", h("a", { href: "/group/" + cart.group_id, onclick: () => panel.close() }, "See who added what"));
  if (!cart?.items.length) {
    return step(body, "items", h("h2", {}, "Your cart is empty"), h("p", { class: "soft" }, "Add a dish and it shows up here."), group,
      h("button", { class: "btn", type: "button", onclick: () => panel.close() }, "Find food"));
  }
  const change = async (item, quantity, label) => {
    body.setAttribute("aria-busy", "true");
    try {
      await setQuantity(item, quantity);
      showItems(body, label);
    } catch (error) {
      toast(error.message, true);
    } finally {
      body.removeAttribute("aria-busy");
    }
  };
  const stricter = cart.allergens.filter((a) => !state.user.allergens.includes(a));
  const blocked = cart.items.some((i) => i.blocked_reason);
  step(body, "items",
    h("h2", {}, "Your cart"),
    h("p", { class: "soft from" }, "From ", h("a", { href: "/restaurant/" + cart.restaurant_id, onclick: () => panel.close() }, cart.restaurant)),
    group, cartLines(cart, change),
    stricter.length > 0 && h("p", { class: "note" }, `This cart also avoids ${allergenNames(stricter)}, as asked for while ordering.`),
    h("div", { class: "sum" }, h("span", {}, "Total", h("small", {}, `No extra fees. About ${cart.delivery_minutes} min.`)), h("strong", {}, rupees(cart.total))),
    blocked && h("p", { class: "error" }, cart.items.some((i) => i.blocked_reason && i.friend) ? "Someone’s dish can’t be ordered any more. Ask them to change it, or remove them from the group order." : "Remove the dishes you can’t have to carry on."),
    !blocked && h("button", { class: "btn wide", type: "button", onclick: (e) => review(body, e.currentTarget) }, "Review order"));
  if (keepFocus) [...body.querySelectorAll("button")].find((b) => b.getAttribute("aria-label") === keepFocus)?.focus();
}

async function review(body, button) {
  button.setAttribute("aria-busy", "true");
  let preview;
  try {
    preview = await api("/orders/preview", { method: "POST", body: {} });
  } catch (error) {
    button.removeAttribute("aria-busy");
    return toast(said(error.message), true);
  }
  setCart(preview.cart);
  const { cart } = preview;
  step(body, "review",
    h("h2", {}, "Check your order"),
    bill(cart.items),
    h("dl", { class: "terms" },
      h("dt", {}, "From"), h("dd", {}, cart.restaurant),
      h("dt", {}, "To"), h("dd", {}, preview.address, " ", h("a", { href: "/profile", onclick: () => panel.close() }, "Change")),
      h("dt", {}, "Checked for"), h("dd", {}, checkedFor(cart)),
      h("dt", {}, "Arrives in"), h("dd", {}, `about ${cart.delivery_minutes} min`)),
    preview.warnings.map((w) => h("p", { class: "warn" }, said(w))),
    h("div", { class: "sum" }, h("span", {}, "Total"), h("strong", {}, rupees(cart.total))),
    h("button", { class: "btn wide", type: "button", onclick: (e) => place(body, preview.confirmation_id, preview.warnings, e.currentTarget) }, "Yes, place this order"),
    h("button", { class: "btn quiet wide", type: "button", onclick: () => showItems(body) }, "Back to cart"));
}

// Refusals from the API that are worded for assistants, said for people.
const PLAIN = {
  CART_CHANGED: "Your cart changed since you checked it. Look it over once more.",
  CONFIRMATION_EXPIRED: "That took longer than 10 minutes, so check your order once more.",
  CONFIRMATION_USED: "This order was already placed. You can find it under Orders.",
};

async function place(body, confirmation_id, warnings, button) {
  if (button.getAttribute("aria-busy") === "true") return;
  button.setAttribute("aria-busy", "true");
  try {
    const result = await api("/orders", { method: "POST", body: { confirmation_id } });
    if (result.status === "needs_second_confirmation") {
      return step(body, "second",
        h("h2", {}, "Are you sure?"),
        warnings.map((w) => h("p", { class: "warn" }, said(w))),
        h("div", { class: "sum" }, h("span", {}, "Total"), h("strong", {}, rupees(state.cart.total))),
        h("button", { class: "btn wide", type: "button", onclick: (e) => place(body, result.confirmation_id, warnings, e.currentTarget) }, "Yes, I’m sure"),
        h("button", { class: "btn quiet wide", type: "button", onclick: () => showItems(body) }, "Back to cart"));
    }
    setCart({ ...state.cart, items: [], total: 0, restaurant: null, restaurant_id: null, group_id: null });
    panel.close();
    toast("Order placed");
    visit("/orders/" + result.order.order_id);
  } catch (error) {
    toast(PLAIN[error.code] || error.message, true);
    button.removeAttribute("aria-busy");
    // The confirmation can run out or the cart can change, so start again from the cart.
    if (error.status && error.status !== 429) {
      setCart(await api("/cart").catch(() => state.cart));
      showItems(body);
    }
  }
}
