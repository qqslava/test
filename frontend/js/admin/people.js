// Review moderation and customers.

import { api } from "../api.js";
import { icon } from "../icons.js";
import { session } from "../session.js";
import { esc, flash, queryString, stars } from "../ui.js";
import {
  PAGE_SIZE,
  adminHead,
  adminLayout,
  adminPager,
  bindFilterForm,
  confirmDialog,
  dateTime,
  pageFromParams,
} from "./common.js";

const rerender = () => window.dispatchEvent(new Event("app:rerender"));

// ---------- Reviews ----------

export async function adminReviews(view, params) {
  const page = pageFromParams(params);
  const q = params.get("q") ?? "";
  const rating = params.get("rating") ?? "";
  const result = await api(`/admin/reviews?${queryString({ q, rating, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE })}`);

  view.innerHTML = adminLayout("reviews", `
    ${adminHead("Відгуки", "", "Спам, образи й рекламу видаляйте — рейтинг товару перерахується сам.")}
    <form class="admin-filters" data-testid="admin-review-filters">
      <input type="search" name="q" value="${esc(q)}" placeholder="Текст, товар або автор" aria-label="Пошук" data-testid="admin-review-search">
      <select name="rating" aria-label="Оцінка" data-testid="admin-filter-rating">
        <option value="">Будь-яка оцінка</option>
        ${[5, 4, 3, 2, 1].map((n) => `<option value="${n}" ${String(n) === rating ? "selected" : ""}>${"★".repeat(n)}</option>`).join("")}
      </select>
      <button class="btn" type="submit">Знайти</button>
    </form>
    <p class="muted" data-testid="admin-result-count" data-total="${result.total}">Знайдено: ${result.total}</p>
    ${result.items.length ? `
      <ul class="moderation" data-testid="admin-reviews">
        ${result.items.map((r) => `
          <li class="panel moderation-item" data-testid="admin-review" data-id="${r.id}" data-rating="${r.rating}">
            <header>
              ${stars(r.rating, 0, { compact: true })}
              <a href="#/product/${esc(r.product.slug)}?tab=reviews" target="_blank" rel="noopener"><strong>${esc(r.product.name)}</strong></a>
              <span class="muted small">${esc(r.user.full_name ?? "")} ${esc(r.user.email)} · ${dateTime(r.created_at)}</span>
              <button class="btn btn-small btn-danger-outline" type="button" data-delete="${r.id}" data-testid="admin-review-delete">${icon("trash", "icon icon-xs")} Видалити</button>
            </header>
            ${r.text ? `<p>${esc(r.text)}</p>` : `<p class="muted">Без тексту, лише оцінка.</p>`}
          </li>`).join("")}
      </ul>
      ${adminPager(result.total, page, "/admin/reviews", params)}`
      : `<div class="empty" data-testid="empty-state"><p>Відгуків не знайдено.</p></div>`}`);

  bindFilterForm(view.querySelector("[data-testid=admin-review-filters]"), "/admin/reviews");
  view.querySelectorAll("[data-delete]").forEach((b) => b.addEventListener("click", async () => {
    if (!(await confirmDialog("Видалити відгук? Його не можна буде відновити."))) return;
    try {
      await api(`/reviews/${b.dataset.delete}`, { method: "DELETE" });
      flash("Відгук видалено.", "ok");
      rerender();
    } catch (err) {
      flash(err.message, "error");
    }
  }));
}

// ---------- Customers ----------

export async function adminUsers(view, params) {
  const page = pageFromParams(params);
  const q = params.get("q") ?? "";
  const role = params.get("role") ?? "";
  const result = await api(`/admin/users?${queryString({ q, role, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE })}`);
  const me = session.me?.id;

  view.innerHTML = adminLayout("users", `
    ${adminHead("Клієнти", "", "Заблокований користувач одразу втрачає доступ до акаунта. Адміністратори бачать цю панель.")}
    <form class="admin-filters" data-testid="admin-user-filters">
      <input type="search" name="q" value="${esc(q)}" placeholder="Email або ім'я" aria-label="Пошук" data-testid="admin-user-search">
      <select name="role" aria-label="Роль" data-testid="admin-filter-role">
        <option value="">Усі ролі</option>
        <option value="customer" ${role === "customer" ? "selected" : ""}>Покупці</option>
        <option value="admin" ${role === "admin" ? "selected" : ""}>Адміністратори</option>
      </select>
      <button class="btn" type="submit">Знайти</button>
    </form>
    <p class="muted" data-testid="admin-result-count" data-total="${result.total}">Знайдено: ${result.total}</p>
    ${result.items.length ? `
      <div class="table-wrap">
        <table class="table" data-testid="admin-users">
          <thead><tr><th>Користувач</th><th>Роль</th><th>Статус</th><th class="num">Замовлень</th><th>Реєстрація</th><th></th></tr></thead>
          <tbody>
            ${result.items.map((u) => `
              <tr data-testid="admin-user-row" data-id="${u.id}" data-email="${esc(u.email)}" data-role="${u.role}" data-active="${u.is_active}">
                <td><strong>${esc(u.full_name ?? "—")}</strong><br><span class="muted small">${esc(u.email)}</span></td>
                <td><span class="pill ${u.role === "admin" ? "pill-ink" : ""}">${u.role === "admin" ? "адмін" : "покупець"}</span></td>
                <td><span class="pill ${u.is_active ? "pill-ok" : "pill-bad"}">${u.is_active ? "активний" : "заблокований"}</span></td>
                <td class="num">${u.orders_count ? `<a href="#/admin/orders?q=${encodeURIComponent(u.email)}">${u.orders_count}</a>` : 0}</td>
                <td class="muted small">${dateTime(u.created_at)}</td>
                <td class="row-actions">
                  ${u.id === me ? `<span class="muted small">це ви</span>` : `
                    <button class="btn btn-small btn-ghost" type="button" data-change='${JSON.stringify({ role: u.role === "admin" ? "customer" : "admin" })}' data-testid="user-toggle-role">
                      ${u.role === "admin" ? "Зробити покупцем" : "Зробити адміном"}</button>
                    <button class="btn btn-small ${u.is_active ? "btn-danger-outline" : "btn-ghost"}" type="button" data-change='${JSON.stringify({ is_active: !u.is_active })}' data-testid="user-toggle-active">
                      ${u.is_active ? "Заблокувати" : "Розблокувати"}</button>`}
                </td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div>
      ${adminPager(result.total, page, "/admin/users", params)}`
      : `<div class="empty" data-testid="empty-state"><p>Нікого не знайдено.</p></div>`}`);

  bindFilterForm(view.querySelector("[data-testid=admin-user-filters]"), "/admin/users");
  view.querySelectorAll("[data-change]").forEach((b) => b.addEventListener("click", async () => {
    const change = JSON.parse(b.dataset.change);
    const email = b.closest("tr").dataset.email;
    const question = "role" in change
      ? (change.role === "admin" ? `Дати ${email} права адміністратора? Він зможе змінювати все в магазині.` : `Забрати в ${email} права адміністратора?`)
      : (change.is_active ? `Розблокувати ${email}?` : `Заблокувати ${email}? Він не зможе увійти й оформити замовлення.`);
    const danger = change.role === "admin" || change.is_active === false;
    if (!(await confirmDialog(question, { ok: "Так", danger }))) return;
    try {
      await api(`/admin/users/${b.closest("tr").dataset.id}`, { method: "PATCH", body: change });
      flash("Збережено.", "ok");
      rerender();
    } catch (err) {
      flash(err.message, "error");
    }
  }));
}
