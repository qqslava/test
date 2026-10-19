// Home page, category pages and search results — all built on one listing component.

import { api } from "../api.js";
import { icon } from "../icons.js";
import { addToCart, getCatalogMeta } from "../session.js";
import { breadcrumbs, emptyState, esc, plural, productCard, queryString, withUnit } from "../ui.js";

const PAGE_SIZE = 24;

const SORTS = [
  ["newest", "Спочатку нові"],
  ["rating", "За рейтингом"],
  ["price_asc", "Від дешевих"],
  ["price_desc", "Від дорогих"],
  ["discount", "Найбільші знижки"],
];

// Product grids anywhere on the page share one click handler
function wireCards(view) {
  view.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-testid=add-to-cart][data-product-id]");
    if (btn) addToCart(Number(btn.dataset.productId));
  });
}

// ---------- Home ----------

export async function viewHome(view) {
  const [meta, deals, popular] = await Promise.all([
    getCatalogMeta(),
    api(`/products?${queryString({ on_sale: true, sort: "discount", limit: 8 })}`),
    api(`/products?${queryString({ sort: "rating", limit: 8 })}`),
  ]);

  const best = deals.items[0];
  const maxDiscount = Math.max(0, ...deals.items.map((p) => p.discount_percent ?? 0));

  view.innerHTML = `
    <div class="home">
      <aside class="side-menu" aria-label="Категорії">
        ${meta.tree.map((c) => `
          <a href="#/c/${esc(c.slug)}" data-testid="side-category" data-slug="${esc(c.slug)}">
            ${icon(c.icon)}<span>${esc(c.name)}</span>
          </a>`).join("")}
      </aside>

      <div class="home-main">
        <section class="hero" aria-label="Акція">
          <div class="hero-copy">
            <p class="hero-kicker">Тиждень апгрейду</p>
            <h1>Знижки до ${maxDiscount}% на техніку, яку справді хочеться</h1>
            <p>Ноутбуки, монітори, навушники й аксесуари. Ціни вже зі знижкою — без промокодів.</p>
            <a class="btn btn-buy btn-lg" href="#/search?on_sale=true&sort=discount" data-testid="hero-cta">Дивитись знижки</a>
          </div>
          ${best ? `
            <a class="hero-product" data-testid="hero-product" data-slug="${esc(best.slug)}" href="#/product/${esc(best.slug)}">
              <img src="${esc(best.images[0]?.url ?? "")}" alt="${esc(best.name)}">
              <span class="hero-tag">−${best.discount_percent}%<small>${esc(best.name)}</small></span>
            </a>` : ""}
        </section>

        <section class="tiles" aria-label="Категорії">
          ${meta.tree.map((c) => `
            <a class="tile" href="#/c/${esc(c.slug)}" data-testid="category-tile" data-slug="${esc(c.slug)}">
              <span class="tile-icon">${icon(c.icon)}</span>
              <span class="tile-name">${esc(c.name)}</span>
              <span class="tile-count">${c.product_count} товар${plural(c.product_count, "", "и", "ів")}</span>
            </a>`).join("")}
        </section>

        ${deals.items.length ? `
          <section class="shelf">
            <header class="shelf-head"><h2>Знижки тижня</h2><a href="#/search?on_sale=true&sort=discount" data-testid="deals-all">Усі знижки</a></header>
            <div class="grid" data-testid="deals">${deals.items.map(productCard).join("")}</div>
          </section>` : ""}

        <section class="shelf">
          <header class="shelf-head"><h2>Найкраще за відгуками</h2><a href="#/search?sort=rating" data-testid="popular-all">Усі товари</a></header>
          <div class="grid" data-testid="popular">${popular.items.map(productCard).join("")}</div>
        </section>

        <section class="perks" aria-label="Переваги">
          <div>${icon("truck")}<p><strong>Доставка Новою Поштою</strong>1–2 дні по всій Україні</p></div>
          <div>${icon("shield")}<p><strong>Офіційна гарантія</strong>від 12 місяців на всю техніку</p></div>
          <div>${icon("refresh")}<p><strong>14 днів на повернення</strong>якщо щось не підійшло</p></div>
        </section>
      </div>
    </div>`;
  wireCards(view);
}

// ---------- Listing (category page and search) ----------

function readFilters(params) {
  const specs = {};
  for (const [key, value] of params) {
    if (key.startsWith("spec.")) (specs[key] ??= []).push(value);
  }
  return {
    q: params.get("q") ?? "",
    brand: params.getAll("brand"),
    specs,
    min_price: params.get("min_price") ?? "",
    max_price: params.get("max_price") ?? "",
    in_stock: params.get("in_stock") === "true",
    on_sale: params.get("on_sale") === "true",
    sort: params.get("sort") ?? "newest",
    page: Math.max(1, Number(params.get("page") ?? 1)),
  };
}

function filterQuery(f, extra = {}) {
  return queryString({
    q: f.q,
    brand: f.brand,
    ...f.specs,
    min_price: f.min_price,
    max_price: f.max_price,
    in_stock: f.in_stock || "",
    on_sale: f.on_sale || "",
    ...extra,
  });
}

