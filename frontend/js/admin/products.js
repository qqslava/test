// Products: list with filters and bulk actions, create/edit form, photo management.

import { api } from "../api.js";
import { icon } from "../icons.js";
import { invalidateCatalogMeta } from "../session.js";
import { esc, flash, money, productImage, queryString } from "../ui.js";
import {
  PAGE_SIZE,
  adminHead,
  adminLayout,
  adminPager,
  autoSlug,
  bindFilterForm,
  busy,
  categoryOptions,
  confirmDialog,
  pageFromParams,
  slugify,
} from "./common.js";

const LOW_STOCK = 5; // same as LOW_STOCK_THRESHOLD on the backend
const STOCK_FILTERS = {
  in: { in_stock: true },
  out: { in_stock: false },
  low: { max_stock: LOW_STOCK },
};
const SORTS = [
  ["newest", "Спершу нові"],
  ["name", "За назвою"],
  ["price_asc", "Дешевші"],
  ["price_desc", "Дорожчі"],
];

// ---------- List ----------

function productRow(p) {
  return `
    <tr data-testid="admin-product-row" data-id="${p.id}" data-slug="${esc(p.slug)}" data-active="${p.is_active}">
      <td><input type="checkbox" class="row-check" value="${p.id}" aria-label="Вибрати «${esc(p.name)}»" data-testid="row-select"></td>
      <td class="thumb-cell">${productImage(p, "admin-thumb")}</td>
      <td class="name-cell">
        <a href="#/admin/products/${esc(p.slug)}" data-testid="admin-product-link">${esc(p.name)}</a>
        <span class="muted small">${esc(p.slug)}${p.brand ? ` · ${esc(p.brand.name)}` : ""}</span>
      </td>
      <td class="muted">${esc(p.category.name)}</td>
      <td class="num">
        <input class="inline-input" type="number" min="0.01" step="0.01" value="${esc(p.price)}"
          data-field="price" data-testid="inline-price" aria-label="Ціна">
        ${p.old_price ? `<s class="muted small">${money(p.old_price)}</s>` : ""}
      </td>
      <td class="num">
        <input class="inline-input inline-stock" type="number" min="0" step="1" value="${p.stock}"
          data-field="stock" data-testid="inline-stock" aria-label="Залишок"
          data-level="${p.stock === 0 ? "out" : p.stock <= LOW_STOCK ? "low" : "ok"}">
      </td>
      <td>
        <label class="toggle" title="${p.is_active ? "Показується в магазині" : "Прихований"}">
          <input type="checkbox" data-field="is_active" data-testid="inline-active" ${p.is_active ? "checked" : ""}>
          <span>${p.is_active ? "У продажу" : "Прихований"}</span>
        </label>
      </td>
      <td class="row-actions">
        <a class="btn-icon btn-ghost" href="#/product/${esc(p.slug)}" target="_blank" rel="noopener" title="Відкрити на сайті" data-testid="admin-product-view">${icon("external")}</a>
        <a class="btn-icon btn-ghost" href="#/admin/products/${esc(p.slug)}" title="Редагувати" data-testid="admin-product-edit">${icon("edit")}</a>
      </td>
    </tr>`;
}

