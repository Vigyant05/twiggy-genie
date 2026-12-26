import { api } from "./api.js";
import { falooda, pane } from "./art.js";
import { bill, learnNames } from "./cart.js";
import { h, plural, rupees, toast } from "./dom.js";

export const STEPS = [
  ["PLACED", "Order placed", "Waiting for the restaurant to accept."],
  ["ACCEPTED", "Accepted", "The restaurant has your order."],
  ["PREPARING", "Being made", "Your food is on the stove."],
  ["OUT_FOR_DELIVERY", "On the way", "Your rider has picked it up."],
  ["DELIVERED", "Delivered", "Enjoy your meal."],
];
const LABEL = { ...Object.fromEntries(STEPS.map(([key, label]) => [key, label])), CANCELLED: "Cancelled" };
const when = (iso) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

const over = (status) => /DELIVERED|CANCELLED/.test(status);

/** Calls onChange each time the server says the order moved on, until it is over or the page is left. */
export function followOrder(order, onChange, signal) {
  if (over(order.status) || signal.aborted) return;
  const source = new EventSource(`/api/orders/${encodeURIComponent(order.order_id)}/live`);
  source.onmessage = (e) => {
    const latest = JSON.parse(e.data);
    if (over(latest.status)) source.close();
    onChange(latest);
  };
  signal.addEventListener("abort", () => source.close());
}

export async function ordersPage({ signal }) {
  document.title = "Your orders – Twiggy";
  const orders = await api("/orders", { signal });
  return h("div", { class: "narrow page" }, h("h1", {}, "Your orders"),
    orders.length
      ? pane(orders.slice(0, 2).map((o) => o.cuisine), h("ul", { class: "past" }, orders.map((o) => h("li", {}, h("a", { href: "/orders/" + o.order_id },
          h("b", {}, o.restaurant), h("span", { class: "tag" + (over(o.status) ? "" : " live") }, LABEL[o.status]),
          h("small", {}, o.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")),
          h("small", {}, `${when(o.placed_at)}, ${rupees(o.total)}`))))))
      : [h("p", { class: "soft swap" }, "Nothing ordered yet. Your orders will be listed here."), h("a", { class: "btn", href: "/" }, "Find food")]);
}

export async function orderPage({ id, signal }) {
  let order = await api("/orders/" + encodeURIComponent(id), { signal });
  if (order.group_id) await learnNames(order.group_id).catch(() => {}); // without them, friends are numbered
  document.title = `Order from ${order.restaurant} – Twiggy`;
  const title = h("h1", { "aria-live": "polite" });
  const steps = STEPS.map(([, label, text]) => h("li", {}, h("b", {}, label), text));
  const list = h("ol", { class: "steps" }, steps);
  const glass = falooda();
  glass.classList.add("live");
  const cancel = h("button", { class: "btn quiet", type: "button", onclick: async () => {
    cancel.setAttribute("aria-busy", "true");
    try {
      order = await api(`/orders/${encodeURIComponent(id)}/cancel`, { method: "POST" });
      toast("Order cancelled");
    } catch (error) {
      toast(error.message, true);
    }
    cancel.removeAttribute("aria-busy");
    draw();
  } }, "Cancel order");
  const help = h("p", { class: "soft" });

  function draw() {
    const now = STEPS.findIndex(([key]) => key === order.status);
    const label = order.status === "CANCELLED" ? "Order cancelled" : STEPS[now][1];
    if (title.textContent !== label) title.textContent = label;
    list.hidden = order.status === "CANCELLED";
    steps.forEach((el, i) => {
      el.className = i < now ? "done" : i === now ? "now" : "";
      i === now ? el.setAttribute("aria-current", "step") : el.removeAttribute("aria-current");
    });
    glass.fill(now + 1);
    cancel.hidden = !order.can_cancel;
    help.textContent = order.status === "CANCELLED" ? "Nothing is on its way, and there is nothing to pay."
      : order.can_cancel ? "You can cancel until the restaurant starts cooking."
      : order.status === "DELIVERED" ? "" : "Cooking has started, so this order can no longer be cancelled.";
  }

  followOrder(order, (latest) => {
    order = latest;
    draw();
  }, signal);
  // Starts empty and fills to the current step, so the pour is visible.
  setTimeout(draw, 350);
  title.textContent = LABEL[order.status];

  return h("div", { class: "wrap page track" },
    h("div", {}, title, h("p", { class: "soft" }, `From ${order.restaurant}, ${when(order.placed_at)}`), list, h("div", { class: "row" }, cancel, help)),
    glass,
    h("section", { class: "slip", "aria-label": "Order details" }, pane([order.cuisine],
      h("h2", {}, plural(order.items.reduce((n, i) => n + i.quantity, 0), "item")),
      bill(order.items),
      h("div", { class: "sum" }, h("span", {}, "Total"), h("strong", {}, rupees(order.total))),
      h("p", { class: "soft" }, "To ", order.address),
      h("p", { class: "soft" }, `This is a demo, so it runs fast. A real order would take about ${order.delivery_minutes} min.`))));
}
