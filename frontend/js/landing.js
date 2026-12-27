// The front page for new visitors. Three parts follow the scroll: the glass lid, the spice tin and the falooda.
import { state } from "./api.js";
import { bowl, CUISINES, falooda, mark, NAMES, tin } from "./art.js";
import { calm, clamp, h, onScroll, rupees, toast } from "./dom.js";
import { ALLERGENS, startGuest } from "./profile.js";

// Real dishes from the menu.
const TASTERS = [
  ["Idli Sambar", 286, "veg", []],
  ["Paneer Butter Masala", 272, "veg", ["dairy"]],
  ["Quinoa Salad", 270, "veg", ["tree_nut"]],
  ["Kung Pao Chicken", 343, "nonveg", ["peanut", "soy"]],
  ["Chocolate Brownie", 156, "egg", ["egg", "gluten", "dairy"]],
  ["Crab Masala", 494, "nonveg", ["shellfish"]],
];

const STEPS = [
  ["You say yes", "You see every dish, the address and the total first. Nothing is ordered until you confirm."],
  ["The restaurant accepts", "Changed your mind? You can still cancel, right up until they start cooking."],
  ["Your food is being made", "The kitchen has your order. The page updates by itself."],
  ["It is on the way", "Your rider has picked it up."],
  ["Dinner is here", "Brought to the address in your profile."],
];

export function landing({ signal }) {
  const avoid = new Set();
  const start = (path = "/") => (state.user ? dispatchEvent(new CustomEvent("go", { detail: path })) : startGuest({ allergens: [...avoid] }, path));
  return h("div", {}, hero(avoid, start, signal), around(start, signal), promise(), pour(signal), together(start), connect(), foot());
}

function hero(avoid, start, signal) {
  const say = h("p", { class: "say soft", role: "status" });
  const dishes = TASTERS.map(([name, price, type]) => h("li", {}, mark(type), h("b", {}, name), h("span", {}, rupees(price))));
  const update = () => {
    let safe = 0;
    TASTERS.forEach(([, , , allergens], i) => {
      const blocked = allergens.some((a) => avoid.has(a));
      dishes[i].classList.toggle("no", blocked);
      safe += !blocked;
    });
    say.textContent = avoid.size ? `${safe} of ${TASTERS.length} dishes left for you.` : "Tap one and watch the menu change.";
  };
  const chips = Object.entries(ALLERGENS).map(([key, label]) => {
    const chip = h("button", { class: "chip", type: "button", "aria-pressed": "false", onclick: () => {
      avoid.has(key) ? avoid.delete(key) : avoid.add(key);
      chip.setAttribute("aria-pressed", avoid.has(key));
      update();
    } }, label);
    return chip;
  });
  update();

  const plate = tin();
  if (!calm()) onScroll(() => plate.point(scrollY / 260, -1), signal);
  return h("section", { class: "wrap hero" },
    h("div", {},
      h("h1", {}, "Tell Twiggy what you can’t eat. It finds what you can."),
      h("p", { class: "lead" }, "Say your allergies and diet once. Anything that breaks them cannot be ordered."),
      h("div", { class: "row" },
        h("button", { class: "btn", type: "button", onclick: () => start() }, "Find my food"),
        h("button", { class: "btn quiet", type: "button", onclick: () => start("/genie") }, "Ask Genie"),
        h("a", { class: "btn quiet", href: "/signin" }, "Sign in"))),
    h("div", { class: "stage" }, plate,
      h("div", { class: "taste glass" },
        h("h2", { id: "taste" }, "I can’t eat"),
        h("div", { class: "chips", role: "group", "aria-labelledby": "taste" }, chips),
        h("ul", {}, dishes), say)));
}