export async function adminProducts(view, params) {
  const page = pageFromParams(params);
  const f = {
    q: params.get("q") ?? "",
    category: params.get("category") ?? "",
    visibility: params.get("visibility") ?? "all",
    stock: params.get("stock") ?? "",
    sort: params.get("sort") ?? "newest",
  };
  const query = queryString({
    q: f.q,
    category: f.category,
    visibility: f.visibility,
    sort: f.sort,
    ...(STOCK_FILTERS[f.stock] ?? {}),
    limit: PAGE_SIZE,
    offset: (page - 1) * PAGE_SIZE,
  });
  const [result, tree] = await Promise.all([api(`/products?${query}`), api("/categories/tree")]);

  view.innerHTML = adminLayout("products", `
    ${adminHead("Товари", `
      <a class="btn btn-buy" href="#/admin/products/new" data-testid="admin-product-new">${icon("plus")} Додати товар</a>`)}

    <form class="admin-filters" data-testid="admin-product-filters">
      <input type="search" name="q" value="${esc(f.q)}" placeholder="Назва, slug або бренд" aria-label="Пошук" data-testid="admin-product-search">
      <select name="category" aria-label="Категорія" data-testid="admin-filter-category">
        <option value="">Усі категорії</option>
        ${categoryOptions(tree, f.category, { by: "slug" })}
      </select>
      <select name="visibility" aria-label="Видимість" data-testid="admin-filter-visibility">
        <option value="all" ${f.visibility === "all" ? "selected" : ""}>Усі</option>
        <option value="active" ${f.visibility === "active" ? "selected" : ""}>У продажу</option>
        <option value="hidden" ${f.visibility === "hidden" ? "selected" : ""}>Приховані</option>
      </select>
      <select name="stock" aria-label="Залишок" data-testid="admin-filter-stock">
        <option value="">Будь-який залишок</option>
        <option value="in" ${f.stock === "in" ? "selected" : ""}>Є на складі</option>
        <option value="low" ${f.stock === "low" ? "selected" : ""}>Мало (≤ ${LOW_STOCK})</option>
        <option value="out" ${f.stock === "out" ? "selected" : ""}>Немає</option>
      </select>
      <select name="sort" aria-label="Сортування" data-testid="admin-filter-sort">
        ${SORTS.map(([v, l]) => `<option value="${v}" ${f.sort === v ? "selected" : ""}>${l}</option>`).join("")}
      </select>
      <button class="btn" type="submit">Знайти</button>
    </form>

    <div class="bulk-bar" data-testid="bulk-bar" hidden>
      <span data-testid="bulk-count"></span>
      <button class="btn btn-small" type="button" data-bulk="show" data-testid="bulk-show">${icon("eye")} Показати</button>
      <button class="btn btn-small" type="button" data-bulk="hide" data-testid="bulk-hide">${icon("eye-off")} Приховати</button>
      <button class="btn btn-small btn-danger" type="button" data-bulk="delete" data-testid="bulk-delete">${icon("trash")} Видалити</button>
    </div>

    <p class="muted" data-testid="admin-result-count" data-total="${result.total}">Знайдено: ${result.total}</p>
    ${result.items.length ? `
      <div class="table-wrap">
        <table class="table products-table" data-testid="admin-products">
          <thead><tr>
            <th><input type="checkbox" data-testid="select-all" aria-label="Вибрати всі"></th>
            <th></th><th>Товар</th><th>Категорія</th><th class="num">Ціна, грн</th><th class="num">Залишок</th><th>Статус</th><th></th>
          </tr></thead>
          <tbody>${result.items.map(productRow).join("")}</tbody>
        </table>
      </div>
      ${adminPager(result.total, page, "/admin/products", params)}`
      : `<div class="empty" data-testid="empty-state"><p>Нічого не знайдено.</p><a class="btn" href="#/admin/products">Скинути фільтри</a></div>`}`);

  bindFilterForm(view.querySelector("[data-testid=admin-product-filters]"), "/admin/products");
  bindInlineEdits(view, result.items);
  bindBulk(view);
}

// Price, stock and visibility are saved right from the table
function bindInlineEdits(view, items) {
  const byId = new Map(items.map((p) => [String(p.id), p]));
  view.querySelectorAll("[data-testid=admin-product-row]").forEach((row) => {
    const product = byId.get(row.dataset.id);
    row.querySelectorAll("[data-field]").forEach((input) => {
      const save = async () => {
        const field = input.dataset.field;
        const value = field === "is_active" ? input.checked : field === "stock" ? Number(input.value) : input.value;
        if (String(value) === String(product[field])) return;
        input.disabled = true;
        try {
          const updated = await api(`/products/${product.id}`, { method: "PATCH", body: { [field]: value } });
          Object.assign(product, updated);
          row.dataset.active = updated.is_active;
          if (field === "is_active") input.nextElementSibling.textContent = updated.is_active ? "У продажу" : "Прихований";
          if (field === "stock") input.dataset.level = updated.stock === 0 ? "out" : updated.stock <= LOW_STOCK ? "low" : "ok";
          row.classList.add("saved");
          setTimeout(() => row.classList.remove("saved"), 900);
          flash(`«${product.name}»: збережено.`, "ok");
        } catch (err) {
          // Put the last saved value back so the table never lies
          if (field === "is_active") input.checked = product.is_active;
          else input.value = product[field];
          flash(err.message, "error");
        } finally {
          input.disabled = false;
        }
      };
      if (input.type === "checkbox") input.addEventListener("change", save);
      else {
        input.addEventListener("change", save);
        input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); input.blur(); } });
      }
    });
  });
}

