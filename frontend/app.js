"use strict";

/*
 * Storefront: a tiny hash-routed single-page app over the shop API (proxied at /api).
 * No framework and no build step on purpose — it's here to give the e2e tests a real UI.
 *
 * Every element tests interact with carries a data-testid, so tests don't depend on
 * copy or layout.
 */

const API = "/api";
const root = document.getElementById("view");
const moneyFormat = new Intl.NumberFormat("uk-UA", { style: "currency", currency: "UAH" });
// The API sends money as decimal strings ("1499.99") — never as floats
const money = { format: (value) => moneyFormat.format(Number(value)) };

const STATUS_LABELS = {
  pending: "Очікує оплати",
  paid: "Оплачено",
  shipped: "Відправлено",
  completed: "Виконано",
  cancelled: "Скасовано",
};

// ---------- Token storage ----------
// localStorage can throw (private mode, blocked storage) — never let that break the app.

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

const auth = {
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

// ---------- API client ----------

class ApiError extends Error {
  constructor(status, detail) {
    super(formatDetail(detail));
    this.status = status;
    this.detail = detail;
  }
}

// The API speaks English; the storefront translates the messages customers can hit
const MESSAGES = [
  [/^Incorrect email or password$/, () => "Невірний email або пароль."],
  [/^Email already registered$/, () => "Цей email уже зареєстровано. Спробуйте увійти."],
  [/^Only (\d+) left in stock$/, (m) => `На складі лишилось лише ${m[1]} шт.`],
  [/^Cart is empty$/, () => "Кошик порожній."],
  [/^Product not found$/, () => "Товар не знайдено або він більше не продається."],
  [/^Cannot change order status/, () => "Це замовлення вже не можна змінити."],
  [/^Some items can't be ordered$/, () => "Деяких товарів уже немає в потрібній кількості. Перевірте кошик."],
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

async function api(path, { method = "GET", body, form, retry = true } = {}) {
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
      logout({ silent: true });
      throw new ApiError(401, "Сесія завершилась. Увійдіть знову.");
    }
    return api(path, { method, body, form, retry: false });
  }

  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail);
  return data;
}

// ---------- Helpers ----------

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function queryString(params) {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== "" && value !== null && value !== undefined) qs.set(key, value);
  }
  return qs.toString();
}

function flash(message, kind = "info") {
  const box = document.querySelector("[data-testid=flash]");
  box.textContent = message;
  box.dataset.kind = kind;
  box.hidden = false;
  clearTimeout(flash.timer);
  if (kind !== "error") flash.timer = setTimeout(() => { box.hidden = true; }, 4000);
}

function clearFlash() {
  document.querySelector("[data-testid=flash]").hidden = true;
}

function stockGauge(stock) {
  // Five segments; each stands for roughly 2 units, so 10+ reads as "full"
  const lit = Math.min(5, Math.ceil(stock / 2));
  const level = stock === 0 ? "out" : stock <= 3 ? "low" : "ok";
  const label = stock === 0 ? "Немає в наявності" : stock <= 3 ? `Залишилось ${stock}` : `В наявності: ${stock}`;
  const segments = Array.from({ length: 5 }, (_, i) => `<i class="${i < lit ? "on" : ""}"></i>`).join("");
  return `
    <span class="stock" data-testid="product-stock" data-stock="${stock}">
      <span class="gauge" data-level="${level}" aria-hidden="true">${segments}</span>
      ${label}
    </span>`;
}

function thumb(url, alt) {
  return url
    ? `<img class="thumb" src="${esc(url)}" alt="${esc(alt)}" loading="lazy">`
    : `<div class="thumb thumb-empty" aria-hidden="true">без фото</div>`;
}

function statusBadge(status) {
  return `<span class="status" data-status="${esc(status)}" data-testid="order-status">${esc(STATUS_LABELS[status] ?? status)}</span>`;
}

function requireLogin() {
  if (auth.loggedIn) return true;
  const next = encodeURIComponent(location.hash || "#/");
  location.hash = `#/login?next=${next}`;
  return false;
}

// ---------- Header state ----------

let me = null;

async function refreshHeader() {
  const loginLink = document.querySelector("[data-testid=nav-login]");
  const logoutBtn = document.querySelector("[data-testid=nav-logout]");
  const ordersLink = document.querySelector("[data-testid=nav-orders]");
  const userEl = document.querySelector("[data-testid=user-email]");

  if (auth.loggedIn) {
    try {
      me = await api("/users/me");
    } catch {
      me = null;
    }
  } else {
    me = null;
  }

  loginLink.hidden = Boolean(me);
  logoutBtn.hidden = !me;
  ordersLink.hidden = !me;
  userEl.hidden = !me;
  userEl.textContent = me ? me.email : "";
  await refreshCartCount();
}

