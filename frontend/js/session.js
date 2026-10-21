// Who is logged in, the cart badge, and catalog metadata loaded once per page load.

import { api, auth, loginRequest, logoutRequest, setSessionLostHandler } from "./api.js";
import { flash } from "./ui.js";

export const session = { me: null };

export async function refreshHeader() {
  session.me = null;
  if (auth.loggedIn) {
    try {
      session.me = await api("/users/me");
    } catch { /* stays logged out */ }
  }
  const me = session.me;
  const $ = (id) => document.querySelector(`[data-testid=${id}]`);
  $("nav-login").hidden = Boolean(me);
  $("nav-logout").hidden = !me;
  $("nav-orders").hidden = !me;
  $("nav-admin").hidden = !me?.role || me.role !== "admin";
  $("user-email").hidden = !me;
  $("user-email").textContent = me ? me.email : "";
  await refreshCartCount();
}

export async function refreshCartCount(animate = false) {
  const badge = document.querySelector("[data-testid=cart-count]");
  let count = 0;
  if (session.me) {
    try {
      count = (await api("/cart")).items_count;
    } catch { /* keep 0 */ }
  }
  badge.textContent = count;
  badge.dataset.empty = String(count === 0);
  if (animate) {
    badge.classList.remove("bump");
    void badge.offsetWidth; // restart the animation
    badge.classList.add("bump");
  }
}

export async function login(email, password) {
  await loginRequest(email, password);
  await refreshHeader();
}

export async function logout() {
  logoutRequest();
  await refreshHeader();
  location.hash = "#/";
  flash("Ви вийшли з акаунта.", "ok");
}

setSessionLostHandler(() => refreshHeader());

export function requireLogin() {
  if (auth.loggedIn) return true;
  const next = encodeURIComponent(location.hash || "#/");
  location.hash = `#/login?next=${next}`;
  return false;
}

export async function addToCart(productId, quantity = 1) {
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

// Category tree and attribute names change rarely: load once, share everywhere
let catalogMeta = null;

// The admin panel calls this after changing categories or characteristics
export function invalidateCatalogMeta() {
  catalogMeta = null;
}

export const isAdmin = () => session.me?.role === "admin";

export async function getCatalogMeta() {
  catalogMeta ??= Promise.all([api("/categories/tree"), api("/attributes")]).then(([tree, attributes]) => {
    const bySlug = new Map();
    const walk = (nodes, parent) => nodes.forEach((n) => {
      bySlug.set(n.slug, { ...n, parent });
      walk(n.children, n);
    });
    walk(tree, null);
    return { tree, bySlug, attributes: new Map(attributes.map((a) => [a.code, a])) };
  }).catch((err) => { catalogMeta = null; throw err; });
  return catalogMeta;
}
