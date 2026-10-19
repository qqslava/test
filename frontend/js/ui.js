// Small rendering helpers shared by all views.

import { icon } from "./icons.js";

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

const moneyFormat = new Intl.NumberFormat("uk-UA", { style: "currency", currency: "UAH", maximumFractionDigits: 0 });
// The API sends money as decimal strings ("1499.99") — never as floats
export const money = (value) => moneyFormat.format(Number(value));

// Raw amount next to the formatted one, so tests don't depend on locale formatting
export const moneyTag = (value, testid, cls = "") =>
  `<span class="${cls}" data-testid="${testid}" data-amount="${esc(value)}">${money(value)}</span>`;

// "16 ГБ", "120 Гц", but 15.6" — inches stick to the number
export function withUnit(value, unit) {
  if (!unit || !/^-?[\d.]+$/.test(String(value))) return String(value);
  return unit === '"' ? `${value}"` : `${value} ${unit}`;
}

export function queryString(params) {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (Array.isArray(value)) value.forEach((v) => qs.append(key, v));
    else if (value !== "" && value !== null && value !== undefined && value !== false) qs.set(key, value);
  }
  return qs.toString();
}

export function flash(message, kind = "info") {
  const box = document.querySelector("[data-testid=flash]");
  box.textContent = message;
  box.dataset.kind = kind;
  box.hidden = false;
  clearTimeout(flash.timer);
  if (kind !== "error") flash.timer = setTimeout(() => { box.hidden = true; }, 4000);
}

export function clearFlash() {
  document.querySelector("[data-testid=flash]").hidden = true;
}

export function stars(rating, count, { compact = false } = {}) {
  const value = Number(rating);
  const full = Math.round(value);
  const icons = Array.from({ length: 5 }, (_, i) =>
    `<span class="star ${i < full ? "on" : ""}">${icon("star", "icon star-icon")}</span>`).join("");
  const label = count ? `${value.toFixed(1)} з 5, відгуків: ${count}` : "Ще немає відгуків";
  return `
    <span class="stars" title="${label}" aria-label="${label}" data-testid="rating" data-rating="${esc(rating)}">
      <span class="star-row">${icons}</span>
      ${compact ? `<span class="review-count">${count || ""}</span>` : `<span class="review-count">${count ? `${count} відгук${plural(count, "", "и", "ів")}` : "немає відгуків"}</span>`}
    </span>`;
}

export function plural(n, one, few, many) {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few;
  return many;
}

export function stockGauge(stock) {
  // Five segments; each stands for roughly 2 units, so 10+ reads as "full"
  const lit = Math.min(5, Math.ceil(stock / 2));
  const level = stock === 0 ? "out" : stock <= 3 ? "low" : "ok";
  const label = stock === 0 ? "Немає в наявності" : stock <= 3 ? `Залишилось ${stock} шт.` : "В наявності";
  const segments = Array.from({ length: 5 }, (_, i) => `<i class="${i < lit ? "on" : ""}"></i>`).join("");
  return `
    <span class="stock" data-level="${level}" data-testid="product-stock" data-stock="${stock}">
      <span class="gauge" aria-hidden="true">${segments}</span>${label}
    </span>`;
}

export function productImage(product, cls = "card-img") {
  const url = product.images?.[0]?.url;
  return url
    ? `<img class="${cls}" src="${esc(url)}" alt="${esc(product.name)}" loading="lazy">`
    : `<div class="${cls} img-empty" aria-hidden="true">${icon("box", "icon icon-xl")}</div>`;
}

export function productCard(p) {
  const sale = p.discount_percent ? `<span class="badge badge-sale">−${p.discount_percent}%</span>` : "";
  return `
    <article class="card" data-testid="product-card" data-slug="${esc(p.slug)}">
      <a class="card-media" data-testid="product-image-link" href="#/product/${esc(p.slug)}" tabindex="-1" aria-hidden="true">
        ${productImage(p)}${sale}
      </a>
      <div class="card-body">
        <a class="card-title" data-testid="product-name" href="#/product/${esc(p.slug)}">${esc(p.name)}</a>
        ${stars(p.rating_avg, p.rating_count, { compact: true })}
        <div class="card-foot">
          <div class="price-stack">
            ${p.old_price ? `<s class="old-price">${money(p.old_price)}</s>` : ""}
            ${moneyTag(p.price, "product-price", p.old_price ? "price price-sale" : "price")}
          </div>
          <button class="btn-icon btn-buy" type="button" data-testid="add-to-cart" data-product-id="${p.id}"
            ${p.stock === 0 ? "disabled" : ""} aria-label="Додати «${esc(p.name)}» в кошик">
            ${icon("cart")}
          </button>
        </div>
        ${stockGauge(p.stock)}
      </div>
    </article>`;
}

export function breadcrumbs(items) {
  // items: [{name, href}] — the last one is the current page and isn't a link
  const parts = items.map((item, i) =>
    i === items.length - 1
      ? `<span aria-current="page" data-testid="crumb-current">${esc(item.name)}</span>`
      : `<a href="${item.href}" data-testid="crumb">${esc(item.name)}</a>`);
  return `<nav class="crumbs" aria-label="Навігація" data-testid="breadcrumbs">
    <a href="#/" aria-label="Головна" data-testid="crumb-home">Головна</a>${parts.map((p) => `<span class="sep">/</span>${p}`).join("")}
  </nav>`;
}

export function emptyState(text, action = "") {
  return `<div class="empty" data-testid="empty-state">
    ${icon("search", "icon icon-xl")}<p data-testid="empty-text">${text}</p>${action ? `<div class="empty-actions" data-testid="empty-actions">${action}</div>` : ""}
  </div>`;
}