async function refreshCartCount(animate = false) {
  const badge = document.querySelector("[data-testid=cart-count]");
  let count = 0;
  if (me) {
    try {
      count = (await api("/cart")).items_count;
    } catch { /* keep 0 */ }
  }
  badge.textContent = count;
  if (animate) {
    badge.classList.remove("bump");
    void badge.offsetWidth; // restart the animation
    badge.classList.add("bump");
  }
}

async function logout({ silent = false } = {}) {
  const refresh = auth.refresh;
  auth.clear();
  me = null;
  if (refresh) {
    fetch(`${API}/auth/logout`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refresh }),
    }).catch(() => {});
  }
  await refreshHeader();
  if (!silent) {
    location.hash = "#/";
    flash("Ви вийшли з акаунта.", "ok");
  }
}

document.querySelector("[data-testid=nav-logout]").addEventListener("click", () => logout());

// ---------- Views ----------

async function viewCatalog(view, params) {
  const q = params.get("q") ?? "";
  const category = params.get("category") ?? "";
  const sort = params.get("sort") ?? "newest";

  const [categories, page] = await Promise.all([
    api("/categories"),
    api(`/products?${queryString({ q, category, sort, limit: 50 })}`),
  ]);

  const options = categories
    .map((c) => `<option value="${esc(c.slug)}" ${c.slug === category ? "selected" : ""}>${esc(c.name)}</option>`)
    .join("");

  const rows = page.items.map((p) => `
    <li class="product-row" data-testid="product-row" data-slug="${esc(p.slug)}">
      ${thumb(p.images[0]?.url, p.name)}
      <div class="info">
        <a class="product-name" data-testid="product-name" href="#/product/${esc(p.slug)}">${esc(p.name)}</a>
        <p class="product-desc">${esc(p.description)}</p>
        ${stockGauge(p.stock)}
      </div>
      <span class="price" data-testid="product-price" data-amount="${esc(p.price)}">${money.format(p.price)}</span>
      <button class="btn btn-buy" type="button" data-testid="add-to-cart" data-product-id="${p.id}"
        ${p.stock === 0 ? "disabled" : ""}>В кошик</button>
    </li>`).join("");

  view.innerHTML = `
    <h1>Каталог</h1>
    <div class="catalog">
      <form class="filters" data-testid="filters" role="search">
        <label>Пошук
          <input type="search" name="q" value="${esc(q)}" placeholder="Назва або опис" data-testid="search-input">
        </label>
        <label>Категорія
          <select name="category" data-testid="category-select">
            <option value="">Усі категорії</option>${options}
          </select>
        </label>
        <label>Сортування
          <select name="sort" data-testid="sort-select">
            <option value="newest" ${sort === "newest" ? "selected" : ""}>Спочатку нові</option>
            <option value="price_asc" ${sort === "price_asc" ? "selected" : ""}>Дешевші спочатку</option>
            <option value="price_desc" ${sort === "price_desc" ? "selected" : ""}>Дорожчі спочатку</option>
            <option value="name" ${sort === "name" ? "selected" : ""}>За назвою</option>
          </select>
        </label>
      </form>
      <section aria-label="Товари">
        <p class="result-count" data-testid="result-count">Знайдено: ${page.total}</p>
        ${page.items.length
          ? `<ul class="price-list">${rows}</ul>`
          : `<div class="empty" data-testid="empty-state">Нічого не знайшлось. Спробуйте коротший запит або іншу категорію.</div>`}
      </section>
    </div>`;

  const form = view.querySelector("[data-testid=filters]");
  const apply = () => {
    const data = new URLSearchParams(new FormData(form));
    for (const [k, v] of [...data]) if (!v) data.delete(k);
    location.hash = `#/?${data}`;
  };
  form.addEventListener("submit", (e) => { e.preventDefault(); apply(); });
  form.querySelectorAll("select").forEach((s) => s.addEventListener("change", apply));

  view.querySelectorAll("[data-testid=add-to-cart]").forEach((btn) => {
    btn.addEventListener("click", () => addToCart(Number(btn.dataset.productId)));
  });
}

