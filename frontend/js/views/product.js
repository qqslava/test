// Product page: gallery, price block, characteristics and reviews.

import { api } from "../api.js";
import { icon } from "../icons.js";
import { addToCart, getCatalogMeta, session } from "../session.js";
import { breadcrumbs, emptyState, esc, flash, money, moneyTag, stars, stockGauge, withUnit } from "../ui.js";

// Rows ordered by Attribute.position. JSONB doesn't keep key order, so always sort
// before cutting: `limit` takes the most important characteristics
function specRows(product, attributes, limit = Infinity) {
  return [...Object.entries(product.specs)]
    .map(([code, value]) => ({ attr: attributes.get(code), code, value }))
    .sort((a, b) => (a.attr?.position ?? 999) - (b.attr?.position ?? 999))
    .slice(0, limit)
    .map(({ attr, code, value }) => {
      const shown = value === true ? "Так" : value === false ? "Ні" : withUnit(value, attr?.unit);
      return `<tr data-testid="spec-row" data-code="${esc(code)}"><th>${esc(attr?.name ?? code)}</th><td>${esc(shown)}</td></tr>`;
    }).join("");
}

// Plain-text description: a blank line starts a new paragraph, a newline is a line break
function paragraphs(text) {
  return String(text ?? "").trim().split(/\n\s*\n/).filter(Boolean)
    .map((part) => `<p>${esc(part.trim()).replace(/\n/g, "<br>")}</p>`).join("");
}

function reviewItem(r) {
  return `
    <li class="review" data-testid="review" data-review-id="${r.id}" data-rating="${r.rating}" data-mine="${r.is_mine}">
      <header>
        <strong>${esc(r.author)}</strong>
        ${stars(r.rating, 0, { compact: true })}
        <time datetime="${esc(r.created_at)}">${new Date(r.created_at).toLocaleDateString("uk-UA")}</time>
      </header>
      ${r.text ? `<p>${esc(r.text)}</p>` : ""}
    </li>`;
}

async function renderReviews(panel, product) {
  const page = await api(`/products/${encodeURIComponent(product.slug)}/reviews?limit=50`);
  const mine = page.items.find((r) => r.is_mine);

  // Keep the rest of the page in sync with the new rating (tab label, stars by the title)
  const wrap = panel.closest(".tabs-wrap");
  const tab = wrap?.querySelector("[data-testid=tab-reviews]");
  if (tab) tab.textContent = `Відгуки (${product.rating_count})`;
  const ratingLink = wrap?.previousElementSibling?.querySelector(".rating-link");
  if (ratingLink) ratingLink.innerHTML = stars(product.rating_avg, product.rating_count);

  const form = session.me ? `
    <form class="review-form" data-testid="review-form">
      <h3>${mine ? "Ваш відгук" : "Залишити відгук"}</h3>
      <fieldset class="rate" aria-label="Оцінка">
        ${[5, 4, 3, 2, 1].map((n) => `
          <input type="radio" id="rate-${n}" name="rating" value="${n}" data-testid="review-rating" data-value="${n}" ${mine?.rating === n ? "checked" : ""} required>
          <label for="rate-${n}" title="${n}">${icon("star", "icon star-icon")}</label>`).join("")}
      </fieldset>
      <textarea name="text" rows="3" maxlength="2000" placeholder="Що сподобалось, а що ні?" data-testid="review-text">${esc(mine?.text ?? "")}</textarea>
      <div class="form-row">
        <button class="btn btn-buy" type="submit" data-testid="review-submit">${mine ? "Оновити відгук" : "Опублікувати"}</button>
        ${mine ? `<button class="btn btn-ghost" type="button" data-testid="review-delete">Видалити</button>` : ""}
      </div>
    </form>`
    : `<p class="muted"><a href="#/login?next=${encodeURIComponent(location.hash)}" data-testid="review-login-link">Увійдіть</a>, щоб залишити відгук.</p>`;

  panel.innerHTML = `
    <div class="reviews">
      ${product.rating_count ? `<div class="reviews-summary" data-testid="reviews-summary" data-rating="${esc(product.rating_avg)}" data-count="${product.rating_count}">
        <span class="big-rating">${Number(product.rating_avg).toFixed(1)}</span>
        ${stars(product.rating_avg, product.rating_count)}
      </div>` : ""}
      ${form}
      ${page.items.length
        ? `<ul class="review-list">${page.items.map(reviewItem).join("")}</ul>`
        : `<p class="muted" data-testid="no-reviews">Відгуків ще немає. Станьте першим.</p>`}
    </div>`;

  const formEl = panel.querySelector("[data-testid=review-form]");
  formEl?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const data = new FormData(formEl);
    try {
      await api(`/products/${encodeURIComponent(product.slug)}/reviews/mine`, {
        method: "PUT",
        body: { rating: Number(data.get("rating")), text: data.get("text") },
      });
      flash(mine ? "Відгук оновлено." : "Дякуємо за відгук!", "ok");
      Object.assign(product, await api(`/products/${encodeURIComponent(product.slug)}`));
      await renderReviews(panel, product);
    } catch (err) {
      flash(err.message, "error");
    }
  });
  panel.querySelector("[data-testid=review-delete]")?.addEventListener("click", async () => {
    await api(`/products/${encodeURIComponent(product.slug)}/reviews/mine`, { method: "DELETE" });
    flash("Відгук видалено.", "ok");
    Object.assign(product, await api(`/products/${encodeURIComponent(product.slug)}`));
    await renderReviews(panel, product);
  });
}