function bindBulk(view) {
  const bar = view.querySelector("[data-testid=bulk-bar]");
  const all = view.querySelector("[data-testid=select-all]");
  const checks = () => [...view.querySelectorAll(".row-check")];
  const selected = () => checks().filter((c) => c.checked).map((c) => c.value);
  const update = () => {
    const n = selected().length;
    bar.hidden = n === 0;
    bar.querySelector("[data-testid=bulk-count]").textContent = `Вибрано: ${n}`;
    if (all) all.checked = n > 0 && n === checks().length;
  };
  all?.addEventListener("change", () => { checks().forEach((c) => { c.checked = all.checked; }); update(); });
  checks().forEach((c) => c.addEventListener("change", update));

  bar.querySelectorAll("[data-bulk]").forEach((button) => button.addEventListener("click", async () => {
    const ids = selected();
    const action = button.dataset.bulk;
    if (action === "delete" && !(await confirmDialog(`Видалити ${ids.length} товар(ів)? Фото теж видаляться. Замовлення залишаться в історії.`))) return;
    let failed = 0;
    for (const id of ids) {
      try {
        if (action === "delete") await api(`/products/${id}`, { method: "DELETE" });
        else await api(`/products/${id}`, { method: "PATCH", body: { is_active: action === "show" } });
      } catch {
        failed += 1;
      }
    }
    invalidateCatalogMeta();
    flash(failed ? `Готово, але ${failed} не вдалося змінити.` : "Готово.", failed ? "error" : "ok");
    window.dispatchEvent(new Event("app:rerender")); // reload the list, keep the flash
  }));
}

// ---------- Form ----------

function specInputs(attributes, specs) {
  // Filled characteristics first, then the rest in their usual order
  const sorted = [...attributes].sort((a, b) =>
    (b.code in specs) - (a.code in specs) || a.position - b.position);
  return sorted.map((a) => {
    const value = specs[a.code];
    const isBool = typeof value === "boolean";
    const shown = isBool ? (value ? "так" : "ні") : value ?? "";
    return `
      <label class="spec-field" data-testid="spec-field" data-code="${esc(a.code)}">
        <span>${esc(a.name)}${a.unit ? ` <span class="hint">${esc(a.unit)}</span>` : ""}</span>
        <input name="spec.${esc(a.code)}" value="${esc(shown)}" data-testid="spec-input" data-code="${esc(a.code)}"
          placeholder="${isBool ? "так / ні" : "—"}" autocomplete="off">
      </label>`;
  }).join("");
}

// The form has no types for characteristics, so infer them like the CSV import does
function parseSpec(raw) {
  const value = raw.trim();
  const low = value.toLowerCase();
  if (["так", "true"].includes(low)) return true;
  if (["ні", "false"].includes(low)) return false;
  if (/^-?\d+$/.test(value)) return Number(value);
  if (/^-?\d+[.,]\d+$/.test(value)) return Number(value.replace(",", "."));
  return value;
}