async function addToCart(productId, quantity = 1) {
  if (!requireLogin()) return;
  try {
    const cart = await api("/cart");
    const current = cart.items.find((l) => l.product_id === productId)?.quantity ?? 0;
    await api(`/cart/items/${productId}`, { method: "PUT", body: { quantity: current + quantity } });
    await refreshCartCount(true);
    flash("Додано в кошик.", "ok");
  } catch (err) {
    flash(err.message, "error");
  }
}

async function viewProduct(view, slug) {
  let p;
  try {
    p = await api(`/products/${encodeURIComponent(slug)}`);
  } catch (err) {
    if (err.status === 404) {
      view.innerHTML = `<div class="empty" data-testid="empty-state">Такого товару немає. <a href="#/">До каталогу</a></div>`;
      return;
    }
    throw err;
  }

  const gallery = p.images.length
    ? p.images.map((img) => thumb(img.url, p.name)).join("")
    : thumb(null, p.name);

  view.innerHTML = `
    <article class="product-page" data-testid="product-page" data-slug="${esc(p.slug)}">
      <div class="gallery">${gallery}</div>
      <div>
        <p class="muted"><a href="#/?category=${esc(p.category.slug)}">${esc(p.category.name)}</a></p>
        <h1 data-testid="product-title">${esc(p.name)}</h1>
        <p>${esc(p.description)}</p>
        <div class="buy-box">
          <span class="price" data-testid="product-price" data-amount="${esc(p.price)}">${money.format(p.price)}</span>
          <button class="btn btn-buy" type="button" data-testid="add-to-cart" ${p.stock === 0 ? "disabled" : ""}>В кошик</button>
          ${stockGauge(p.stock)}
        </div>
      </div>
    </article>`;

  view.querySelector("[data-testid=add-to-cart]").addEventListener("click", () => addToCart(p.id));
}

function authForm(view, { title, testid, submitLabel, fields, footer }) {
  view.innerHTML = `
    <h1>${title}</h1>
    <form class="form" data-testid="${testid}" novalidate>
      ${fields}
      <button class="btn btn-buy" type="submit" data-testid="${testid}-submit">${submitLabel}</button>
    </form>
    <p>${footer}</p>`;
  return view.querySelector("form");
}

function nextHash(params) {
  const next = params.get("next");
  return next && next.startsWith("#/") ? next : "#/";
}

async function viewLogin(view, params) {
  const form = authForm(view, {
    title: "Вхід",
    testid: "login",
    submitLabel: "Увійти",
    fields: `
      <label>Email <input type="email" name="email" autocomplete="email" required data-testid="login-email"></label>
      <label>Пароль <input type="password" name="password" autocomplete="current-password" required data-testid="login-password"></label>`,
    footer: `Ще немає акаунта? <a href="#/register?next=${encodeURIComponent(nextHash(params))}" data-testid="to-register">Зареєструватись</a>`,
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const data = new FormData(form);
    try {
      await login(data.get("email"), data.get("password"));
      location.hash = nextHash(params);
    } catch (err) {
      flash(err.message, "error");
    }
  });
}

async function login(email, password) {
  const body = new URLSearchParams({ username: email, password });
  const res = await fetch(`${API}/auth/login`, { method: "POST", body });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail);
  auth.save(data);
  await refreshHeader();
}

async function viewRegister(view, params) {
  const form = authForm(view, {
    title: "Реєстрація",
    testid: "register",
    submitLabel: "Створити акаунт",
    fields: `
      <label>Імʼя <input name="full_name" autocomplete="name" data-testid="register-name"></label>
      <label>Email <input type="email" name="email" autocomplete="email" required data-testid="register-email"></label>
      <label>Пароль <span class="hint">щонайменше 8 символів</span>
        <input type="password" name="password" autocomplete="new-password" minlength="8" required data-testid="register-password">
      </label>`,
    footer: `Вже є акаунт? <a href="#/login">Увійти</a>`,
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const data = new FormData(form);
    try {
      await api("/auth/register", {
        method: "POST",
        body: {
          email: data.get("email"),
          password: data.get("password"),
          full_name: data.get("full_name") || null,
        },
      });
      await login(data.get("email"), data.get("password"));
      flash("Акаунт створено.", "ok");
      location.hash = nextHash(params);
    } catch (err) {
      flash(err.message, "error");
    }
  });
}

const ISSUE_TEXT = {
  unavailable: "Товар більше не продається — приберіть його з кошика.",
  insufficient_stock: "Стільки немає на складі — зменшіть кількість.",
};

