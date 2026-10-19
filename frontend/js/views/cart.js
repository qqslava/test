// Cart and checkout.

import { api } from "../api.js";
import { icon } from "../icons.js";
import { refreshCartCount, requireLogin, session } from "../session.js";
import { emptyState, esc, flash, money, moneyTag, productImage } from "../ui.js";

const ISSUE_TEXT = {
  unavailable: "Товар більше не продається — приберіть його з кошика.",
  insufficient_stock: "Стільки немає на складі — зменшіть кількість.",
};

export async function viewCart(view) {
  if (!requireLogin()) return;
  const cart = await api("/cart");

  if (!cart.items.length) {
    view.innerHTML = `<h1 class="page-title">Кошик</h1>
      ${emptyState("Кошик порожній. Додайте щось із каталогу — він на вас чекає.", `<a class="btn btn-buy" href="#/">До каталогу</a>`)}`;
    return;
  }

  const lines = cart.items.map((line) => {
    const p = line.product;
    const max = p ? Math.max(p.stock, line.quantity) : line.quantity;
    return `
      <li class="cart-line" data-testid="cart-line" data-product-id="${line.product_id}">
        ${p ? `<a href="#/product/${esc(p.slug)}" class="cart-thumb" data-testid="cart-line-image">${productImage({ name: p.name, images: p.image_url ? [{ url: p.image_url }] : [] }, "thumb")}</a>`
          : `<div class="cart-thumb">${icon("box", "icon icon-xl")}</div>`}
        <div class="cart-line-info">
          ${p ? `<a href="#/product/${esc(p.slug)}" class="cart-line-name" data-testid="cart-line-name">${esc(p.name)}</a>` : `<span class="cart-line-name">Товар видалено</span>`}
          <span class="muted">${p ? `${money(p.price)} / шт.` : ""}</span>
          ${line.issue ? `<span class="issue" data-testid="line-issue">${ISSUE_TEXT[line.issue]}</span>` : ""}
        </div>
        <input class="qty" type="number" min="1" max="${max}" value="${line.quantity}"
          aria-label="Кількість" data-testid="line-qty" ${p ? "" : "disabled"}>
        ${moneyTag(line.line_total, "line-total", "line-total")}
        <button class="btn-icon btn-ghost" type="button" data-testid="line-remove" aria-label="Прибрати з кошика">${icon("close")}</button>
      </li>`;
  }).join("");

  view.innerHTML = `
    <h1 class="page-title">Кошик</h1>
    <div class="checkout">
      <ul class="cart-lines">${lines}</ul>

      <aside class="summary">
        <div class="summary-total">
          <span>Разом</span>
          ${moneyTag(cart.total, "cart-total", "price price-xl")}
        </div>
        <form class="form" data-testid="checkout">
          <h2>Доставка</h2>
          <label>Отримувач
            <input name="contact_name" autocomplete="name" required value="${esc(session.me?.full_name ?? "")}" data-testid="checkout-name">
          </label>
          <label>Телефон <span class="hint">+380XXXXXXXXX</span>
            <input name="phone" type="tel" autocomplete="tel" required pattern="\\+380\\d{9}" placeholder="+380" data-testid="checkout-phone">
          </label>
          <label>Місто і відділення Нової Пошти
            <input name="shipping_address" required minlength="5" data-testid="checkout-address">
          </label>
          <button class="btn btn-buy btn-lg btn-block" type="submit" data-testid="checkout-submit" ${cart.can_checkout ? "" : "disabled"}>
            Оформити замовлення
          </button>
          ${cart.can_checkout ? "" : `<p class="issue" data-testid="checkout-blocked">Виправте позиції з позначками, щоб оформити замовлення.</p>`}
          <p class="muted small">Оплата після підтвердження. Неоплачені замовлення скасовуються через 30 хвилин.</p>
        </form>
      </aside>
    </div>`;

  view.querySelectorAll("[data-testid=cart-line]").forEach((row) => {
    const productId = row.dataset.productId;
    row.querySelector("[data-testid=line-qty]").addEventListener("change", async (e) => {
      try {
        await api(`/cart/items/${productId}`, { method: "PUT", body: { quantity: Number(e.target.value) } });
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
    if (!form.reportValidity()) return;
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
