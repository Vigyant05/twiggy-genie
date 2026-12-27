// Group orders. One link: the host manages it, a friend picks dishes, and a new visitor is asked to join.
import { api, loadUser, setCart, state } from "./api.js";
import { pane } from "./art.js";
import { bill, cartLines, meet, openCart, said, setQuantity } from "./cart.js";
import { h, icon, plural, rupees, sheet, toast } from "./dom.js";
import { dishRow } from "./find.js";
import { STEPS } from "./orders.js";
import { ALLERGENS, allergenNames, DIETS, form, profileFields, readFood } from "./profile.js";

const visit = (path) => dispatchEvent(new CustomEvent("go", { detail: path }));
const LOOK_EVERY = 5000;

const nameField = () => h("div", { class: "field" }, h("label", { for: "name" }, "Your first name"),
  h("input", { id: "name", name: "name", required: true, maxlength: 20, autocomplete: "given-name" }));

/** Starts a group order at this restaurant. */
export const friendsButton = (place, look) => h("button", { class: look, type: "button", "aria-label": `Order with friends from ${place.name}`, onclick: () => {
  const dialog = sheet("Order with friends", h("div", {},
    h("h2", {}, "Order with friends"),
    h("p", { class: "soft swap" }, `You get a link to share. Friends add their own dishes from ${place.name}, checked against their own diet and allergies. Only you can place the order.`),
    form([nameField()], "Get the link", async (el) => {
      const group = await api("/groups", { method: "POST", body: { restaurant_id: place.restaurant_id, name: el.elements.name.value } });
      setCart(await api("/cart"));
      dialog.close();
      visit("/group/" + group.id);
    })));
} }, "Order with friends");

/** For a restaurant's page: start a group order there, or go to the one that is running. */
export function withFriends(place) {
  const { cart } = state;
  if (cart?.group_id) {
    return h("p", { class: "friends" }, h("a", { class: "btn quiet", href: "/group/" + cart.group_id },
      cart.restaurant_id === place.restaurant_id ? "See your group order" : `See your group order from ${cart.restaurant}`));
  }
  return h("p", { class: "friends" }, friendsButton(place, "btn quiet"));
}

const ended = () => h("div", { class: "narrow page" }, h("h1", {}, "This group order has ended"),
  h("p", { class: "soft swap" }, "The person who started it closed it, or the link is not complete."), h("a", { class: "btn", href: "/" }, "Go to Twiggy"));

export async function groupPage({ id, signal }) {
  const path = "/groups/" + encodeURIComponent(id);
  let group;
  try {
    group = await api(path, { signal });
  } catch (error) {
    if (error.status === 404) return ended();
    throw error;
  }
  document.title = `${group.host}’s group order – Twiggy`;
  if (group.me === null) return invite(group, path);
  const menu = group.me && group.open ? await api(path + "/menu", { signal }) : null;
  return room(group, path, menu, signal);
}

function invite(group, path) {
  const page = (title, ...content) => h("div", { class: "narrow page" }, h("h1", {}, title), content);
  if (group.removed) return page("You are not in this group order", h("p", { class: "soft swap" }, `${group.host} took you out of it.`), h("a", { class: "btn", href: "/" }, "Order for yourself"));
  if (!group.open) return page("This group order is closed", h("p", { class: "soft swap" }, `${group.host} is no longer taking dishes for ${group.restaurant}.`), h("a", { class: "btn", href: "/" }, "Order for yourself"));
  const { user } = state;
  const food = user
    ? h("p", { class: "soft" }, `Dishes are checked for your profile: ${eats(user)}. `, h("a", { href: "/profile" }, "Change"))
    : profileFields().fields.slice(0, 3);
  return page(`${group.host} is ordering from ${group.restaurant}`,
    h("p", { class: "soft swap" }, `Add what you want to eat. ${group.host} sees your name and your dishes, not your diet or allergies, and places the order for everyone.`,
      !user && [" ", h("a", { href: "/signin?then=" + location.pathname }, "Sign in"), " if you have an account."]),
    pane([group.cuisine], form([nameField(), food], "Join and pick dishes", async (el) => {
      if (!state.user) {
        await api("/guest", { method: "POST", body: { city: group.city, ...readFood(new FormData(el)) } });
        await loadUser();
      }
      await api(path + "/join", { method: "POST", body: { name: el.elements.name.value } });
      visit(location.pathname);
    })));
}