async function viewCart(view) {
  if (!requireLogin()) return;
  const cart = await api("/cart");

  if (!cart.items.length) {
    view.innerHTML = `
      <h1>Кошик</h1>
      <div class="empty" data-testid="empty-state">Кошик порожній. <a href="#/">Перейти до каталогу</a></div>`;
    return;
  }

  const rows = cart.items.map((line) => {
    const p = line.product;
    const name = p ? `<a href="#/product/${esc(p.slug)}">${esc(p.name)}</a>` : "Товар видалено";
    const max = p ? Math.max(p.stock, line.quantity) : line.quantity;
    return `
      <tr data-testid="cart-line" data-product-id="${line.product_id}">
        <td>${name}${line.issue ? `<div class="issue" data-testid="line-issue">${ISSUE_TEXT[line.issue]}</div>` : ""}</td>
        <td class="num">${p ? money.format(p.price) : "—"}</td>
        <td>
          <input class="qty" type="number" min="1" max="${max}" value="${line.quantity}"
            aria-label="Кількість" data-testid="line-qty" ${p ? "" : "disabled"}>
        </td>
        <td class="num" data-testid="line-total" data-amount="${esc(line.line_total)}">${money.format(line.line_total)}</td>
        <td><button class="link-button" type="button" data-testid="line-remove">Прибрати</button></td>
      </tr>`;
  }).join("");

  view.innerHTML = `
    <h1>Кошик</h1>
    <table class="cart-table">
      <thead><tr><th>Товар</th><th class="num">Ціна</th><th>Кількість</th><th class="num">Сума</th><th></th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <div class="total-line">
      <span>Разом</span>
      <strong data-testid="cart-total" data-amount="${esc(cart.total)}">${money.format(cart.total)}</strong>
    </div>

    <h2>Доставка</h2>
    <form class="form" data-testid="checkout">
      <label>Отримувач
        <input name="contact_name" autocomplete="name" required value="${esc(me?.full_name ?? "")}" data-testid="checkout-name">
      </label>
      <label>Телефон <span class="hint">у форматі +380XXXXXXXXX</span>
        <input name="phone" type="tel" autocomplete="tel" required pattern="\\+380\\d{9}" placeholder="+380" data-testid="checkout-phone">
      </label>
      <label>Місто і відділення Нової Пошти
        <input name="shipping_address" required minlength="5" data-testid="checkout-address">
      </label>
      <button class="btn btn-buy" type="submit" data-testid="checkout-submit" ${cart.can_checkout ? "" : "disabled"}>
        Оформити замовлення
      </button>
      ${cart.can_checkout ? "" : `<p class="issue" data-testid="checkout-blocked">Виправте позиції з позначками вище, щоб оформити замовлення.</p>`}
    </form>`;

  view.querySelectorAll("[data-testid=cart-line]").forEach((row) => {
    const productId = row.dataset.productId;
    row.querySelector("[data-testid=line-qty]").addEventListener("change", async (e) => {
      const quantity = Number(e.target.value);
      try {
        await api(`/cart/items/${productId}`, { method: "PUT", body: { quantity } });
      } catch (err) {
        flash(err.message, "error");
      }
      await refreshCartCount();
      await viewCart(view);
    });
    row.querySelector("[data-testid=line-remove]").addEventListener("click", async () => {
      await api(`/cart/items/${productId}`, { method: "DELETE" });
      await refreshCartCount();
      await viewCart(view);
    });
  });

  const form = view.querySelector("[data-testid=checkout]");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    const submit = form.querySelector("[data-testid=checkout-submit]");
    submit.disabled = true; // no double orders from double clicks
    try {
      const order = await api("/orders", { method: "POST", body: data });
      await refreshCartCount();
      flash(`Замовлення №${order.id} оформлено. Лист із деталями вже летить на пошту.`, "ok");
      location.hash = `#/orders/${order.id}`;
    } catch (err) {
      submit.disabled = false;
      flash(err.message, "error");
    }
  });
}

async function viewOrders(view) {
  if (!requireLogin()) return;
  const page = await api("/orders?limit=50");

  if (!page.items.length) {
    view.innerHTML = `
      <h1>Мої замовлення</h1>
      <div class="empty" data-testid="empty-state">Замовлень ще немає. <a href="#/">Обрати щось у каталозі</a></div>`;
    return;
  }

  const rows = page.items.map((o) => `
    <tr data-testid="order-row" data-order-id="${o.id}">
      <td><a href="#/orders/${o.id}">№${o.id}</a></td>
      <td>${new Date(o.created_at).toLocaleString("uk-UA")}</td>
      <td>${statusBadge(o.status)}</td>
      <td class="num">${money.format(o.total)}</td>
    </tr>`).join("");

  view.innerHTML = `
    <h1>Мої замовлення</h1>
    <table class="cart-table">
      <thead><tr><th>Номер</th><th>Дата</th><th>Статус</th><th class="num">Сума</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>`;
}

