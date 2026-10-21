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

// The API speaks English; the storefront translates the messages customers can hit
const MESSAGES = [
  [/^Incorrect email or password$/, () => "Невірний email або пароль."],
  [/^Email already registered$/, () => "Цей email уже зареєстровано. Спробуйте увійти."],
  [/^Only (\d+) left in stock$/, (m) => `На складі лишилось лише ${m[1]} шт.`],
  [/^Cart is empty$/, () => "Кошик порожній."],
  [/^Product not found$/, () => "Товар не знайдено або він більше не продається."],
  [/^Cannot change order status/, () => "Це замовлення вже не можна змінити."],
  [/^Some items can't be ordered$/, () => "Деяких товарів уже немає в потрібній кількості. Перевірте кошик."],
  [/^Not authenticated$/, () => "Увійдіть, щоб продовжити."],
  // Admin panel
  [/^Admins only$/, () => "Тільки для адміністраторів."],
  [/with this name or slug already exists$/, () => "Така назва або slug уже зайняті."],
  [/with this slug already exists$/, () => "Такий slug уже зайнятий — придумайте інший."],
  [/^Attribute code already exists$/, () => "Характеристика з таким кодом уже існує."],
  [/^old_price must be greater than price$/, () => "Стара ціна має бути більшою за нову."],
  [/^Category still has subcategories$/, () => "У категорії є підкатегорії — спершу перенесіть або видаліть їх."],
  [/^Category still has products$/, () => "У категорії є товари — спершу перенесіть їх в іншу."],
  [/^Brand still has products$/, () => "Цей бренд стоїть у товарах — спершу змініть їм бренд."],
  [/^Some products still have this attribute$/, () => "Ця характеристика заповнена в товарах — спершу приберіть її звідти."],
  [/^A category can't be moved inside itself$/, () => "Категорію не можна перенести всередину неї самої."],
  [/^You can't change your own role or status$/, () => "Свою роль чи статус змінити не можна."],
  [/^Only JPEG, PNG and WebP images are allowed$/, () => "Підтримуються лише JPEG, PNG і WebP."],
  [/^Image is larger than (\d+) MB$/, (m) => `Файл більший за ${m[1]} МБ.`],
  [/^A product can have at most (\d+) images$/, (m) => `Не більше ${m[1]} фото на товар.`],
];

function translate(message) {
  for (const [pattern, render] of MESSAGES) {
    const match = message.match(pattern);
    if (match) return render(match);
  }
  return message;
}

function formatDetail(detail) {
  if (!detail) return "Щось пішло не так. Спробуйте ще раз.";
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
    if (!res.ok) throw new ApiError(res.status, "Сесія завершилась. Увійдіть знову.");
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
      throw new ApiError(401, "Сесія завершилась. Увійдіть знову.");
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
