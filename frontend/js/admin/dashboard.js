// Admin dashboard: key numbers, revenue for the last 14 days, what needs attention.

import { api } from "../api.js";
import { icon } from "../icons.js";
import { esc, money, moneyTag, plural } from "../ui.js";
import { adminHead, adminLayout, dateTime, statusBadge } from "./common.js";

// "974 тис. грн" instead of "974 249 грн": big numbers must fit a tile; the exact sum is in the tooltip
const compact = new Intl.NumberFormat("uk-UA", { notation: "compact", maximumFractionDigits: 1 });
const compactMoney = (value) => (Number(value) >= 100000 ? `${compact.format(Number(value))} грн` : money(value));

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
  const short = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString("uk-UA", { day: "numeric", month: "short" });
  return `
    <div class="bars" role="img" aria-label="Виручка за 14 днів" data-testid="revenue-chart">
      ${days.map((d) => {
        const height = Math.round((Number(d.revenue) / max) * 100);
        const title = `${short(d.day)}: ${money(d.revenue)}, замовлень: ${d.orders}`;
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
    ${adminHead("Огляд", `
      <a class="btn btn-buy" href="#/admin/products/new" data-testid="dashboard-new-product">${icon("plus")} Додати товар</a>`)}

    <section class="kpis">
      ${kpi("kpi-revenue", "Виручка за 30 днів", `<span title="${esc(money(o.revenue_30d))}" data-amount="${esc(o.revenue_30d)}">${compactMoney(o.revenue_30d)}</span>`, "оплачені, відправлені й виконані")}
      ${kpi("kpi-orders-today", "Замовлень сьогодні", o.today)}
      ${kpi("kpi-to-process", "Потребують уваги", toProcess,
        `${o.by_status.pending} очікують оплати, ${o.by_status.paid} — відправки`, "#/admin/orders?status=paid")}
      ${kpi("kpi-customers", "Клієнтів", s.customers.total, `+${s.customers.new_7d} за тиждень`, "#/admin/users")}
      ${kpi("kpi-products", "Товарів у продажу", s.products.active,
        s.products.hidden ? `${s.products.hidden} прихован${plural(s.products.hidden, "ий", "і", "их")}` : "", "#/admin/products")}
      ${kpi("kpi-stock", "Закінчуються", s.products.out_of_stock + s.products.low_stock,
        `${s.products.out_of_stock} немає, ${s.products.low_stock} мало`, "#/admin/products?stock=low")}
    </section>

    <div class="admin-grid">
      <section class="panel">
        <h2>Виручка за 14 днів</h2>
        ${revenueChart(o.by_day)}
        ${o.by_day.some((d) => Number(d.revenue)) ? "" : `<p class="chart-empty" data-testid="chart-empty">Оплачених замовлень за цей час ще не було. Стовпчики з'являться, щойно замовлення позначать оплаченим.</p>`}
      </section>

      <section class="panel">
        <header class="panel-head"><h2>Закінчуються</h2><a href="#/admin/products?stock=low">Усі</a></header>
        ${s.low_stock_items.length ? `
          <ul class="mini-list" data-testid="low-stock-list">
            ${s.low_stock_items.map((p) => `
              <li data-testid="low-stock-item" data-slug="${esc(p.slug)}">
                <a href="#/admin/products/${esc(p.slug)}">${esc(p.name)}</a>
                <span class="stock-pill" data-level="${p.stock === 0 ? "out" : "low"}">${p.stock === 0 ? "немає" : `${p.stock} шт.`}</span>
              </li>`).join("")}
          </ul>` : `<p class="muted">Усього вистачає.</p>`}
      </section>
    </div>

    <section class="panel">
      <header class="panel-head"><h2>Останні замовлення</h2><a href="#/admin/orders">Усі замовлення</a></header>
      ${s.recent_orders.length ? `
        <div class="table-wrap">
          <table class="table" data-testid="recent-orders">
            <thead><tr><th>№</th><th>Клієнт</th><th>Дата</th><th>Статус</th><th class="num">Сума</th></tr></thead>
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
        </div>` : `<p class="muted">Замовлень ще не було.</p>`}
    </section>`);
}