function facetPanel(facets, f) {
  const checked = (list, value) => (list ?? []).includes(value) ? "checked" : "";
  const group = (title, body, testid, open = true) => `
    <details class="facet" ${open ? "open" : ""} data-testid="${testid}">
      <summary>${esc(title)}</summary>
      <div class="facet-body">${body}</div>
    </details>`;

  const brands = facets.brands.length ? group("Бренд", facets.brands.map((b) => `
    <label class="check">
      <input type="checkbox" name="brand" value="${esc(b.value)}" ${checked(f.brand, b.value)} data-testid="facet-brand" data-value="${esc(b.value)}">
      <span>${esc(b.label)}</span><span class="count">${b.count}</span>
    </label>`).join(""), "facet-group-brand") : "";

  const specs = facets.specs.map((s) => {
    const key = `spec.${s.code}`;
    return group(s.name, s.values.map((v) => `
      <label class="check">
        <input type="checkbox" name="${esc(key)}" value="${esc(v.value)}" ${checked(f.specs[key], v.value)}
          data-testid="facet-spec" data-code="${esc(s.code)}" data-value="${esc(v.value)}">
        <span>${esc(withUnit(v.label, s.unit))}</span><span class="count">${v.count}</span>
      </label>`).join(""), `facet-group-${s.code}`, s.values.length <= 8);
  }).join("");

  const price = facets.price.min !== null ? group("Ціна, грн", `
    <div class="price-range">
      <input type="number" name="min_price" min="0" placeholder="від ${Math.floor(facets.price.min)}" value="${esc(f.min_price)}" aria-label="Ціна від" data-testid="facet-min-price">
      <input type="number" name="max_price" min="0" placeholder="до ${Math.ceil(facets.price.max)}" value="${esc(f.max_price)}" aria-label="Ціна до" data-testid="facet-max-price">
      <button class="btn btn-small btn-block" type="submit" data-testid="facet-price-apply">Застосувати</button>
    </div>`, "facet-group-price") : "";

  return `
    <form class="filters" data-testid="filters">
      <label class="switch"><input type="checkbox" name="in_stock" value="true" ${f.in_stock ? "checked" : ""} data-testid="facet-in-stock"><span>Тільки в наявності</span></label>
      <label class="switch"><input type="checkbox" name="on_sale" value="true" ${f.on_sale ? "checked" : ""} data-testid="facet-on-sale"><span>Зі знижкою</span><span class="count">${facets.on_sale}</span></label>
      ${price}${brands}${specs}
    </form>`;
}

function activeChips(f, facets, attributes) {
  const chips = [];
  const brandName = (slug) => facets.brands.find((b) => b.value === slug)?.label ?? slug;
  f.brand.forEach((b) => chips.push(["brand", b, brandName(b)]));
  for (const [key, values] of Object.entries(f.specs)) {
    const attr = attributes.get(key.slice(5));
    values.forEach((v) => chips.push([key, v, `${attr?.name ?? key.slice(5)}: ${withUnit(v, attr?.unit)}`]));
  }
  if (f.min_price || f.max_price) chips.push(["price", "", `Ціна: ${f.min_price || "0"} – ${f.max_price || "∞"} грн`]);
  if (f.in_stock) chips.push(["in_stock", "true", "В наявності"]);
  if (f.on_sale) chips.push(["on_sale", "true", "Зі знижкою"]);
  if (!chips.length) return "";
  return `<div class="chips" data-testid="active-filters">
    ${chips.map(([k, v, label]) => `<button type="button" class="chip" data-testid="filter-chip" data-key="${esc(k)}" data-value="${esc(v)}">${esc(label)} ${icon("close", "icon icon-xs")}</button>`).join("")}
    <button type="button" class="chip chip-reset" data-reset data-testid="filters-reset">Скинути все</button>
  </div>`;
}

function activeCount(f) {
  return f.brand.length + Object.values(f.specs).flat().length
    + (f.min_price || f.max_price ? 1 : 0) + (f.in_stock ? 1 : 0) + (f.on_sale ? 1 : 0);
}

function pager(total, page) {
  const pages = Math.ceil(total / PAGE_SIZE);
  if (pages <= 1) return "";
  return `<nav class="pager" aria-label="Сторінки" data-testid="pager">
    ${Array.from({ length: pages }, (_, i) => i + 1).map((n) =>
      `<button type="button" data-testid="page-button" data-page="${n}" ${n === page ? 'aria-current="page"' : ""}>${n}</button>`).join("")}
  </nav>`;
}