export async function viewProduct(view, slug, params) {
  let p;
  try {
    p = await api(`/products/${encodeURIComponent(slug)}`);
  } catch (err) {
    if (err.status === 404) {
      view.innerHTML = emptyState("Такого товару немає або його вже не продаємо.", `<a class="btn" href="#/">До каталогу</a>`);
      return;
    }
    throw err;
  }
  const meta = await getCatalogMeta();

  const trail = [];
  for (let c = meta.bySlug.get(p.category.slug); c; c = c.parent) trail.unshift({ name: c.name, href: `#/c/${c.slug}` });
  trail.push({ name: p.name, href: "" });

  const images = p.images.length ? p.images : [null];
  const tab = params.get("tab") ?? "about";
  const keySpecs = specRows(p, meta.attributes, 6);

  view.innerHTML = `
    ${breadcrumbs(trail)}
    <article class="product" data-testid="product-page" data-slug="${esc(p.slug)}">
      <div class="gallery">
        <div class="gallery-main">
          ${images[0] ? `<img data-testid="gallery-main" src="${esc(images[0].url)}" alt="${esc(p.name)}">` : `<div class="img-empty">${icon("box", "icon icon-xl")}</div>`}
          ${p.discount_percent ? `<span class="badge badge-sale">−${p.discount_percent}%</span>` : ""}
        </div>
        ${images.length > 1 ? `<div class="gallery-thumbs">
          ${images.map((img, i) => `<button type="button" data-testid="gallery-thumb" data-index="${i}" data-img="${esc(img.url)}" ${i === 0 ? 'aria-current="true"' : ""} aria-label="Фото ${i + 1}">
            <img src="${esc(img.url)}" alt=""></button>`).join("")}
        </div>` : ""}
      </div>

      <div class="product-info">
        ${p.brand ? `<a class="brand-link" data-testid="product-brand" data-slug="${esc(p.brand.slug)}" href="#/search?brand=${esc(p.brand.slug)}">${esc(p.brand.name)}</a>` : ""}
        <h1 data-testid="product-title">${esc(p.name)}</h1>
        <a href="#/product/${esc(p.slug)}?tab=reviews" class="rating-link" data-testid="product-rating">${stars(p.rating_avg, p.rating_count)}</a>

        <div class="buy-box">
          <div class="price-stack">
            ${p.old_price ? `<span class="old-row"><s class="old-price">${money(p.old_price)}</s><span class="badge badge-sale">−${p.discount_percent}%</span></span>` : ""}
            ${moneyTag(p.price, "product-price", p.old_price ? "price price-xl price-sale" : "price price-xl")}
          </div>
          ${stockGauge(p.stock)}
          <button class="btn btn-buy btn-lg" type="button" data-testid="add-to-cart" ${p.stock === 0 ? "disabled" : ""}>
            ${icon("cart")} ${p.stock === 0 ? "Немає в наявності" : "Купити"}
          </button>
        </div>

        <ul class="perks-list">
          <li>${icon("truck")}<span><strong>Нова Пошта</strong> — 1–2 дні, безкоштовно від 2 000 грн</span></li>
          <li>${icon("shield")}<span><strong>Гарантія</strong> — 12 місяців від виробника</span></li>
          <li>${icon("refresh")}<span><strong>Повернення</strong> — 14 днів без пояснень</span></li>
        </ul>

        ${keySpecs ? `<table class="specs specs-short" data-testid="key-specs">${keySpecs}</table>
          <a href="#/product/${esc(p.slug)}?tab=specs" class="more-link" data-testid="all-specs-link">Усі характеристики ${icon("chevron", "icon icon-xs")}</a>` : ""}
      </div>
    </article>

    <section class="tabs-wrap">
      <div class="tabs" role="tablist">
        ${[["about", "Про товар"], ["specs", "Характеристики"], ["reviews", `Відгуки (${p.rating_count})`]].map(([id, label]) => `
          <a role="tab" href="#/product/${esc(p.slug)}?tab=${id}" aria-selected="${tab === id}" data-testid="tab-${id}">${label}</a>`).join("")}
      </div>
      <div class="tab-panel" data-testid="tab-panel">
        ${tab === "about" ? `<div class="prose" data-testid="product-description">${paragraphs(p.description) || "<p>Опис скоро з'явиться.</p>"}</div>` : ""}
        ${tab === "specs" ? `<table class="specs" data-testid="specs">${specRows(p, meta.attributes) || '<tr><td>Характеристики ще не заповнені.</td></tr>'}</table>` : ""}
        ${tab === "reviews" ? `<div data-slot="reviews"></div>` : ""}
      </div>
    </section>`;

  view.querySelector("[data-testid=add-to-cart]").addEventListener("click", () => addToCart(p.id));
  view.querySelectorAll("[data-img]").forEach((btn) => btn.addEventListener("click", () => {
    view.querySelector("[data-testid=gallery-main]").src = btn.dataset.img;
    view.querySelectorAll("[data-img]").forEach((b) => b.removeAttribute("aria-current"));
    btn.setAttribute("aria-current", "true");
  }));
  const reviewsSlot = view.querySelector("[data-slot=reviews]");
  if (reviewsSlot) await renderReviews(reviewsSlot, p);
}