function imagesBlock(product) {
  if (!product) {
    return `<p class="muted" data-testid="images-after-save">Фото можна додати одразу після збереження товару.</p>`;
  }
  return `
    <ul class="image-grid" data-testid="admin-images">
      ${product.images.map((img, i) => `
        <li class="image-tile" data-testid="admin-image" data-id="${img.id}">
          <img src="${esc(img.url)}" alt="">
          ${i === 0 ? `<span class="badge image-main" data-testid="image-main">Головне</span>` : ""}
          <div class="image-tools">
            <button type="button" class="btn-icon" data-move="-1" ${i === 0 ? "disabled" : ""} aria-label="Лівіше" data-testid="image-left">${icon("arrowLeft")}</button>
            <button type="button" class="btn-icon" data-move="1" ${i === product.images.length - 1 ? "disabled" : ""} aria-label="Правіше" data-testid="image-right">${icon("chevron")}</button>
            <button type="button" class="btn-icon btn-danger-ghost" data-delete aria-label="Видалити фото" data-testid="image-delete">${icon("trash")}</button>
          </div>
        </li>`).join("")}
      <li>
        <label class="dropzone" data-testid="image-dropzone">
          ${icon("upload", "icon icon-lg")}
          <span><strong>Додати фото</strong><br><span class="muted small">JPEG, PNG, WebP до 5 МБ<br>перетягніть або натисніть</span></span>
          <input type="file" accept="image/jpeg,image/png,image/webp" multiple data-testid="image-input" hidden>
        </label>
      </li>
    </ul>
    <p class="muted small" data-testid="upload-status" aria-live="polite"></p>`;
}

