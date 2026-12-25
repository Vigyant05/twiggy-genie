// Talks to the same REST API that /docs describes. The session lives in an httpOnly cookie, never in this code.

export const state = { user: null, cart: null };

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function explain(body, status) {
  if (body?.message) return body.message;
  if (typeof body?.detail === "string") return body.detail;
  if (Array.isArray(body?.detail)) {
    return body.detail.map((d) => `${d.loc?.at(-1) ?? "Form"}: ${d.msg.replace("Value error, ", "")}`).join(". ");
  }
  return status >= 500 ? "Twiggy's server had a problem. Try again in a moment." : "That did not work. Try again.";
}

export async function api(path, { method = "GET", body, signal } = {}) {
  let response;
  try {
    response = await fetch("/api" + path, {
      method,
      signal,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body && JSON.stringify(body),
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError(0, "OFFLINE", "Twiggy could not be reached. Check your connection and try again.");
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && state.user) {
      state.user = state.cart = null;
      dispatchEvent(new Event("signedout"));
    }
    throw new ApiError(response.status, data?.code, explain(data, response.status));
  }
  return data;
}

/** Sends a message to Genie and hands over each event as it arrives. */
export async function chat(text, onEvent, signal) {
  let response;
  try {
    response = await fetch("/api/chat", { method: "POST", signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError(0, "OFFLINE", "Twiggy could not be reached. Check your connection and try again.");
  }
  if (!response.ok) throw new ApiError(response.status, null, explain(await response.json().catch(() => null), response.status));
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    const lines = (rest + value).split("\n");
    rest = lines.pop();
    lines.forEach((line) => onEvent(JSON.parse(line)));
  }
}

/** Loads the user and cart, or leaves both empty when nobody is signed in. */
export async function loadUser() {
  try {
    [state.user, state.cart] = await Promise.all([api("/profile"), api("/cart")]);
  } catch (error) {
    if (error.status !== 401) throw error;
    state.user = state.cart = null;
  }
  dispatchEvent(new Event("userchange"));
}

export function setCart(cart) {
  state.cart = cart;
  dispatchEvent(new Event("cartchange"));
}
