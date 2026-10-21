// Orders: list with status tabs and search, order card with status actions.

import { api } from "../api.js";
import { icon } from "../icons.js";
import { esc, flash, moneyTag, queryString } from "../ui.js";
import {
  PAGE_SIZE,
  STATUS_LABELS,
  adminHead,
  adminLayout,
  adminPager,
  confirmDialog,
  dateTime,
  pageFromParams,
  statusBadge,
} from "./common.js";

// Mirrors TRANSITIONS in backend/app/models/order.py; the API is the real gatekeeper
const NEXT = {
  pending: ["paid", "cancelled"],
  paid: ["shipped", "cancelled"],
  shipped: ["completed"],
  completed: [],
  cancelled: [],
};
const ACTION_LABELS = {
  paid: "Позначити оплаченим",
  shipped: "Позначити відправленим",
  completed: "Позначити виконаним",
  cancelled: "Скасувати замовлення",
};

export async function adminOrders(view, params) {
  const page = pageFromParams(params);
  const status = params.get("status") ?? "";
  const q = params.get("q") ?? "";
  const [result, stats] = await Promise.all([
    api(`/admin/orders?${queryString({ status, q, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE })}`),
    api("/admin/stats"),
  ]);
  const counts = stats.orders.by_status;
  const all = Object.values(counts).reduce((a, b) => a + b, 0);
  const tab = (value, label, count) => `
    <a href="#/admin/orders?${queryString({ status: value, q })}" role="tab" aria-selected="${status === value}"
      data-testid="order-tab" data-status="${value || "all"}">${label} <span class="count">${count}</span></a>`;

  view.innerHTML = adminLayout("orders", `
    ${adminHead("Замовлення")}
    <div class="tabs admin-tabs" role="tablist">
      ${tab("", "Усі", all)}
      ${Object.entries(STATUS_LABELS).map(([s, label]) => tab(s, label, counts[s] ?? 0)).join("")}
    </div>
    <form class="admin-filters" data-testid="admin-order-filters">
      <input type="hidden" name="status" value="${esc(status)}">
      <input type="search" name="q" value="${esc(q)}" placeholder="Email, ім'я, телефон або #номер" aria-label="Пошук" data-testid="admin-order-search">
      <button class="btn" type="submit">Знайти</button>
    </form>
    <p class="muted" data-testid="admin-result-count" data-total="${result.total}">Знайдено: ${result.total}</p>
    ${result.items.length ? `
      <div class="table-wrap">
        <table class="table" data-testid="admin-orders">
          <thead><tr><th>№</th><th>Клієнт</th><th>Товари</th><th>Дата</th><th>Статус</th><th class="num">Сума</th></tr></thead>
          <tbody>
            ${result.items.map((o) => `
              <tr data-testid="admin-order-row" data-order-id="${o.id}" data-status="${o.status}">
                <td><a href="#/admin/orders/${o.id}" data-testid="admin-order-link"><strong>№${o.id}</strong></a></td>
                <td>${esc(o.contact_name)}<br><span class="muted small">${esc(o.customer_email)} · ${esc(o.phone)}</span></td>
                <td class="small">${o.items.map((i) => `${esc(i.product_name)} × ${i.quantity}`).join("<br>")}</td>
                <td class="muted small">${dateTime(o.created_at)}</td>
                <td>${statusBadge(o.status)}</td>
                <td class="num">${moneyTag(o.total, "order-total")}</td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div>
      ${adminPager(result.total, page, "/admin/orders", params)}`
      : `<div class="empty" data-testid="empty-state"><p>Замовлень не знайдено.</p></div>`}`);

  view.querySelector("[data-testid=admin-order-filters]").addEventListener("submit", (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    location.hash = `#/admin/orders?${queryString(data)}`;
  });
}

export async function adminOrder(view, id) {
  let order;
  try {
    order = await api(`/admin/orders/${id}`);
  } catch (err) {
    if (err.status !== 404) throw err;
    view.innerHTML = adminLayout("orders", `<div class="empty" data-testid="empty-state"><p>Замовлення не знайдено.</p><a class="btn" href="#/admin/orders">До списку</a></div>`);
    return;
  }
  const email = order.customer_email;

  view.innerHTML = adminLayout("orders", `
    <a class="back-link" href="#/admin/orders" data-testid="back-to-orders">${icon("arrowLeft", "icon icon-xs")} Усі замовлення</a>
    ${adminHead(`Замовлення №${order.id}`, "", `Створено ${dateTime(order.created_at)}`)}
    <div class="order-grid" data-testid="admin-order" data-order-id="${order.id}" data-status="${order.status}">
      <section class="panel">
        <h2>Товари</h2>
        <div class="table-wrap">
          <table class="table">
            <thead><tr><th>Товар</th><th class="num">Ціна</th><th class="num">К-сть</th><th class="num">Сума</th></tr></thead>
            <tbody>
              ${order.items.map((i) => `
                <tr data-testid="admin-order-item">
                  <td>${esc(i.product_name)}${i.product_id ? "" : ` <span class="muted small">(товар видалено)</span>`}</td>
                  <td class="num">${moneyTag(i.unit_price, "item-price")}</td>
                  <td class="num">${i.quantity}</td>
                  <td class="num">${moneyTag(i.line_total, "item-total")}</td>
                </tr>`).join("")}
            </tbody>
            <tfoot><tr><th colspan="3">Разом</th><th class="num">${moneyTag(order.total, "order-total")}</th></tr></tfoot>
          </table>
        </div>
      </section>

      <aside class="order-side">
        <section class="panel">
          <header class="panel-head"><h2>Статус</h2>${statusBadge(order.status)}</header>
          ${NEXT[order.status].length ? `
            <div class="status-actions">
              ${NEXT[order.status].map((s) => `
                <button class="btn ${s === "cancelled" ? "btn-danger" : "btn-buy"}" type="button" data-to="${s}" data-testid="order-action-${s}">${ACTION_LABELS[s]}</button>`).join("")}
            </div>
            <p class="muted small">Клієнт отримає лист про зміну статусу.${order.status === "pending" ? " Неоплачені замовлення скасовуються автоматично." : ""}</p>`
            : `<p class="muted">Замовлення закрите.${order.cancel_reason ? ` Причина: ${esc(order.cancel_reason)}.` : ""}</p>`}
        </section>
        <section class="panel">
          <h2>Покупець</h2>
          <dl class="facts">
            <dt>Ім'я</dt><dd data-testid="admin-order-name">${esc(order.contact_name)}</dd>
            <dt>Телефон</dt><dd><a href="tel:${esc(order.phone)}">${esc(order.phone)}</a></dd>
            <dt>Email</dt><dd data-testid="admin-order-email">${email ? `<a href="mailto:${esc(email)}">${esc(email)}</a>` : "—"}</dd>
            <dt>Доставка</dt><dd>${esc(order.shipping_address)}</dd>
          </dl>
        </section>
      </aside>
    </div>`);

  view.querySelectorAll("[data-to]").forEach((button) => button.addEventListener("click", async () => {
    const to = button.dataset.to;
    if (to === "cancelled" && !(await confirmDialog("Скасувати замовлення? Товари повернуться на склад.", { ok: "Скасувати замовлення" }))) return;
    try {
      await api(`/orders/${order.id}/status`, { method: "PATCH", body: { status: to } });
      flash(`Статус: ${STATUS_LABELS[to]}.`, "ok");
      window.dispatchEvent(new Event("app:rerender"));
    } catch (err) {
      flash(err.message, "error");
    }
  }));
}