export async function adminProductForm(view, slug) {
  const isNew = slug === "new";
  const [product, tree, brands, attributes] = await Promise.all([
    isNew ? null : api(`/products/${encodeURIComponent(slug)}`).catch((err) => {
      if (err.status === 404) return undefined;
      throw err;
    }),
    api("/categories/tree"),
    api("/brands"),
    api("/attributes"),
  ]);
  if (product === undefined) {
    view.innerHTML = adminLayout("products", `<div class="empty" data-testid="empty-state"><p>Такого товару немає.</p><a class="btn" href="#/admin/products">До списку</a></div>`);
    return;
  }
  const p = product ?? { name: "", slug: "", description: "", price: "", old_price: null, stock: 0, is_active: true, specs: {}, brand: null, category: null, images: [] };

  view.innerHTML = adminLayout("products", `
    <a class="back-link" href="#/admin/products" data-testid="back-to-products">${icon("arrowLeft", "icon icon-xs")} Усі товари</a>
    ${adminHead(isNew ? "Новий товар" : esc(p.name), isNew ? "" : `
      <a class="btn" href="#/product/${esc(p.slug)}" target="_blank" rel="noopener" data-testid="product-preview">${icon("external")} На сайті</a>
      <a class="btn" href="#/admin/products/new?copy=${esc(p.slug)}" data-testid="product-duplicate">Дублювати</a>
      <button class="btn btn-danger" type="button" data-testid="product-delete">${icon("trash")} Видалити</button>`)}

    <form class="product-form" data-testid="product-form" novalidate>
      <div class="form-main">
        <section class="panel">
          <h2>Основне</h2>
          <label>Назва <input name="name" required maxlength="200" value="${esc(p.name)}" data-testid="pf-name"></label>
          <label>Slug <span class="hint">адреса сторінки: /product/<b data-testid="pf-slug-preview">${esc(p.slug || "…")}</b></span>
            <input name="slug" required pattern="[a-z0-9]+(-[a-z0-9]+)*" maxlength="120" value="${esc(p.slug)}" data-testid="pf-slug">
          </label>
          <label>Опис <span class="hint">порожній рядок = новий абзац</span>
            <textarea name="description" rows="8" maxlength="10000" data-testid="pf-description">${esc(p.description)}</textarea>
          </label>
        </section>

        <section class="panel">
          <h2>Фото</h2>
          <div data-slot="images">${imagesBlock(product)}</div>
        </section>

        <section class="panel">
          <header class="panel-head">
            <h2>Характеристики</h2>
            <a href="#/admin/attributes" class="small">Довідник характеристик</a>
          </header>
          <p class="muted small">Числа пишіть без одиниць (16, а не «16 ГБ»): тоді працюють фільтри. Для так/ні пишіть «так» або «ні». Порожнє поле — характеристики в товара немає.</p>
          <div class="spec-grid" data-testid="pf-specs">${specInputs(attributes, p.specs)}</div>
        </section>
      </div>

      <aside class="form-side">
        <section class="panel">
          <h2>Публікація</h2>
          <label class="toggle toggle-lg">
            <input type="checkbox" name="is_active" ${p.is_active ? "checked" : ""} data-testid="pf-active">
            <span>Показувати в магазині</span>
          </label>
          <button class="btn btn-buy btn-block btn-lg" type="submit" data-testid="pf-save">${isNew ? "Створити товар" : "Зберегти"}</button>
          ${isNew ? "" : `<p class="muted small">Оновлено ${new Date(p.updated_at).toLocaleString("uk-UA")}</p>`}
        </section>

        <section class="panel">
          <h2>Ціна і склад</h2>
          <label>Ціна, грн <input name="price" type="number" min="0.01" step="0.01" required value="${esc(p.price)}" data-testid="pf-price"></label>
          <label>Стара ціна, грн <span class="hint">перекреслена; для знижки</span>
            <input name="old_price" type="number" min="0.01" step="0.01" value="${esc(p.old_price ?? "")}" data-testid="pf-old-price">
          </label>
          <p class="muted small" data-testid="pf-discount"></p>
          <label>Залишок, шт. <input name="stock" type="number" min="0" step="1" required value="${p.stock}" data-testid="pf-stock"></label>
        </section>

        <section class="panel">
          <h2>Каталог</h2>
          <label>Категорія
            <select name="category_id" required data-testid="pf-category">
              ${categoryOptions(tree, p.category?.id, { empty: "Оберіть категорію" })}
            </select>
          </label>
          <label>Бренд
            <select name="brand_id" data-testid="pf-brand">
              <option value="">Без бренду</option>
              ${brands.map((b) => `<option value="${b.id}" ${p.brand?.id === b.id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}
            </select>
          </label>
        </section>
      </aside>
    </form>`);

  const form = view.querySelector("[data-testid=product-form]");
  const nameInput = form.elements.name;
  const slugInput = form.elements.slug;
  const slugPreview = view.querySelector("[data-testid=pf-slug-preview]");
  if (isNew) autoSlug(nameInput, slugInput);
  const syncSlug = () => { slugPreview.textContent = slugInput.value || "…"; };
  nameInput.addEventListener("input", syncSlug);
  slugInput.addEventListener("input", syncSlug);

  // Live discount hint
  const discount = view.querySelector("[data-testid=pf-discount]");
  const syncDiscount = () => {
    const price = Number(form.elements.price.value);
    const old = Number(form.elements.old_price.value);
    discount.textContent = old && price && old > price
      ? `Знижка −${Math.round((1 - price / old) * 100)}%, покупець бачить ${money(old)} → ${money(price)}`
      : old && price ? "Стара ціна має бути більшою за нову." : "";
    discount.dataset.invalid = String(Boolean(old && price && old <= price));
  };
  form.elements.price.addEventListener("input", syncDiscount);
  form.elements.old_price.addEventListener("input", syncDiscount);
  syncDiscount();

  // Duplicate: prefill from another product
  const copyFrom = new URLSearchParams(location.hash.split("?")[1] ?? "").get("copy");
  if (isNew && copyFrom) {
    try {
      const src = await api(`/products/${encodeURIComponent(copyFrom)}`);
      nameInput.value = `${src.name} (копія)`;
      slugInput.value = slugify(`${src.slug}-copy`);
      form.elements.description.value = src.description;
      form.elements.price.value = src.price;
      form.elements.old_price.value = src.old_price ?? "";
      form.elements.stock.value = src.stock;
      form.elements.is_active.checked = false; // a copy starts hidden until checked
      form.elements.category_id.value = src.category.id;
      form.elements.brand_id.value = src.brand?.id ?? "";
      view.querySelector("[data-testid=pf-specs]").innerHTML = specInputs(attributes, src.specs);
      syncSlug();
      syncDiscount();
    } catch { /* source gone: start from an empty form */ }
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!form.reportValidity()) return;
    const data = new FormData(form);
    const specs = {};
    for (const [key, raw] of data) {
      if (key.startsWith("spec.") && String(raw).trim()) specs[key.slice(5)] = parseSpec(String(raw));
    }
    const body = {
      name: data.get("name").trim(),
      slug: data.get("slug").trim(),
      description: data.get("description"),
      price: data.get("price"),
      old_price: data.get("old_price") || null,
      stock: Number(data.get("stock")),
      is_active: form.elements.is_active.checked,
      category_id: Number(data.get("category_id")),
      brand_id: data.get("brand_id") ? Number(data.get("brand_id")) : null,
      specs,
    };
    if (isNew && body.old_price === null) delete body.old_price;
    await busy(form, async () => {
      try {
        const saved = isNew
          ? await api("/products", { method: "POST", body })
          : await api(`/products/${product.id}`, { method: "PATCH", body });
        invalidateCatalogMeta();
        if (isNew) {
          flash("Товар створено. Тепер додайте фото.", "ok");
          location.hash = `#/admin/products/${saved.slug}`;
        } else {
          flash("Збережено.", "ok");
          if (saved.slug !== slug) location.hash = `#/admin/products/${saved.slug}`;
          else {
            Object.assign(product, saved);
            view.querySelector("[data-testid=admin-title]").textContent = saved.name;
          }
        }
      } catch (err) {
        flash(err.message, "error");
      }
    });
  });

  view.querySelector("[data-testid=product-delete]")?.addEventListener("click", async () => {
    if (!(await confirmDialog(`Видалити «${product.name}»? Фото теж видаляться. Замовлення з ним залишаться в історії.`))) return;
    try {
      await api(`/products/${product.id}`, { method: "DELETE" });
      invalidateCatalogMeta();
      flash("Товар видалено.", "ok");
      location.hash = "#/admin/products";
    } catch (err) {
      flash(err.message, "error");
    }
  });

  if (product) bindImages(view.querySelector("[data-slot=images]"), product);
}

