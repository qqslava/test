// Admin panel routes. Every screen is guarded: guests go to login, customers see a 403 page.
// The API checks the role on every call anyway; this guard only keeps the UI honest.

import { requireLogin, session } from "../session.js";
import { adminDashboard } from "./dashboard.js";
import { adminOrder, adminOrders } from "./orders.js";
import { adminReviews, adminUsers } from "./people.js";
import { adminProductForm, adminProducts } from "./products.js";
import { adminAttributes, adminBrands, adminCategories } from "./taxonomy.js";
import { adminTransfer } from "./transfer.js";

function guarded(screen) {
  return async (view, match, params) => {
    if (!requireLogin()) return;
    if (session.me?.role !== "admin") {
      view.innerHTML = `
        <div class="empty" data-testid="admin-forbidden">
          <p>Цей розділ лише для адміністраторів.</p>
          <a class="btn" href="#/">До магазину</a>
        </div>`;
      return;
    }
    await screen(view, match, params);
  };
}

export const adminRoutes = [
  [/^\/admin$/, guarded((el) => adminDashboard(el))],
  [/^\/admin\/products$/, guarded((el, m, params) => adminProducts(el, params))],
  [/^\/admin\/products\/([^/]+)$/, guarded((el, m) => adminProductForm(el, decodeURIComponent(m[1])))],
  [/^\/admin\/categories$/, guarded((el, m, params) => adminCategories(el, params))],
  [/^\/admin\/brands$/, guarded((el) => adminBrands(el))],
  [/^\/admin\/attributes$/, guarded((el) => adminAttributes(el))],
  [/^\/admin\/orders$/, guarded((el, m, params) => adminOrders(el, params))],
  [/^\/admin\/orders\/(\d+)$/, guarded((el, m) => adminOrder(el, m[1]))],
  [/^\/admin\/reviews$/, guarded((el, m, params) => adminReviews(el, params))],
  [/^\/admin\/users$/, guarded((el, m, params) => adminUsers(el, params))],
  [/^\/admin\/import$/, guarded((el) => adminTransfer(el))],
];