function around(start, signal) {
  const pick = (name) => start("/?cuisine=" + encodeURIComponent(name));
  if (calm()) {
    return h("section", { class: "wrap page" }, h("h2", {}, "Eight kitchens in one tin"),
      h("div", { class: "shelf" }, NAMES.map((name) => h("button", { type: "button", onclick: () => pick(name) }, bowl(name), name))));
  }
  const plate = tin();
  const lid = plate.querySelector(".lid");
  const names = NAMES.map((name) => h("div", {}, h("h3", {}, name), h("p", {}, CUISINES[name].join(", ")),
    h("button", { class: "btn", type: "button", onclick: () => pick(name) }, `Find ${name}`)));
  const jump = NAMES.map((name, i) => h("button", { type: "button", "aria-label": name, title: name, onclick: () => {
    const top = section.getBoundingClientRect().top + scrollY;
    scrollTo({ top: top + room() * (LID + (1 - LID) * (i / (NAMES.length - 1))), behavior: "smooth" });
  } }, bowl(name)));
  const LID = 0.12; // The share of the scroll spent taking the lid off.
  const section = h("section", { class: "pinned around", "aria-label": "Cuisines" }, h("div", { class: "pin" }, h("div", { class: "wrap" },
    plate, h("div", {}, h("div", { class: "names" }, names), h("div", { class: "jump", role: "group", "aria-label": "Choose a cuisine" }, jump)))));
  const room = () => section.offsetHeight - innerHeight;

  onScroll(() => {
    const box = section.getBoundingClientRect();
    if (box.bottom < 0 || box.top > innerHeight) return;
    const done = clamp(-box.top / room());
    const off = clamp(done / LID);
    lid.style.transform = `translate(${off * -70}%, ${off * -95}%) rotate(${off * -40}deg)`;
    lid.style.opacity = 1 - clamp((off - 0.6) / 0.4);
    // Eases into each bowl, so the wheel rests on a cuisine and does not stop between two.
    const at = clamp((done - LID) / (1 - LID)) * (NAMES.length - 1);
    const from = Math.floor(at);
    const part = clamp((at - from - 0.2) / 0.6);
    const position = from + part * part * (3 - 2 * part);
    const active = Math.round(position);
    plate.point(position, off < 1 ? -1 : active);
    names.forEach((el, i) => el.classList.toggle("on", i === active));
    jump.forEach((el, i) => el.setAttribute("aria-current", i === active));
  }, signal);
  return section;
}

const promise = () => h("section", { class: "wrap promise" },
  h("h2", {}, "The rules are not up for discussion"),
  h("dl", {}, [
    ["Your allergies always win", "Every dish is checked against your profile when you search, when you add it and again when you order."],
    ["Nothing without a yes", "Not from this site, and not from an AI assistant ordering for you."],
    ["Big orders ask twice", "Above ₹2,000 or over your own budget, Twiggy checks with you a second time."],
  ].map(([title, text]) => h("div", {}, h("dt", {}, title), h("dd", {}, text)))));

function pour(signal) {
  const glass = falooda();
  const steps = STEPS.map(([title, text]) => h("li", {}, h("b", {}, title), h("span", {}, text)));
  const section = h("section", { class: calm() ? "wrap page" : "pinned pour" }, h("div", { class: "pin" }, h("div", { class: "wrap" },
    h("div", {}, h("h2", {}, "Watch your order fill up"), h("ol", { class: "steps" }, steps)), glass)));
  if (calm()) {
    glass.fill(5);
    section.firstChild.className = "";
    return section;
  }
  onScroll(() => {
    const box = section.getBoundingClientRect();
    if (box.bottom < 0 || box.top > innerHeight) return;
    const amount = 0.35 + clamp(-box.top / (section.offsetHeight - innerHeight) / 0.9) * 4.65;
    glass.fill(amount);
    const now = Math.min(4, Math.floor(amount - 0.001));
    steps.forEach((step, i) => (step.className = i < now ? "done" : i === now ? "now" : ""));
  }, signal);
  return section;
}

const together = (start) => h("section", { class: "wrap connect" },
  h("div", {}, h("h2", {}, "Order with friends"),
    h("p", {}, "Pick a restaurant and share one link. Everyone adds their own dishes under their own diet and allergies, you place one order, and the bill is split by person.")),
  h("button", { class: "btn", type: "button", onclick: () => start() }, "Pick a restaurant"));

function connect() {
  const url = location.origin + "/mcp";
  return h("section", { class: "wrap connect" },
    h("div", {}, h("h2", {}, "Order from your own AI assistant"),
      h("p", {}, "Twiggy is also an MCP server, so Claude, Cursor and others can search, fill your cart and order, under the same rules. ",
        h("a", { href: "https://github.com/Vigyant05/twiggy-genie#readme" }, "Read how to connect"))),
    h("div", { class: "address" }, h("code", {}, url), h("button", { class: "btn", type: "button", onclick: async () => {
      try {
        await navigator.clipboard.writeText(url);
        toast("Address copied");
      } catch {
        toast("Your browser blocked copying. Select the address and copy it.", true);
      }
    } }, "Copy address")));
}

const foot = () => h("footer", { class: "wrap foot" }, h("span", {}, "Twiggy is a demo. No real food is delivered."),
  h("a", { href: "/docs" }, "API reference"), h("a", { href: "https://github.com/Vigyant05/twiggy-genie" }, "Source code"));
