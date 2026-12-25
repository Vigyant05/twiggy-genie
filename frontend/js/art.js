// Every picture on the site is drawn here: the logo, a bowl for each cuisine, the spice tin and the falooda glass.
import { art } from "./dom.js";

export const CUISINES = {
  "South Indian": ["Masala Dosa", "Idli Sambar", "Medu Vada"],
  Biryani: ["Hyderabadi Chicken Biryani", "Veg Dum Biryani"],
  "Street Food": ["Pani Puri", "Vada Pav", "Bhel Puri"],
  Chinese: ["Schezwan Fried Rice", "Chilli Paneer"],
  Seafood: ["Prawn Curry", "Fish Fry", "Crab Masala"],
  Healthy: ["Quinoa Salad", "Millet Khichdi"],
  Desserts: ["Gulab Jamun", "Rasmalai", "Fruit Custard"],
  "North Indian": ["Paneer Butter Masala", "Butter Chicken", "Dal Makhani"],
};
export const NAMES = Object.keys(CUISINES);

const SPRIG = `<path d="M26 6c1 11 1 18-3 24-3 4.5-9 4-9 8 0 3.5 5 5 11 4.5" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round"/>
<path d="M26.5 11C24 5.5 25 2.5 28 .5c3 3 3 7-1.5 10.5z"/><path d="M28 17c1.5-6 6-8.5 13-8.5C40.5 14.5 35 19 28 17z"/><path d="M25 18C21.5 12.5 16 11 9.5 13c2.5 5.5 9 8.5 15.5 5z"/><path d="M26.5 25.5c4-4.5 9-5 14.5-1.5-3.5 4.5-9.5 5.5-14.5 1.5z"/><path d="M22.5 27C18 22.5 13 22.5 7.5 26c4 4.5 10 5 15 1z"/>`;

export const sprig = () => art(`<svg class="sprig" viewBox="0 0 48 48" fill="currentColor" aria-hidden="true">${SPRIG}</svg>`);

/** Repeatable randomness, so a bowl looks the same every time it is drawn. */
function dice(seed) {
  return () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
}

function scatter(count, seed, reach, draw) {
  const roll = dice(seed);
  let out = "";
  for (let i = 0; i < count; i++) {
    const angle = roll() * Math.PI * 2;
    const far = Math.sqrt(roll()) * reach;
    out += draw((Math.cos(angle) * far).toFixed(1), (Math.sin(angle) * far).toFixed(1), Math.round(roll() * 360), roll());
  }
  return out;
}

const leaf = (x, y, turn, size = 1, fill = "#4C7A34") =>
  `<path transform="translate(${x} ${y}) rotate(${turn}) scale(${size})" d="M-8 0C-4-6 4-6 9 0 4 6-4 6-8 0z" fill="${fill}"/>`;
const flecks = (count, seed, fill) =>
  scatter(count, seed, 38, (x, y, turn) => `<rect x="${x}" y="${y}" width="3.4" height="1.8" rx=".9" fill="${fill}" transform="rotate(${turn} ${x} ${y})"/>`);

