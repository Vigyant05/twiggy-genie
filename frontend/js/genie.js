// Genie: the chat, its tool steps, and the cart that changes beside it.
import { api, ApiError, chat, setCart, state } from "./api.js";
import { bowl, NAMES, pane, sprig } from "./art.js";
import { bill, cartLines, checkedFor, openCart, said, setQuantity } from "./cart.js";
import { h, icon, plural, rupees, toast } from "./dom.js";
import { dishRow } from "./find.js";
import { followOrder, STEPS } from "./orders.js";
import { allergenNames, DIETS } from "./profile.js";
import { canRecord, hush, record, sayReply, wake, writeDown } from "./voice.js";

const YES = "Yes, place this order";
const SURE = "Yes, I’m sure, place it";
const HELLO = {
  breakfast: "What’s for breakfast?", lunch: "What’s for lunch?", snack: "Time for a snack?",
  dinner: "What’s for dinner?", "late night": "Up late and hungry?",
};

const OUTSIDE = { raining: ["It’s raining", "hot and crisp"], hot: ["It’s hot", "light"], chilly: ["It’s chilly", "warm"] };

// ---- What each tool call says, before and after

const WORKING = {
  search_restaurants: "Looking for food", get_menu: "Reading a menu", add_to_cart: "Adding to your cart",
  update_cart_item: "Changing your cart", view_cart: "Checking your cart", preview_order: "Preparing your order",
  place_order: "Placing your order", track_order: "Checking your order", cancel_order: "Cancelling your order",
};

function looked(args) {
  const limits = [
    args.max_price && `under ${rupees(args.max_price)}`, args.max_delivery_minutes && `within ${args.max_delivery_minutes} min`,
    args.min_spice >= 4 && !/spicy/i.test(args.query) && "spicy", args.max_spice != null && args.max_spice <= 2 && "mild", args.diet && DIETS[args.diet]?.toLowerCase(),
    args.exclude_allergens?.length && `without ${allergenNames(args.exclude_allergens)}`,
  ].filter(Boolean);
  const what = args.query || args.cuisine;
  return `Looked for ${what ? `“${what}”` : "food"}${limits.length ? ", " + limits.join(", ") : ""}`;
}

function finished(name, args, data) {
  const dish = data.items?.find((i) => i.dish_id === args.dish_id);
  switch (name) {
    case "search_restaurants": return `${looked(args)}. ${data.restaurants.length ? `Found ${plural(data.restaurants.length, "place")}` : "Nothing fits"}`;
    case "get_menu": return `Read the menu at ${data.name}`;
    case "add_to_cart": return dish ? `Added ${args.quantity || 1} × ${dish.name}` : "Added to your cart";
    case "update_cart_item": return dish ? `Changed ${dish.name} to ${dish.quantity}` : "Took a dish out of your cart";
    case "view_cart": return "Checked your cart";
    case "preview_order": return "Prepared your order, nothing placed yet";
    case "place_order": return data.status === "placed" ? "Placed your order" : "Stopped to ask you once more";
    case "track_order": return "Checked your order";
    case "cancel_order": return "Cancelled your order";
    default: return name;
  }
}

function refused(name, error) {
  const [, code, reason] = error.match(/([A-Z]+(?:_[A-Z]+)*): (.*)/s) || [, "", error];
  if (code === "NOT_CONFIRMED") return "Order held back, it needs your clear yes first";
  if (code === "DIFFERENT_RESTAURANT") return "Your cart has food from another restaurant";
  if (code === "CART_CHANGED") return "Order held back, the cart changed since you checked it";
  return code ? `Refused: ${reason}` : `${WORKING[name] || name} did not work`;
}

const parse = (text) => {
  try { return JSON.parse(text) || {}; } catch { return {}; }
};
const code = (value) => h("pre", {}, typeof value === "string" ? value : JSON.stringify(value, null, 1));

/** One line per tool call. Opening it shows exactly what was sent and what came back. */
function toolStep({ name, arguments: raw }) {
  const args = parse(raw);
  const line = h("span", {}, WORKING[name] || name);
  const more = h("div", { class: "raw" });
  const el = h("details", { class: "tool", "aria-busy": "true" }, h("summary", {}, h("i", { class: "seed" }), line), more);
  el.finish = ({ data, error }) => {
    el.removeAttribute("aria-busy");
    el.classList.toggle("refused", Boolean(error));
    line.textContent = error ? refused(name, error) : finished(name, args, data);
    more.replaceChildren(h("p", {}, "Sent to ", h("code", {}, name)), code(args), h("p", {}, "Came back"), code(error || data));
  };
  return el;
}