async function renderListing(view, { basePath, params, category }) {
  const meta = await getCatalogMeta();
  const f = readFilters(params);
  const scope = { ...(category ? { category: category.slug } : {}) };
  const query = filterQuery(f, scope);

  const [page, facets] = await Promise.all([
    api(`/products?${query}&${queryString({ sort: f.sort, limit: PAGE_SIZE, offset: (f.page - 1) * PAGE_SIZE })}`),
    api(`/products/facets?${query}`),
  ]);

  const results = page.items.length
    ? `<div class="grid grid-listing">${page.items.map(productCard).join("")}</div>${pager(page.total, f.page)}`
    : emptyState(
      f.q ? `За запитом «${esc(f.q)}» нічого не знайшлось. Спробуйте коротше слово або приберіть частину фільтрів.`
        : "Під ці фільтри нічого не підходить. Приберіть частину фільтрів.",
      `<a class="btn" href="#/">На головну</a>`);

  view.querySelector("[data-slot=listing]").innerHTML = `
    <div class="listing">
      <aside class="listing-side" data-testid="listing-side">
        <button type="button" class="btn btn-block filters-toggle" data-testid="filters-toggle" aria-expanded="false">
          ${icon("filter")} Фільтри${activeCount(f) ? ` <span class="cart-count">${activeCount(f)}</span>` : ""}
        </button>
        ${facetPanel(facets, f)}
      </aside>
      <section class="listing-main" aria-label="Товари">
        <div class="toolbar">
          <p class="result-count" data-testid="result-count" data-total="${page.total}">
            Знайдено ${page.total} товар${plural(page.total, "", "и", "ів")}
          </p>
          <label class="sort">Сортування
            <select data-testid="sort-select">
              ${SORTS.map(([v, l]) => `<option value="${v}" ${v === f.sort ? "selected" : ""}>${l}</option>`).join("")}
            </select>
          </label>
        </div>
        ${activeChips(f, facets, meta.attributes)}
        ${results}
      </section>
    </div>`;

  const go = (next) => { location.hash = `${basePath}?${queryString(next)}`; };
  const current = () => Object.fromEntries([...new Set([...params.keys()])].map((k) => [k, params.getAll(k)]));

  // On phones the filter panel is collapsed behind a button (see .filters-toggle in CSS)
  const side = view.querySelector("[data-testid=listing-side]");
  const toggle = view.querySelector("[data-testid=filters-toggle]");
  toggle.addEventListener("click", () => {
    const open = side.classList.toggle("open");
    toggle.setAttribute("aria-expanded", String(open));
  });

  const form = view.querySelector("[data-testid=filters]");
  const applyForm = () => {
    const data = new FormData(form);
    const next = { q: f.q, sort: f.sort };
    for (const [k, v] of data) if (v !== "") (next[k] ??= []).push(v);
    go(next);
  };
  form.addEventListener("change", (e) => { if (e.target.type === "checkbox") applyForm(); });
  form.addEventListener("submit", (e) => { e.preventDefault(); applyForm(); });

  view.querySelector("[data-testid=sort-select]").addEventListener("change", (e) => {
    go({ ...current(), sort: e.target.value, page: "" });
  });
  view.querySelectorAll("[data-page]").forEach((b) => b.addEventListener("click", () => {
    go({ ...current(), page: b.dataset.page });
    window.scrollTo({ top: 0 });
  }));
  view.querySelectorAll(".chip[data-key]").forEach((chip) => chip.addEventListener("click", () => {
    const next = current();
    const { key, value } = chip.dataset;
    if (key === "price") { delete next.min_price; delete next.max_price; }
    else next[key] = (next[key] ?? []).filter((v) => v !== value);
    delete next.page;
    go(next);
  }));
  view.querySelector("[data-reset]")?.addEventListener("click", () => go({ q: f.q, sort: f.sort }));
}

export async function viewCategory(view, slug, params) {
  const meta = await getCatalogMeta();
  const category = meta.bySlug.get(slug);
  if (!category) {
    view.innerHTML = emptyState("Такої категорії немає.", `<a class="btn" href="#/">На головну</a>`);
    return;
  }
  const trail = [];
  for (let c = category; c; c = c.parent) trail.unshift({ name: c.name, href: `#/c/${c.slug}` });

  view.innerHTML = `
    ${breadcrumbs(trail)}
    <header class="page-head">
      <h1 data-testid="category-title">${esc(category.name)}</h1>
      ${category.description ? `<p class="lead">${esc(category.description)}</p>` : ""}
    </header>
    ${category.children.length ? `
      <section class="subcats" aria-label="Підкатегорії">
        ${category.children.map((c) => `
          <a class="subcat" href="#/c/${esc(c.slug)}" data-testid="subcategory" data-slug="${esc(c.slug)}">
            <span class="tile-icon">${icon(c.icon)}</span>
            <span><strong>${esc(c.name)}</strong><small>${c.product_count} товар${plural(c.product_count, "", "и", "ів")}</small></span>
          </a>`).join("")}
      </section>` : ""}
    <div data-slot="listing"></div>`;
  wireCards(view);
  await renderListing(view, { basePath: `#/c/${slug}`, params, category });
}

export async function viewSearch(view, params) {
  const q = params.get("q") ?? "";
  view.innerHTML = `
    ${breadcrumbs([{ name: q ? `Пошук: ${q}` : "Усі товари", href: "" }])}
    <header class="page-head">
      <h1>${q ? `Результати для «${esc(q)}»` : params.get("on_sale") ? "Знижки" : "Усі товари"}</h1>
    </header>
    <div data-slot="listing"></div>`;
  wireCards(view);
  await renderListing(view, { basePath: "#/search", params });
}