const FOOD = {
  "South Indian": ["#DD7A26", () =>
    flecks(14, 7, "#A8481A") +
    [[-13, -10], [14, -7], [0, 15]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="15.5" fill="#F3E9DA"/><circle cx="${x - 2}" cy="${y - 2}" r="11.5" fill="#FFFAF1"/>`).join("") +
    leaf(-24, 20, 40) + leaf(26, 17, -50, 0.9)],
  Biryani: ["#E2A93B", () =>
    scatter(150, 11, 41, (x, y, turn, n) => `<rect x="${x}" y="${y}" width="8" height="2.5" rx="1.25" fill="${n < 0.45 ? "#FFF4D8" : n < 0.8 ? "#F6CF6B" : "#E9872B"}" transform="rotate(${turn} ${x} ${y})"/>`) +
    `<path d="M-20-6c4-10 18-11 21-2s-7 13-13 12-11-4-8-10z" fill="#8B4420"/><path d="M8 14c5-8 17-5 17 2s-9 9-14 7-6-5-3-9z" fill="#7A3819"/>` +
    leaf(12, -20, -30, 1.1) + leaf(20, -13, 40, 0.9, "#5F8F42")],
  "Street Food": ["#5E7F33", () =>
    [[0, -21], [20, -4], [12, 20], [-13, 20], [-21, -4], [0, 2]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="11.5" fill="#D89438"/><circle cx="${x - 1.5}" cy="${y - 1.5}" r="9" fill="#EDB658"/><ellipse cx="${x}" cy="${y}" rx="5.2" ry="4.2" fill="#7C4A1B"/><circle cx="${x + 1}" cy="${y}" r="2.2" fill="#A9C65B"/>`).join("") +
    flecks(18, 23, "#F8D66D")],
  Chinese: ["#B8702B", () =>
    [36, 30, 24, 18, 12, 6].map((r, i) => `<path d="M${-r} 0c${r * 0.3}-${r * 1.3} ${r * 1.5}-${r * 1.4} ${r * 2} 0s-${r * 1.5} ${r * 1.4}-${r * 2} 0" fill="none" stroke="${i % 2 ? "#F1C572" : "#E3A74B"}" stroke-width="4.2" transform="rotate(${i * 47})"/>`).join("") +
    scatter(12, 5, 34, (x, y, turn) => `<rect x="${x}" y="${y}" width="11" height="2.8" rx="1.4" fill="#C8301E" transform="rotate(${turn} ${x} ${y})"/>`) +
    scatter(16, 31, 36, (x, y) => `<circle cx="${x}" cy="${y}" r="2.3" fill="none" stroke="#6FA04A" stroke-width="1.6"/>`)],
  Seafood: ["#A92E1D", () =>
    `<path d="M-34 6c12 9 22-8 34 0s22-6 34-2" fill="none" stroke="#D9613A" stroke-width="5" stroke-linecap="round"/>` +
    [[-13, -12, 0], [15, -4, 110], [-3, 18, 230]].map(([x, y, turn]) => `<g transform="translate(${x} ${y}) rotate(${turn})"><path d="M-10 6C-14-8 4-15 11-4" fill="none" stroke="#F79A78" stroke-width="9.5" stroke-linecap="round"/><path d="M-12-1l7-3M-7-8l5 5M1-11l1 7" stroke="#D65B3E" stroke-width="1.8" stroke-linecap="round"/><path d="M-11 9l-5 5 9-1z" fill="#D65B3E"/></g>`).join("") +
    leaf(24, 22, 30) + leaf(-28, 14, -60, 0.8)],
  Healthy: ["#7FA84B", () =>
    scatter(12, 41, 33, (x, y, turn, n) => leaf(x, y, turn, 1.5, n < 0.5 ? "#4F8436" : "#A3C763")) +
    [[-16, -8], [13, 14]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="10.5" fill="#4F8B3B"/><circle cx="${x}" cy="${y}" r="9" fill="#E2F0C2"/><circle cx="${x}" cy="${y}" r="4.5" fill="#CBE29D"/>`).join("") +
    [[14, -14], [-8, 17], [28, -1]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="7" fill="#D8412F"/><circle cx="${x - 1.5}" cy="${y - 1.5}" r="2" fill="#F48C74"/>`).join("") +
    `<path d="M-30 6a12 12 0 0 1 14 12" fill="none" stroke="#9B3B78" stroke-width="3" stroke-linecap="round"/>`],
  Desserts: ["#E9B565", () =>
    [[-13, -11], [14, -9], [-9, 15], [17, 15]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="13.5" fill="#6E2F17"/><circle cx="${x - 2}" cy="${y - 2}" r="10.5" fill="#8E4220"/><ellipse cx="${x - 5}" cy="${y - 6}" rx="3.2" ry="2" fill="#D08A58" transform="rotate(-30 ${x - 5} ${y - 6})"/>`).join("") +
    flecks(20, 13, "#8DB55E") + leaf(1, 1, 20, 0.8, "#E4578A") + leaf(-28, 3, 80, 0.7, "#E4578A")],
  "North Indian": ["#D5521B", () =>
    `<path d="M-28-6c8-20 44-22 52-2s-14 34-32 26-14-24 2-24 16 12 6 14" fill="none" stroke="#F7C79A" stroke-width="3.4" stroke-linecap="round"/>` +
    [[-17, -15, 12], [13, -17, -20], [22, 9, 30], [-20, 13, -8], [0, 23, 18], [1, -1, 40]].map(([x, y, turn]) => `<rect x="${x - 7}" y="${y - 7}" width="14" height="14" rx="3" fill="#F2D9B1" transform="rotate(${turn} ${x} ${y})"/><rect x="${x - 6}" y="${y - 7}" width="11" height="10" rx="2.5" fill="#FFF1D9" transform="rotate(${turn} ${x} ${y})"/>`).join("") +
    flecks(16, 3, "#5B8A3A")],
};

/** One bowl, centred on 0,0 and 50 wide each way. */
function bowlShape(cuisine) {
  const [base, food] = FOOD[cuisine] || FOOD["North Indian"];
  const id = "b" + NAMES.indexOf(cuisine);
  return `<circle r="50" fill="var(--rim)"/><circle r="46.5" fill="var(--steel)"/><clipPath id="${id}"><circle r="42"/></clipPath>
    <g clip-path="url(#${id})"><circle r="42" fill="${base}"/>${food()}</g><path d="M-33-33a46.5 46.5 0 0 1 40-13" fill="none" stroke="#fff" stroke-opacity=".7" stroke-width="2.2" stroke-linecap="round"/>`;
}

export const bowl = (cuisine) => art(`<svg class="bowl" viewBox="-51 -51 102 102" aria-hidden="true">${bowlShape(cuisine)}</svg>`);

/** A frosted glass card with bowls behind it, partly seen through the glass and partly sticking out. */
export function pane(cuisines, ...content) {
  const front = document.createElement("div");
  front.className = "glass front";
  front.append(...content.flat().filter(Boolean));
  const box = document.createElement("div");
  box.className = "pane";
  box.append(...cuisines.map(bowl), front);
  return box;
}

/** The steel tin with all eight cuisines. `point` turns it so a bowl (fractions allowed) faces the pointer. */
export function tin() {
  const bowls = NAMES.map((name, i) => {
    const a = (i * Math.PI) / 4;
    return `<g transform="translate(${(Math.cos(a) * 132).toFixed(2)} ${(Math.sin(a) * 132).toFixed(2)})"><g class="slot" data-cuisine="${name}">${bowlShape(name)}</g></g>`;
  }).join("");
  const el = art(`<div class="tin" aria-hidden="true"><svg viewBox="-202 -202 404 404"><circle r="201" fill="var(--rim)"/><circle r="193" fill="var(--steel)"/><circle r="186" fill="none" stroke="var(--rim)" stroke-width="1.5"/>
    <g class="wheel">${bowls}<circle r="70" fill="var(--rim)"/><circle r="66" fill="var(--steel)"/><g fill="currentColor" class="mark" transform="translate(-40 -40) scale(1.66)">${SPRIG}</g></g></svg><div class="lid"><i></i></div></div>`);
  const slots = [...el.querySelectorAll(".slot")];
  const wheel = el.querySelector(".wheel");
  el.point = (position, active = Math.round(position)) => {
    wheel.style.setProperty("--turn", -position * 45 + "deg");
    slots.forEach((slot, i) => slot.classList.toggle("on", i === active));
  };
  el.point(0, -1);
  return el;
}

const LAYERS = ["#D93A72", "#74427F", "#F6E3C6", "#F9BFD2", "#FFF3E4"];

/** A falooda with one layer per order status. `fill` takes 0 to 5. */
export function falooda() {
  const height = 46;
  const bands = LAYERS.map((color, i) => {
    const y = 268 - i * height;
    let detail = "";
    if (i === 1) detail = scatter(46, 17, 1, (x, y2, turn, n) => `<ellipse cx="${100 + x * 52}" cy="${y - 6 - n * 34}" rx="3" ry="2" fill="#3B1D42"/>`);
    if (i === 2) detail = [0, 1, 2, 3].map((n) => `<path d="M34 ${y - 8 - n * 10}c22-12 30 12 54 0s34 10 78-2" fill="none" stroke="#E2BE8C" stroke-width="3"/>`).join("");
    return `<g class="layer"><rect x="20" y="${y - height}" width="160" height="${height + 1}" fill="${color}"/>${detail}</g>`;
  }).reverse().join(""); // Last layer first, so each one rises from behind those already poured.
  const el = art(`<svg class="falooda" viewBox="0 0 200 350" aria-hidden="true"><defs><clipPath id="glass"><path d="M38 34h124l-15 226c-1 8-6 12-14 12H67c-8 0-13-4-14-12z"/></clipPath></defs>
    <g class="top"><circle cx="82" cy="36" r="27" fill="#FFC9DA"/><circle cx="120" cy="32" r="25" fill="#FFF3E4"/>${scatter(10, 9, 20, (x, y, turn) => `<rect x="${100 + +x}" y="${22 + +y * 0.6}" width="7" height="2.6" rx="1.3" fill="#7FA65B" transform="rotate(${turn} ${100 + +x} ${22 + +y * 0.6})"/>`)}<path d="M136 26 160-6" stroke="var(--p)" stroke-width="6" stroke-linecap="round"/></g>
    <g clip-path="url(#glass)"><rect width="200" height="350" fill="var(--glass-fill)"/>${bands}</g>
    <path d="M36 32h128l-15.5 229c-1 9-7 13-15.5 13H67c-8.5 0-14.5-4-15.5-13z" fill="none" stroke="var(--rim)" stroke-width="4" stroke-linejoin="round"/><path d="M54 52l11 170" stroke="#fff" stroke-opacity=".55" stroke-width="6" stroke-linecap="round"/>
    <path d="M92 274h16v34H92z" fill="var(--steel)" stroke="var(--rim)" stroke-width="3"/><rect x="58" y="306" width="84" height="12" rx="6" fill="var(--steel)" stroke="var(--rim)" stroke-width="3"/></svg>`);
  const layers = [...el.querySelectorAll(".layer")].reverse();
  el.fill = (amount) => {
    layers.forEach((layer, i) => layer.style.setProperty("--full", Math.min(1, Math.max(0, amount - i))));
    el.classList.toggle("full", amount >= 5);
  };
  el.fill(0);
  return el;
}

/** The green or red square used on Indian menus. */
export function mark(type) {
  const color = type === "veg" ? "#1C8A45" : type === "egg" ? "#C98A00" : "#B3261E";
  const inside = type === "nonveg" ? `<path d="M8 4.5 12 11.5H4z" fill="${color}"/>` : `<circle cx="8" cy="8" r="3.6" fill="${color}"/>`;
  const label = { veg: "Veg", egg: "Contains egg", nonveg: "Non-veg" }[type];
  return art(`<svg class="mark-${type} vegmark" viewBox="0 0 16 16" role="img" aria-label="${label}"><rect x="1" y="1" width="14" height="14" rx="2.5" fill="#fff" stroke="${color}" stroke-width="1.7"/>${inside}</svg>`);
}