// ---- Cards

function previewCard({ cart, address, warnings }, yes) {
  return h("section", { class: "slip card", "aria-label": "Your order, not placed yet" }, pane([],
    h("h3", {}, `From ${cart.restaurant}`),
    bill(cart.items),
    h("dl", { class: "terms" }, h("dt", {}, "To"), h("dd", {}, address), h("dt", {}, "Checked for"), h("dd", {}, checkedFor(cart)),
      h("dt", {}, "Arrives in"), h("dd", {}, `about ${cart.delivery_minutes} min`)),
    warnings.map((w) => h("p", { class: "warn" }, said(w))),
    h("div", { class: "sum" }, h("span", {}, "Total"), h("strong", {}, rupees(cart.total))),
    yes && h("div", { class: "row answer" }, h("button", { class: "btn", type: "button", onclick: () => yes(YES) }, YES))));
}

const againCard = (yes) => h("div", { class: "row answer" }, h("button", { class: "btn", type: "button", onclick: () => yes(SURE) }, SURE));

function orderCard(order, signal) {
  const now = h("b", { role: "status" });
  const dots = STEPS.map(() => h("i"));
  const draw = (status) => {
    const at = STEPS.findIndex(([key]) => key === status);
    now.textContent = status === "CANCELLED" ? "Order cancelled" : `${STEPS[at][1]}. ${STEPS[at][2]}`;
    dots.forEach((dot, i) => dot.classList.toggle("on", i <= at));
  };
  draw(order.status);
  followOrder(order, (latest) => draw(latest.status), signal);
  return h("section", { class: "card live-order", "aria-label": `Order from ${order.restaurant}` }, pane([],
    now, h("div", { class: "dots", "aria-hidden": "true" }, dots),
    h("a", { href: "/orders/" + order.order_id }, "See the whole order")));
}

const shelf = (places) => h("div", { class: "found" }, places.slice(0, 3).map((place) => h("section", {},
  h("header", {}, bowl(place.cuisine), h("div", {}, h("h3", {}, h("a", { href: "/restaurant/" + place.restaurant_id }, place.name)),
    h("p", { class: "facts" }, h("span", {}, place.cuisine), h("span", {}, `Rated ${place.rating.toFixed(1)}`), h("span", {}, `${place.distance_km.toFixed(1)} km`)))),
  h("ul", {}, place.dishes.slice(0, 2).map((d) => dishRow(d, place))))));

/** Text from the model, as text. Only paragraphs and **bold** are drawn. */
const prose = (text) => text.split(/\n+/).filter((p) => p.trim()).map((p) =>
  h("p", {}, p.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? h("b", {}, part) : part))));

// ---- The live cart

function cartPanel(signal) {
  const box = h("aside", { class: "basket", "aria-label": "Your cart" });
  const change = async (item, quantity, label) => {
    box.setAttribute("aria-busy", "true");
    try {
      await setQuantity(item, quantity);
      [...box.querySelectorAll("button")].find((b) => b.getAttribute("aria-label") === label)?.focus();
    } catch (error) {
      toast(error.message, true);
    }
    box.removeAttribute("aria-busy");
  };
  const draw = () => {
    const { cart } = state;
    const count = cart?.items.reduce((n, i) => n + i.quantity, 0) || 0;
    box.classList.toggle("empty", !count);
    box.replaceChildren(pane(NAMES.slice(0, 2),
      h("h2", {}, "Your cart"),
      !count && h("p", { class: "soft" }, "Empty for now. It fills up here as Genie adds dishes."),
      count > 0 && [h("p", { class: "soft" }, "From ", h("a", { href: "/restaurant/" + cart.restaurant_id }, cart.restaurant)),
        cart.group_id && h("a", { href: "/group/" + cart.group_id }, "See your group order"), cartLines(cart, change),
        h("div", { class: "sum" }, h("span", {}, "Total", h("small", {}, `About ${cart.delivery_minutes} min`)), h("strong", {}, rupees(cart.total)))]),
    ...(count ? [h("button", { class: "strip glass", type: "button", onclick: openCart }, icon("tiffin"), h("span", {}, plural(count, "item")), h("b", {}, rupees(cart.total)), h("span", { class: "look" }, "View cart"))] : []));
  };
  addEventListener("cartchange", draw, { signal });
  draw();
  return box;
}

// ---- The page

