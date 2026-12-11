// HTTP client for the shop API (proxied by nginx at /api) and token storage.

export const API = "/api";

// localStorage can throw (private mode, blocked storage) — never let that break the app
const store = {
  get(key) {
    try { return localStorage.getItem(key); } catch { return null; }
  },
  set(key, value) {
    try { localStorage.setItem(key, value); } catch { /* ignore */ }
  },
  remove(key) {
    try { localStorage.removeItem(key); } catch { /* ignore */ }
  },
};

export const auth = {
  get access() { return store.get("access_token"); },
  get refresh() { return store.get("refresh_token"); },
  save(tokens) {
    store.set("access_token", tokens.access_token);
    store.set("refresh_token", tokens.refresh_token);
  },
  clear() {
    store.remove("access_token");
    store.remove("refresh_token");
  },
  get loggedIn() { return Boolean(this.access); },
};

// Raw API errors are written for developers; the storefront rewords the ones customers
// and admins can hit into friendlier, actionable messages
const MESSAGES = [
  [/^Incorrect email or password$/, () => "Wrong email or password."],
  [/^Email already registered$/, () => "This email is already registered. Try logging in."],
  [/^Only (\d+) left in stock$/, (m) => `Only ${m[1]} left in stock.`],
  [/^Cart is empty$/, () => "Your cart is empty."],
  [/^Product not found$/, () => "Product not found or no longer sold."],
  [/^Cannot change order status/, () => "This order can no longer be changed."],
  [/^Some items can't be ordered$/, () => "Some items are no longer available in the requested quantity. Check your cart."],
  [/^Not authenticated$/, () => "Log in to continue."],
  // Admin panel
  [/^Admins only$/, () => "Admins only."],
  [/with this name or slug already exists$/, () => "This name or slug is already taken."],
  [/with this slug already exists$/, () => "This slug is already taken — pick another one."],
  [/^Attribute code already exists$/, () => "A characteristic with this code already exists."],
  [/^old_price must be greater than price$/, () => "The old price must be higher than the new one."],
  [/^Category still has subcategories$/, () => "This category has subcategories — move or delete them first."],
  [/^Category still has products$/, () => "This category has products — move them to another category first."],
  [/^Brand still has products$/, () => "Products still use this brand — change their brand first."],
  [/^Some products still have this attribute$/, () => "Products still have this characteristic filled in — remove it from them first."],
  [/^A category can't be moved inside itself$/, () => "A category can't be moved inside itself."],
  [/^You can't change your own role or status$/, () => "You can't change your own role or status."],
  [/^Only JPEG, PNG and WebP images are allowed$/, () => "Only JPEG, PNG and WebP are supported."],
  [/^Image is larger than (\d+) MB$/, (m) => `The file is larger than ${m[1]} MB.`],
  [/^A product can have at most (\d+) images$/, (m) => `At most ${m[1]} photos per product.`],
];

function translate(message) {
  for (const [pattern, render] of MESSAGES) {
    const match = message.match(pattern);
    if (match) return render(match);
  }
  return message;
}

function formatDetail(detail) {
  if (!detail) return "Something went wrong. Please try again.";
  if (typeof detail === "string") return translate(detail);
  if (Array.isArray(detail)) {
    // FastAPI validation errors: [{loc: [...], msg: "..."}]
    return detail.map((d) => `${d.loc.slice(1).join(".")}: ${d.msg}`).join("; ");
  }
  if (detail.message) return translate(detail.message);
  return JSON.stringify(detail);
}

export class ApiError extends Error {
  constructor(status, detail) {
    super(formatDetail(detail));
    this.status = status;
    this.detail = detail;
  }
}

let refreshing = null;

async function refreshTokens() {
  // Concurrent 401s share one refresh call: refresh tokens are single-use
  refreshing ??= (async () => {
    const res = await fetch(`${API}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: auth.refresh }),
    });
    if (!res.ok) throw new ApiError(res.status, "Your session has expired. Please log in again.");
    auth.save(await res.json());
  })().finally(() => { refreshing = null; });
  return refreshing;
}

// Called when the session can't be refreshed; set by session.js
let onSessionLost = () => {};
export function setSessionLostHandler(handler) { onSessionLost = handler; }

export async function api(path, { method = "GET", body, form, raw = false, retry = true } = {}) {
  const headers = {};
  if (auth.access) headers.Authorization = `Bearer ${auth.access}`;

  let payload;
  if (form) {
    payload = form;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  const res = await fetch(`${API}${path}`, { method, headers, body: payload });

  if (res.status === 401 && retry && auth.refresh) {
    try {
      await refreshTokens();
    } catch {
      auth.clear();
      onSessionLost();
      throw new ApiError(401, "Your session has expired. Please log in again.");
    }
    return api(path, { method, body, form, raw, retry: false });
  }

  if (raw && res.ok) return res; // file downloads: the caller reads the body
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail);
  return data;
}

export async function loginRequest(email, password) {
  const body = new URLSearchParams({ username: email, password });
  const res = await fetch(`${API}/auth/login`, { method: "POST", body });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail);
  auth.save(data);
}

export function logoutRequest() {
  const refresh = auth.refresh;
  auth.clear();
  if (!refresh) return;
  fetch(`${API}/auth/logout`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refresh }),
  }).catch(() => {});
}