// ---------- Photos ----------

function bindImages(slot, product) {
  const rerender = () => {
    slot.innerHTML = imagesBlock(product);
    bindImages(slot, product);
  };
  const status = slot.querySelector("[data-testid=upload-status]");

  const upload = async (files) => {
    const list = [...files];
    for (const [i, file] of list.entries()) {
      status.textContent = `Завантаження ${i + 1} з ${list.length}: ${file.name}…`;
      const form = new FormData();
      form.append("file", file);
      try {
        product.images.push(await api(`/products/${product.id}/images`, { method: "POST", form }));
      } catch (err) {
        flash(`${file.name}: ${err.message}`, "error");
      }
    }
    rerender();
    slot.querySelector("[data-testid=upload-status]").textContent = `Фото: ${product.images.length} з 10.`;
  };

  const input = slot.querySelector("[data-testid=image-input]");
  input.addEventListener("change", () => input.files.length && upload(input.files));

  const zone = slot.querySelector("[data-testid=image-dropzone]");
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("over");
    if (e.dataTransfer.files.length) upload(e.dataTransfer.files);
  });

  slot.querySelectorAll("[data-testid=admin-image]").forEach((tile) => {
    const id = Number(tile.dataset.id);
    tile.querySelectorAll("[data-move]").forEach((button) => button.addEventListener("click", async () => {
      const ids = product.images.map((img) => img.id);
      const from = ids.indexOf(id);
      const to = from + Number(button.dataset.move);
      [ids[from], ids[to]] = [ids[to], ids[from]];
      try {
        product.images = await api(`/products/${product.id}/images/order`, { method: "PUT", body: { image_ids: ids } });
        rerender();
      } catch (err) {
        flash(err.message, "error");
      }
    }));
    tile.querySelector("[data-delete]").addEventListener("click", async () => {
      if (!(await confirmDialog("Видалити це фото?"))) return;
      try {
        await api(`/products/${product.id}/images/${id}`, { method: "DELETE" });
        product.images = product.images.filter((img) => img.id !== id);
        rerender();
        flash("Фото видалено.", "ok");
      } catch (err) {
        flash(err.message, "error");
      }
    });
  });
}

