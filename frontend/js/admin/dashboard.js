// Admin dashboard: key numbers, revenue for the last 14 days, what needs attention.

import { api } from "../api.js";
import { icon } from "../icons.js";
import { esc, money, moneyTag } from "../ui.js";
import { adminHead, adminLayout, dateTime, statusBadge } from "./common.js";

// "₴974.2K" instead of "₴974,249": big numbers must fit a tile; the exact sum is in the tooltip
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const compactMoney = (value) => (Number(value) >= 100000 ? `₴${compact.format(Number(value))}` : money(value));

function kpi(testid, label, value, note = "", href = "") {
  const tag = href ? "a" : "div";
  return `
    <${tag} class="kpi" data-testid="${testid}" ${href ? `href="${href}"` : ""}>
      <span class="kpi-label">${label}</span>
      <strong class="kpi-value">${value}</strong>
      ${note ? `<span class="kpi-note">${note}</span>` : ""}
    </${tag}>`;
}

function revenueChart(days) {
  const max = Math.max(...days.map((d) => Number(d.revenue)), 1);
  const short = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", { day: "numeric", month: "short" });
  return `
    <div class="bars" role="img" aria-label="Revenue for 14 days" data-testid="revenue-chart">
      ${days.map((d) => {
        const height = Math.round((Number(d.revenue) / max) * 100);
        const title = `${short(d.day)}: ${money(d.revenue)}, orders: ${d.orders}`;
        return `
          <div class="bar" title="${esc(title)}" data-testid="revenue-day" data-day="${d.day}" data-amount="${d.revenue}" data-orders="${d.orders}">
            <span class="bar-fill" style="height: ${Number(d.revenue) ? Math.max(height, 3) : 0}%"></span>
            <span class="bar-label">${new Date(`${d.day}T12:00:00`).getDate()}</span>
          </div>`;
      }).join("")}
    </div>`;
}

export async function adminDashboard(view) {
  const s = await api("/admin/stats");
  const o = s.orders;
  const toProcess = o.by_status.pending + o.by_status.paid;

  view.innerHTML = adminLayout("", `
    ${adminHead("Overview", `
      <a class="btn btn-buy" href="#/admin/products/new" data-testid="dashboard-new-product">${icon("plus")} Add product</a>`)}

    <section class="kpis">
      ${kpi("kpi-revenue", "Revenue, 30 days", `<span title="${esc(money(o.revenue_30d))}" data-amount="${esc(o.revenue_30d)}">${compactMoney(o.revenue_30d)}</span>`, "paid, shipped and completed")}
      ${kpi("kpi-orders-today", "Orders today", o.today)}
      ${kpi("kpi-to-process", "Need attention", toProcess,
        `${o.by_status.pending} awaiting payment, ${o.by_status.paid} to ship`, "#/admin/orders?status=paid")}
      ${kpi("kpi-customers", "Customers", s.customers.total, `+${s.customers.new_7d} this week`, "#/admin/users")}
      ${kpi("kpi-products", "Products on sale", s.products.active,
        s.products.hidden ? `${s.products.hidden} hidden` : "", "#/admin/products")}
      ${kpi("kpi-stock", "Running low", s.products.out_of_stock + s.products.low_stock,
        `${s.products.out_of_stock} out, ${s.products.low_stock} low`, "#/admin/products?stock=low")}
    </section>

    <div class="admin-grid">
      <section class="panel">
        <h2>Revenue for 14 days</h2>
        ${revenueChart(o.by_day)}
        ${o.by_day.some((d) => Number(d.revenue)) ? "" : `<p class="chart-empty" data-testid="chart-empty">No paid orders in this period yet. Bars appear as soon as an order is marked paid.</p>`}
      </section>

      <section class="panel">
        <header class="panel-head"><h2>Running low</h2><a href="#/admin/products?stock=low">All</a></header>
        ${s.low_stock_items.length ? `
          <ul class="mini-list" data-testid="low-stock-list">
            ${s.low_stock_items.map((p) => `
              <li data-testid="low-stock-item" data-slug="${esc(p.slug)}">
                <a href="#/admin/products/${esc(p.slug)}">${esc(p.name)}</a>
                <span class="stock-pill" data-level="${p.stock === 0 ? "out" : "low"}">${p.stock === 0 ? "out" : `${p.stock} left`}</span>
              </li>`).join("")}
          </ul>` : `<p class="muted">Everything is well stocked.</p>`}
      </section>
    </div>

    <section class="panel">
      <header class="panel-head"><h2>Latest orders</h2><a href="#/admin/orders">All orders</a></header>
      ${s.recent_orders.length ? `
        <div class="table-wrap">
          <table class="table" data-testid="recent-orders">
            <thead><tr><th>#</th><th>Customer</th><th>Date</th><th>Status</th><th class="num">Total</th></tr></thead>
            <tbody>
              ${s.recent_orders.map((r) => `
                <tr data-testid="recent-order" data-order-id="${r.id}">
                  <td><a href="#/admin/orders/${r.id}">№${r.id}</a></td>
                  <td>${esc(r.contact_name)}<br><span class="muted small">${esc(r.customer_email)}</span></td>
                  <td class="muted">${dateTime(r.created_at)}</td>
                  <td>${statusBadge(r.status)}</td>
                  <td class="num">${moneyTag(r.total, "order-total")}</td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>` : `<p class="muted">No orders yet.</p>`}
    </section>`);
}
