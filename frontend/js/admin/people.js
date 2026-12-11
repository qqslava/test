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
    ${adminHead("Reviews", "", "Delete spam, insults and ads — the product rating recalculates itself.")}
    <form class="admin-filters" data-testid="admin-review-filters">
      <input type="search" name="q" value="${esc(q)}" placeholder="Text, product or author" aria-label="Search" data-testid="admin-review-search">
      <select name="rating" aria-label="Rating" data-testid="admin-filter-rating">
        <option value="">Any rating</option>
        ${[5, 4, 3, 2, 1].map((n) => `<option value="${n}" ${String(n) === rating ? "selected" : ""}>${"★".repeat(n)}</option>`).join("")}
      </select>
      <button class="btn" type="submit">Search</button>
    </form>
    <p class="muted" data-testid="admin-result-count" data-total="${result.total}">Found: ${result.total}</p>
    ${result.items.length ? `
      <ul class="moderation" data-testid="admin-reviews">
        ${result.items.map((r) => `
          <li class="panel moderation-item" data-testid="admin-review" data-id="${r.id}" data-rating="${r.rating}">
            <header>
              ${stars(r.rating, 0, { compact: true })}
              <a href="#/product/${esc(r.product.slug)}?tab=reviews" target="_blank" rel="noopener"><strong>${esc(r.product.name)}</strong></a>
              <span class="muted small">${esc(r.user.full_name ?? "")} ${esc(r.user.email)} · ${dateTime(r.created_at)}</span>
              <button class="btn btn-small btn-danger-outline" type="button" data-delete="${r.id}" data-testid="admin-review-delete">${icon("trash", "icon icon-xs")} Delete</button>
            </header>
            ${r.text ? `<p>${esc(r.text)}</p>` : `<p class="muted">No text, rating only.</p>`}
          </li>`).join("")}
      </ul>
      ${adminPager(result.total, page, "/admin/reviews", params)}`
      : `<div class="empty" data-testid="empty-state"><p>No reviews found.</p></div>`}`);

  bindFilterForm(view.querySelector("[data-testid=admin-review-filters]"), "/admin/reviews");
  view.querySelectorAll("[data-delete]").forEach((b) => b.addEventListener("click", async () => {
    if (!(await confirmDialog("Delete this review? It can't be restored."))) return;
    try {
      await api(`/reviews/${b.dataset.delete}`, { method: "DELETE" });
      flash("Review deleted.", "ok");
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
    ${adminHead("Customers", "", "A blocked user loses access to their account immediately. Admins can see this panel.")}
    <form class="admin-filters" data-testid="admin-user-filters">
      <input type="search" name="q" value="${esc(q)}" placeholder="Email or name" aria-label="Search" data-testid="admin-user-search">
      <select name="role" aria-label="Role" data-testid="admin-filter-role">
        <option value="">All roles</option>
        <option value="customer" ${role === "customer" ? "selected" : ""}>Customers</option>
        <option value="admin" ${role === "admin" ? "selected" : ""}>Admins</option>
      </select>
      <button class="btn" type="submit">Search</button>
    </form>
    <p class="muted" data-testid="admin-result-count" data-total="${result.total}">Found: ${result.total}</p>
    ${result.items.length ? `
      <div class="table-wrap">
        <table class="table" data-testid="admin-users">
          <thead><tr><th>User</th><th>Role</th><th>Status</th><th class="num">Orders</th><th>Signed up</th><th></th></tr></thead>
          <tbody>
            ${result.items.map((u) => `
              <tr data-testid="admin-user-row" data-id="${u.id}" data-email="${esc(u.email)}" data-role="${u.role}" data-active="${u.is_active}">
                <td><strong>${esc(u.full_name ?? "—")}</strong><br><span class="muted small">${esc(u.email)}</span></td>
                <td><span class="pill ${u.role === "admin" ? "pill-ink" : ""}">${u.role === "admin" ? "admin" : "customer"}</span></td>
                <td><span class="pill ${u.is_active ? "pill-ok" : "pill-bad"}">${u.is_active ? "active" : "blocked"}</span></td>
                <td class="num">${u.orders_count ? `<a href="#/admin/orders?q=${encodeURIComponent(u.email)}">${u.orders_count}</a>` : 0}</td>
                <td class="muted small">${dateTime(u.created_at)}</td>
                <td class="row-actions">
                  ${u.id === me ? `<span class="muted small">that's you</span>` : `
                    <button class="btn btn-small btn-ghost" type="button" data-change='${JSON.stringify({ role: u.role === "admin" ? "customer" : "admin" })}' data-testid="user-toggle-role">
                      ${u.role === "admin" ? "Make customer" : "Make admin"}</button>
                    <button class="btn btn-small ${u.is_active ? "btn-danger-outline" : "btn-ghost"}" type="button" data-change='${JSON.stringify({ is_active: !u.is_active })}' data-testid="user-toggle-active">
                      ${u.is_active ? "Block" : "Unblock"}</button>`}
                </td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div>
      ${adminPager(result.total, page, "/admin/users", params)}`
      : `<div class="empty" data-testid="empty-state"><p>Nobody found.</p></div>`}`);

  bindFilterForm(view.querySelector("[data-testid=admin-user-filters]"), "/admin/users");
  view.querySelectorAll("[data-change]").forEach((b) => b.addEventListener("click", async () => {
    const change = JSON.parse(b.dataset.change);
    const email = b.closest("tr").dataset.email;
    const question = "role" in change
      ? (change.role === "admin" ? `Give ${email} admin rights? They'll be able to change everything in the shop.` : `Take admin rights away from ${email}?`)
      : (change.is_active ? `Unblock ${email}?` : `Block ${email}? They won't be able to log in or place orders.`);
    const danger = change.role === "admin" || change.is_active === false;
    if (!(await confirmDialog(question, { ok: "Yes", danger }))) return;
    try {
      await api(`/admin/users/${b.closest("tr").dataset.id}`, { method: "PATCH", body: change });
      flash("Saved.", "ok");
      rerender();
    } catch (err) {
      flash(err.message, "error");
    }
  }));
}