export async function geniePage({ signal }) {
  document.title = "Genie – Twiggy";
  const [past, ideas] = await Promise.all([api("/chat", { signal }), api("/chat/ideas", { signal })]);
  const log = h("div", { class: "log", role: "log", "aria-label": "Chat with Genie" });
  const box = h("textarea", { rows: 1, maxlength: 500, "aria-label": "Message to Genie", placeholder: canRecord() ? "Type or speak" : "What do you feel like?", enterkeyhint: "send" });
  const sendButton = h("button", { class: "btn", type: "submit" }, "Send");
  const fresh = h("button", { class: "text", type: "button", onclick: startOver }, "New chat");
  let hello = welcome(ideas);
  let busy = false;
  let steps, bubble, words, found; // of the reply being written
  let clip; // being recorded
  let byVoice = false; // the words in the box were spoken, so the reply is too
  let aloud = localStorage.getItem("aloud") !== "no";

  function welcome({ meal, ideas, city, weather }) {
    const [sky, food] = OUTSIDE[weather] || [];
    return h("div", { class: "hello" }, h("h1", {}, HELLO[meal]),
      h("p", { class: "soft" }, "Say it the way you would to a friend, in English, Hinglish or Hindi. I check your allergies and diet, and I never order without your yes."),
      h("div", { class: "chips" }, ideas.map((idea) => h("button", { class: "chip", type: "button", onclick: () => send(idea) }, idea))),
      sky && h("p", { class: "outside soft" }, `${sky} in ${city}, so there’s something ${food} up there. `, h("a", { href: "https://open-meteo.com/", target: "_blank", rel: "noopener" }, "Weather by Open-Meteo")));
  }

  // Keeps the newest line in view until the user scrolls up to read, and again once they come back down.
  let following = true;
  let last = 0;
  addEventListener("scroll", () => {
    if (scrollY < last - 2) following = false;
    if (document.documentElement.scrollHeight - scrollY - innerHeight < 60) following = true;
    last = scrollY;
  }, { passive: true, signal });
  const toEnd = () => following && scrollTo({ top: document.documentElement.scrollHeight, behavior: "instant" });
  const add = (el) => {
    log.append(el);
    if (busy) toEnd();
    return el;
  };
  // Only the newest question can be answered with a button.
  const settle = () => log.querySelectorAll(".answer").forEach((el) => el.remove());

  function open(text) {
    hello.remove();
    fresh.hidden = false;
    settle();
    add(h("p", { class: "mine" }, text));
    steps = new Map();
    bubble = found = null;
  }

  function close() {
    // Dishes are only worth showing when the user still has to choose one.
    if (found?.restaurants.length) add(shelf(found.restaurants));
    found = null;
    // The button for a second yes goes below the words that say why.
    const again = log.querySelector(":scope > .answer");
    if (again) log.append(again);
  }

  function draw(event, live) {
    if (event.type === "text") {
      if (!bubble) {
        words = "";
        bubble = add(h("div", { class: "genie" }));
      }
      words += event.text;
      bubble.replaceChildren(...prose(words));
      if (live) toEnd();
      return;
    }
    if (event.type === "retract") {
      bubble?.remove();
      bubble = null;
    } else if (event.type === "tool") {
      bubble = null;
      const el = toolStep(event);
      el.tool = event.name;
      steps.set(event.id, add(el));
    } else if (event.type === "result") {
      const step = steps.get(event.id);
      step.finish(event);
      if (event.data) use(step.tool, event.data, live);
    } else if (event.type === "error") {
      bubble = null;
      draw({ type: "text", text: event.message }, live);
    }
  }

  function use(tool, data, live) {
    if (tool === "search_restaurants") found = data;
    else if (!/^(get_menu|view_cart)$/.test(tool)) found = null;
    if (live && /cart/.test(tool)) setCart(data);
    if (tool === "preview_order") {
      if (live) setCart(data.cart);
      settle();
      add(previewCard(data, send));
    }
    if (tool === "place_order" && data.status === "needs_second_confirmation") {
      settle();
      add(againCard(send));
    }
    if (data.order || tool === "track_order" || tool === "cancel_order") {
      settle();
      if (live && data.status === "placed") setCart({ ...state.cart, items: [], total: 0, restaurant: null, restaurant_id: null, group_id: null });
      add(orderCard(data.order || data, signal));
    }
  }

  async function send(text) {
    text = text.trim();
    if (!text || busy) return;
    busy = true;
    const answerAloud = byVoice && aloud;
    byVoice = false;
    hint.textContent = "";
    hush();
    clip?.cancel();
    box.value = "";
    sendButton.disabled = true;
    log.setAttribute("aria-busy", "true");
    open(text);
    const thinking = h("p", { class: "thinking" }, h("i", { class: "pop" }), h("i", { class: "pop" }), h("i", { class: "pop" }), h("span", { class: "sr" }, "Genie is thinking"));
    following = true;
    add(thinking);
    let done = false;
    try {
      await chat(text, (event) => {
        done ||= event.type === "done";
        thinking.classList.toggle("wait", event.type === "waiting");
        draw(event, true);
        if (!done) log.append(thinking); // always last
      }, signal);
      if (!done) throw new ApiError(0, "CUT", "The connection was cut. Reload the page to see how far I got.");
    } catch (error) {
      if (signal.aborted) return;
      draw({ type: "error", message: error.message }, true);
    }
    thinking.remove();
    close();
    busy = sendButton.disabled = false;
    if (answerAloud && done && bubble) sayReply(words, () => aloud && !clip && !busy && !signal.aborted);
    log.removeAttribute("aria-busy");
    toEnd();
    if (matchMedia("(hover: hover)").matches) box.focus({ preventScroll: true });
  }

  async function startOver() {
    if (busy) return;
    try {
      await api("/chat", { method: "DELETE" });
      hello = welcome(await api("/chat/ideas", { signal }));
    } catch (error) {
      return toast(error.message, true);
    }
    log.replaceChildren(hello);
    fresh.hidden = true;
    box.focus();
  }

  // A change made by hand voids the preview, so the button must not promise otherwise.
  addEventListener("cartchange", () => {
    const button = log.querySelector(".answer");
    if (busy || !button) return;
    button.replaceChildren(h("p", { class: "soft" }, "You changed the cart, so check it once more."), h("button", { class: "btn quiet", type: "button", onclick: () => send("Preview my order again") }, "Check again"));
  }, { signal });

  // ---- Voice

  const hint = h("p", { class: "hint", role: "status" });
  const mic = h("button", { class: "round mic", type: "button", onclick: talk });
  const loud = h("button", { class: "round loud", type: "button", onclick: () => {
    aloud = !aloud;
    localStorage.setItem("aloud", aloud ? "yes" : "no");
    if (!aloud) hush();
    drawVoice();
  } });

  function drawVoice(writing = false) {
    mic.replaceChildren(icon(clip ? "stop" : "mic"));
    mic.setAttribute("aria-label", clip ? "Stop and write it down" : "Speak to Genie");
    mic.classList.toggle("on", Boolean(clip));
    mic.disabled = writing;
    loud.replaceChildren(icon(aloud ? "sound" : "muted"));
    loud.setAttribute("aria-label", "Read replies aloud when I speak");
    loud.setAttribute("aria-pressed", aloud);
  }

  async function talk() {
    if (busy) return;
    if (clip) return clip.stop();
    hush();
    wake();
    mic.disabled = true;
    try {
      const recording = await record(() => {
        clip = null;
        drawVoice(true);
        hint.textContent = "Writing it down…";
      });
      if (signal.aborted) return recording.cancel();
      clip = recording;
      drawVoice();
      hint.textContent = "Listening. Tap again when you are done. Your voice goes to Sarvam AI or Groq to be written down, and Twiggy does not keep it.";
      const sound = await recording.sound();
      const text = await writeDown(sound);
      if (signal.aborted || busy) return;
      // Read before it is sent, because one wrong word can change an allergy or a price.
      box.value = [box.value.trim(), text].filter(Boolean).join(" ").slice(0, 500);
      byVoice = true;
      hint.textContent = "Check what I heard, then press Send.";
      box.focus({ preventScroll: true });
    } catch (error) {
      if (!signal.aborted) hint.textContent = error instanceof DOMException ? "That could not be recorded. Try again, or type." : error.message;
    } finally {
      drawVoice();
    }
  }

  signal.addEventListener("abort", () => {
    clip?.cancel();
    hush();
  });
  drawVoice();
  const speaks = canRecord();

  const form = h("form", { class: "say glass", onsubmit: (e) => {
    e.preventDefault();
    send(box.value);
  } }, box, speaks && mic, sendButton);
  box.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send(box.value);
    }
  });

  log.append(hello);
  fresh.hidden = true;
  for (const event of past) {
    if (event.type === "user") {
      if (steps) close();
      open(event.text);
    } else draw(event, false);
  }
  if (steps) close();
  if (past.length) setTimeout(toEnd, 60);

  return h("div", { class: "wrap genie-page" },
    h("div", { class: "talk" }, h("div", { class: "name" }, sprig(), h("b", {}, "Genie"), h("span", { class: "right" }, fresh, speaks && loud)), log, h("div", { class: "dock" }, hint, form)),
    cartPanel(signal));
}