async function viewOrder(view, id) {
  if (!requireLogin()) return;
  let o;
  try {
    o = await api(`/orders/${encodeURIComponent(id)}`);
  } catch (err) {
    if (err.status === 404) {
      view.innerHTML = `<div class="empty" data-testid="empty-state">Замовлення не знайдено. <a href="#/orders">Мої замовлення</a></div>`;
      return;
    }
    throw err;
  }

  const items = o.items.map((i) => `
    <tr>
      <td>${esc(i.product_name)}</td>
      <td class="num">${money.format(i.unit_price)}</td>
      <td class="num">${i.quantity}</td>
      <td class="num">${money.format(i.line_total)}</td>
    </tr>`).join("");

  view.innerHTML = `
    <article data-testid="order-page" data-order-id="${o.id}">
      <h1>Замовлення <span data-testid="order-id">№${o.id}</span></h1>
      <p>${statusBadge(o.status)}
        ${o.cancel_reason ? `<span class="muted" data-testid="cancel-reason">${esc(o.cancel_reason)}</span>` : ""}</p>
      <table class="cart-table">
        <thead><tr><th>Товар</th><th class="num">Ціна</th><th class="num">Кількість</th><th class="num">Сума</th></tr></thead>
        <tbody>${items}</tbody>
      </table>
      <div class="total-line"><span>Разом</span><strong data-testid="order-total" data-amount="${esc(o.total)}">${money.format(o.total)}</strong></div>
      <h2>Доставка</h2>
      <p>${esc(o.contact_name)}, ${esc(o.phone)}<br>${esc(o.shipping_address)}</p>
      ${o.status === "pending" ? `
        <p class="muted">Замовлення чекає на оплату. Неоплачені замовлення скасовуються автоматично за 30 хвилин.</p>
        <button class="btn" type="button" data-testid="cancel-order">Скасувати замовлення</button>` : ""}
    </article>`;

  view.querySelector("[data-testid=cancel-order]")?.addEventListener("click", async () => {
    try {
      await api(`/orders/${o.id}/cancel`, { method: "POST" });
      flash(`Замовлення №${o.id} скасовано.`, "ok");
      await viewOrder(view, id);
    } catch (err) {
      flash(err.message, "error");
    }
  });
}

// ---------- Router ----------

const routes = [
  [/^\/$/, (el, m, params) => viewCatalog(el, params)],
  [/^\/product\/([^/]+)$/, (el, m) => viewProduct(el, decodeURIComponent(m[1]))],
  [/^\/login$/, (el, m, params) => viewLogin(el, params)],
  [/^\/register$/, (el, m, params) => viewRegister(el, params)],
  [/^\/cart$/, (el) => viewCart(el)],
  [/^\/orders$/, (el) => viewOrders(el)],
  [/^\/orders\/(\d+)$/, (el, m) => viewOrder(el, m[1])],
];

let latestRender = 0;

async function render() {
  // Each render draws into its own detached element and is mounted only if no newer
  // navigation started meanwhile. Otherwise a slow, stale render could finish last and
  // overwrite the page the user has already moved to.
  const ticket = ++latestRender;
  const target = document.createElement("div");
  const [path, query = ""] = (location.hash.slice(1) || "/").split("?");
  const params = new URLSearchParams(query);
  root.setAttribute("aria-busy", "true");
  root.dataset.ready = "false";

  try {
    const route = routes.find(([pattern]) => pattern.test(path));
    if (route) {
      await route[1](target, path.match(route[0]), params);
    } else {
      target.innerHTML = `<div class="empty" data-testid="empty-state">Сторінку не знайдено. <a href="#/">До каталогу</a></div>`;
    }
  } catch (err) {
    target.innerHTML = `<div class="empty" data-testid="load-error">Не вдалося завантажити сторінку: ${esc(err.message)}</div>`;
  }

  if (ticket !== latestRender) return; // a newer navigation owns the page now
  root.replaceChildren(target);
  root.removeAttribute("aria-busy");
  root.dataset.ready = "true";
}

window.addEventListener("hashchange", () => {
  if (document.querySelector("[data-testid=flash]").dataset.kind === "error") clearFlash();
  render();
});

refreshHeader().then(render);
