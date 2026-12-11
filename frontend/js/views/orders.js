// "My orders" list and a single order.

import { api } from "../api.js";
import { requireLogin } from "../session.js";
import { emptyState, esc, flash, money, moneyTag } from "../ui.js";

const STATUS_LABELS = {
  pending: "Awaiting payment",
  paid: "Paid",
  shipped: "Shipped",
  completed: "Completed",
  cancelled: "Cancelled",
};

// Progress through the happy path; cancelled orders show no progress bar
const STEPS = ["pending", "paid", "shipped", "completed"];

function statusBadge(status) {
  return `<span class="status" data-status="${esc(status)}" data-testid="order-status">${esc(STATUS_LABELS[status] ?? status)}</span>`;
}

export async function viewOrders(view) {
  if (!requireLogin()) return;
  const page = await api("/orders?limit=50");

  if (!page.items.length) {
    view.innerHTML = `<h1 class="page-title">My orders</h1>
      ${emptyState("No orders yet. Perfect time to pick something.", `<a class="btn btn-buy" href="#/">Go to catalog</a>`)}`;
    return;
  }

  view.innerHTML = `
    <h1 class="page-title">My orders</h1>
    <ul class="order-list">
      ${page.items.map((o) => `
        <li data-testid="order-row" data-order-id="${o.id}">
          <a href="#/orders/${o.id}" class="order-row" data-testid="order-link">
            <span class="order-no">№${o.id}</span>
            <span class="muted">${new Date(o.created_at).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" })}</span>
            <span class="muted">${o.items.length} item${o.items.length === 1 ? "" : "s"}</span>
            ${statusBadge(o.status)}
            <strong class="order-sum">${money(o.total)}</strong>
          </a>
        </li>`).join("")}
    </ul>`;
}

export async function viewOrder(view, id) {
  if (!requireLogin()) return;
  let o;
  try {
    o = await api(`/orders/${encodeURIComponent(id)}`);
  } catch (err) {
    if (err.status === 404) {
      view.innerHTML = emptyState("Order not found.", `<a class="btn" href="#/orders">My orders</a>`);
      return;
    }
    throw err;
  }

  const step = STEPS.indexOf(o.status);
  view.innerHTML = `
    <article class="order" data-testid="order-page" data-order-id="${o.id}">
      <header class="order-head">
        <h1>Order <span data-testid="order-id">#${o.id}</span></h1>
        ${statusBadge(o.status)}
      </header>
      ${o.status === "cancelled"
        ? `<p class="muted" data-testid="cancel-reason">${esc(o.cancel_reason ?? "Cancelled")}</p>`
        : `<ol class="progress">${STEPS.map((s, i) => `<li class="${i <= step ? "done" : ""}">${STATUS_LABELS[s]}</li>`).join("")}</ol>`}

      <div class="order-grid">
        <section class="panel">
          <h2>Items</h2>
          <ul class="order-items">
            ${o.items.map((i) => `
              <li>
                <span>${esc(i.product_name)} <span class="muted">× ${i.quantity}</span></span>
                <span>${money(i.line_total)}</span>
              </li>`).join("")}
          </ul>
          <div class="summary-total"><span>Total</span>${moneyTag(o.total, "order-total", "price price-xl")}</div>
        </section>
        <section class="panel">
          <h2>Delivery</h2>
          <p>${esc(o.contact_name)}<br>${esc(o.phone)}<br>${esc(o.shipping_address)}</p>
          ${o.status === "pending" ? `
            <p class="muted small">This order is awaiting payment. Unpaid orders are cancelled automatically after 30 minutes.</p>
            <button class="btn btn-ghost" type="button" data-testid="cancel-order">Cancel order</button>` : ""}
        </section>
      </div>
    </article>`;

  view.querySelector("[data-testid=cancel-order]")?.addEventListener("click", async () => {
    try {
      await api(`/orders/${o.id}/cancel`, { method: "POST" });
      flash(`Order #${o.id} cancelled.`, "ok");
      await viewOrder(view, id);
    } catch (err) {
      flash(err.message, "error");
    }
  });
}