const eats = (user) => [DIETS[user.diet], user.allergens.length && "no " + allergenNames(user.allergens)].filter(Boolean).join(", ");

function room(group, path, menu, signal) {
  const isHost = group.me === 0;
  const left = h("div", { class: "lead" });
  const right = h("section", { class: "slip", "aria-label": "Everyone’s dishes" });
  let shown, changes = 0;

  function update(next) {
    group = next;
    meet(group);
    // The left side is drawn again only when something there changes, so the menu does not jump while a friend reads it.
    const kind = [group.open, group.status, isHost && group.total > 0].join();
    if (kind !== shown) left.replaceChildren(...[group.status ? placed() : isHost ? hosting() : picking()].flat().filter(Boolean));
    shown = kind;
    const focus = document.activeElement?.getAttribute("aria-label");
    const inside = right.contains(document.activeElement);
    right.replaceChildren(pane([group.cuisine], ...everyone()));
    if (inside) [...right.querySelectorAll("button")].find((b) => b.getAttribute("aria-label") === focus)?.focus();
  }

  /** Runs a change from a button and draws the answer. */
  async function act(call, button) {
    changes += 1;
    button?.setAttribute("aria-busy", "true");
    try {
      update(await call());
      return true;
    } catch (error) {
      if (!signal.aborted) toast(said(error.message), true);
      if (error.code?.startsWith("GROUP_")) look();
    } finally {
      button?.removeAttribute("aria-busy");
    }
  }
  const put = (dish_id, quantity) => api(`${path}/items/${encodeURIComponent(dish_id)}`, { method: "PUT", body: { quantity } });
  const mine = () => group.people.find((p) => p.number === group.me).items;

  function everyone() {
    const friends = group.people.length - 1;
    return [
      h("h2", {}, "Everyone’s dishes"),
      h("p", { class: "soft", role: "status" }, friends ? `${plural(friends, "friend")} joined` : "No friends have joined yet"),
      group.people.map((person) => {
        const me = person.number === group.me;
        const change = (item, quantity) => act(() => (isHost ? setQuantity(item, quantity).then(() => api(path)) : put(item.dish_id, quantity)));
        return h("section", { class: "person" },
          h("header", {}, h("h3", {}, person.name + (me ? " (you)" : "")), h("b", {}, rupees(person.total)),
            isHost && !me && !group.status && h("button", { class: "round", type: "button", "aria-label": `Remove ${person.name}`, onclick: (e) => {
              if (confirm(`Remove ${person.name} and their dishes? They cannot join again.`)) act(() => api(`${path}/people/${person.number}`, { method: "DELETE" }), e.currentTarget);
            } }, icon("close"))),
          !person.items.length ? h("p", { class: "soft" }, "Nothing yet")
            : me && !group.status && (isHost || group.open) ? cartLines(person, change, group.me)
            : bill(person.items, true));
      }),
      h("div", { class: "sum" }, h("span", {}, "Total"), h("strong", {}, rupees(group.total))),
    ];
  }

  const close = (closed) => api(path + "/closed", { method: "PUT", body: { closed } });
  const checkOut = async () => {
    setCart(await api("/cart"));
    openCart();
  };

  function hosting() {
    const link = location.origin + "/group/" + group.id;
    const until = new Date(group.expires_at).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
    const end = h("button", { class: "text", type: "button", onclick: async () => {
      if (!confirm("End this group order? Your friends’ dishes are dropped. Yours stay in your cart.")) return;
      try {
        await api(path, { method: "DELETE" });
        setCart(await api("/cart"));
        visit("/restaurant/" + group.restaurant_id);
      } catch (error) {
        toast(error.message, true);
      }
    } }, "End group order");
    const from = h("p", { class: "soft swap" }, "From ", h("a", { href: "/restaurant/" + group.restaurant_id }, group.restaurant), ". Each dish is checked for the person who added it. Only you can place the order.");
    const add = h("a", { class: "btn quiet", href: "/restaurant/" + group.restaurant_id }, "Add your own dishes");
    if (!group.open) {
      return [h("h1", {}, "The list is closed"), from,
        h("div", { class: "row" }, group.total > 0 && h("button", { class: "btn", type: "button", onclick: checkOut }, "Check out"),
          new Date(group.expires_at) > new Date() && h("button", { class: "btn quiet", type: "button", onclick: (e) => act(() => close(false), e.currentTarget) }, "Let friends add more"), add), end];
    }
    return [h("h1", {}, "Your group order"), from,
      h("p", {}, h("label", { for: "link" }, h("b", {}, "Send this link to your friends"))),
      h("div", { class: "link glass" }, h("input", { id: "link", readonly: true, value: link, onfocus: (e) => e.target.select() }),
        h("button", { class: "btn", type: "button", onclick: async () => {
          try {
            await navigator.clipboard.writeText(link);
            toast("Link copied");
          } catch {
            document.getElementById("link").focus();
            toast("Copy the selected link");
          }
        } }, "Copy"),
        navigator.share && h("button", { class: "btn quiet", type: "button", onclick: () => navigator.share({ title: "Twiggy group order", text: `Add your dishes from ${group.restaurant}`, url: link }).catch(() => {}) }, "Share")),
      h("p", { class: "soft swap" }, `Up to 10 friends can add dishes until ${until}.`),
      h("div", { class: "row" },
        group.total > 0 && h("button", { class: "btn", type: "button", onclick: async (e) => (await act(() => close(true), e.currentTarget)) && checkOut() }, "Close the list and check out"), add),
      end];
  }

  function picking() {
    if (!group.open) return [h("h1", {}, `${group.host} is checking out`), h("p", { class: "soft" }, "The list is closed. This page shows the order as soon as it is placed.")];
    const unlisted = state.user.allergens.filter((a) => !(a in ALLERGENS) && a !== "fish"); // fish dishes are known by name
    const add = async (dish, _, button) => {
      const quantity = (mine().find((i) => i.dish_id === dish.dish_id)?.quantity || 0) + 1;
      if (await act(() => put(dish.dish_id, quantity), button)) {
        button.textContent = quantity > 1 ? `Added ${quantity}` : "Added";
        button.classList.add("in");
        setTimeout(() => {
          button.textContent = "Add";
          button.classList.remove("in");
        }, 1600);
      }
    };
    const dishes = menu && [...menu.dishes].sort((a, b) => b.orderable - a.orderable);
    return [h("h1", {}, "Pick your dishes"),
      h("p", { class: "soft" }, `From ${group.restaurant}. ${group.host} places the order for everyone.`),
      h("p", { class: "soft" }, `Checked for you: ${eats(state.user)}. `, h("a", { href: "/profile" }, "Change")),
      h("button", { class: "text jump", type: "button", onclick: () => right.scrollIntoView() }, "See everyone’s dishes"),
      unlisted.length > 0 && h("p", { class: "warn" }, `The menu does not record ${allergenNames(unlisted)}, so a dish here may contain it.`),
      dishes ? h("ul", { class: "picks" }, dishes.map((d) => dishRow(d, menu, true, add)))
        : h("button", { class: "btn", type: "button", onclick: () => visit(location.pathname) }, "See the menu")];
  }

  function placed() {
    const [, label, text] = STEPS.find(([key]) => key === group.status) || [0, "Order cancelled", "Nothing is on its way."];
    return [h("h1", {}, label), h("p", { class: "soft swap" }, text, isHost ? "" : ` ${group.host} placed the order.`),
      isHost && h("a", { class: "btn", href: "/orders/" + group.order_id }, "See the order")];
  }

  async function look() {
    const before = changes;
    try {
      const next = await api(path, { signal });
      if (before !== changes || signal.aborted) return; // older than what is on the page
      if (next.me === null) return visit(location.pathname);
      if (JSON.stringify(next) !== JSON.stringify(group)) update(next);
    } catch (error) {
      if (error.status === 404) visit(location.pathname);
    }
  }
  const timer = setInterval(() => document.hidden || /DELIVERED|CANCELLED/.test(group.status) || look(), LOOK_EVERY);
  signal.addEventListener("abort", () => clearInterval(timer));
  addEventListener("cartchange", () => isHost && !group.status && look(), { signal }); // changed in the cart panel

  update(group);
  return h("div", { class: "wrap page group" }, left, right);
}
