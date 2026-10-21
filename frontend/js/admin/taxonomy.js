// Reference data: category tree, brands, characteristics (attributes).

import { api } from "../api.js";
import { CATEGORY_ICONS, icon } from "../icons.js";
import { invalidateCatalogMeta } from "../session.js";
import { esc, flash, plural } from "../ui.js";
import {
  adminHead,
  adminLayout,
  autoSlug,
  busy,
  categoryOptions,
  confirmDialog,
  flattenTree,
  slugify,
} from "./common.js";

const rerender = () => window.dispatchEvent(new Event("app:rerender"));

async function remove(path, message, done) {
  if (!(await confirmDialog(message))) return;
  try {
    await api(path, { method: "DELETE" });
    invalidateCatalogMeta();
    flash("Видалено.", "ok");
    done();
  } catch (err) {
    flash(err.message, "error");
  }
}

// ---------- Categories ----------

function iconPicker(selected) {
  return `
    <fieldset class="icon-picker" data-testid="cf-icons">
      <legend>Іконка</legend>
      ${CATEGORY_ICONS.map((key) => `
        <label title="${key}">
          <input type="radio" name="icon" value="${key}" ${key === (selected ?? "box") ? "checked" : ""} data-testid="cf-icon" data-value="${key}">
          ${icon(key)}
        </label>`).join("")}
    </fieldset>`;
}

function categoryForm(category, tree, parentId) {
  const isNew = !category;
  const c = category ?? { name: "", slug: "", description: "", icon: "box", position: 0, parent_id: parentId };
  // A category can't become a child of itself or of its own descendants
  const banned = new Set();
  if (category) {
    const node = flattenTree(tree).find((n) => n.id === category.id);
    flattenTree([node]).forEach((n) => banned.add(n.id));
  }
  return `
    <form class="panel side-form" data-testid="category-form">
      <header class="panel-head">
        <h2>${isNew ? "Нова категорія" : "Редагування"}</h2>
        <a href="#/admin/categories" class="btn-icon btn-ghost" aria-label="Закрити" data-testid="cf-close">${icon("close")}</a>
      </header>
      <label>Назва <input name="name" required maxlength="200" value="${esc(c.name)}" data-testid="cf-name"></label>
      <label>Slug <input name="slug" required pattern="[a-z0-9]+(-[a-z0-9]+)*" value="${esc(c.slug)}" data-testid="cf-slug"></label>
      <label>Батьківська категорія
        <select name="parent_id" data-testid="cf-parent">
          ${categoryOptions(tree, c.parent_id ?? "", { empty: "— верхній рівень —", exclude: (n) => banned.has(n.id) })}
        </select>
      </label>
      <label>Порядок <span class="hint">менше число — вище в меню</span>
        <input name="position" type="number" step="1" value="${c.position}" data-testid="cf-position">
      </label>
      ${iconPicker(c.icon)}
      <label>Опис <textarea name="description" rows="3" maxlength="2000" data-testid="cf-description">${esc(c.description)}</textarea></label>
      <button class="btn btn-buy" type="submit" data-testid="cf-save">${isNew ? "Створити" : "Зберегти"}</button>
    </form>`;
}

export async function adminCategories(view, params) {
  const tree = await api("/categories/tree");
  const flat = flattenTree(tree);
  const editId = Number(params.get("edit"));
  const editing = flat.find((c) => c.id === editId);
  const creating = params.has("new");
  const showForm = creating || editing;

  view.innerHTML = adminLayout("categories", `
    ${adminHead("Категорії", `
      <a class="btn btn-buy" href="#/admin/categories?new=1" data-testid="category-new">${icon("plus")} Категорія</a>`,
      "Дерево будь-якої глибини. Товари батьківської категорії включають товари всіх підкатегорій.")}
    <div class="${showForm ? "with-side" : ""}">
      <div class="panel">
        ${flat.length ? `
          <ul class="tree" data-testid="category-tree">
            ${flat.map((c) => `
              <li class="tree-row" style="--depth: ${c.depth}" data-testid="category-row" data-id="${c.id}" data-slug="${esc(c.slug)}" ${c.id === editId ? 'aria-current="true"' : ""}>
                <span class="tree-icon">${icon(c.icon)}</span>
                <span class="tree-name">
                  <a href="#/admin/categories?edit=${c.id}" data-testid="category-edit">${esc(c.name)}</a>
                  <span class="muted small">${esc(c.slug)} · ${c.product_count} товар${plural(c.product_count, "", "и", "ів")}</span>
                </span>
                <span class="row-actions">
                  <a class="btn btn-small btn-ghost" href="#/admin/categories?new=1&parent=${c.id}" data-testid="category-add-child">${icon("plus", "icon icon-xs")} Підкатегорія</a>
                  <a class="btn-icon btn-ghost" href="#/c/${esc(c.slug)}" target="_blank" rel="noopener" title="На сайті">${icon("external")}</a>
                  <button class="btn-icon btn-danger-ghost" type="button" data-delete="${c.id}" aria-label="Видалити «${esc(c.name)}»" data-testid="category-delete">${icon("trash")}</button>
                </span>
              </li>`).join("")}
          </ul>` : `<p class="muted">Категорій ще немає. Почніть з верхнього рівня: «Ноутбуки», «Смартфони»…</p>`}
      </div>
      ${showForm ? categoryForm(editing ?? null, tree, Number(params.get("parent")) || null) : ""}
    </div>`);

  view.querySelectorAll("[data-delete]").forEach((b) => b.addEventListener("click", () => {
    const c = flat.find((n) => n.id === Number(b.dataset.delete));
    remove(`/categories/${c.id}`, `Видалити категорію «${c.name}»?`, () => { location.hash = "#/admin/categories"; rerender(); });
  }));

  const form = view.querySelector("[data-testid=category-form]");
  if (!form) return;
  if (creating) autoSlug(form.elements.name, form.elements.slug);
  form.elements.name.focus();
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!form.reportValidity()) return;
    const data = new FormData(form);
    const body = {
      name: data.get("name").trim(),
      slug: data.get("slug").trim(),
      parent_id: data.get("parent_id") ? Number(data.get("parent_id")) : null,
      position: Number(data.get("position") || 0),
      icon: data.get("icon") || null,
      description: data.get("description"),
    };
    await busy(form, async () => {
      try {
        if (editing) await api(`/categories/${editing.id}`, { method: "PATCH", body });
        else await api("/categories", { method: "POST", body });
        invalidateCatalogMeta();
        flash(editing ? "Категорію збережено." : "Категорію створено.", "ok");
        location.hash = "#/admin/categories";
      } catch (err) {
        flash(err.message, "error");
      }
    });
  });
}

// ---------- Brands and characteristics: same "table + inline form" screen ----------

function simpleScreen(view, { section, title, lead, items, columns, formFields, testid, createPath, itemPath, onFormReady, toBody, deleteMessage, newLabel }) {
  view.innerHTML = adminLayout(section, `
    ${adminHead(title, "", lead)}
    <form class="panel inline-form" data-testid="${testid}-form">
      <h2 data-testid="${testid}-form-title">${newLabel}</h2>
      <div class="inline-fields">${formFields(null)}</div>
      <div class="form-row">
        <button class="btn btn-buy" type="submit" data-testid="${testid}-save">Додати</button>
        <button class="btn btn-ghost" type="reset" data-testid="${testid}-cancel" hidden>Скасувати</button>
      </div>
    </form>
    <div class="panel">
      ${items.length ? `
        <div class="table-wrap">
          <table class="table" data-testid="${testid}-table">
            <thead><tr>${columns.map(([label, , cls]) => `<th class="${cls ?? ""}">${label}</th>`).join("")}<th></th></tr></thead>
            <tbody>
              ${items.map((item) => `
                <tr data-testid="${testid}-row" data-id="${item.id}" data-key="${esc(item.slug ?? item.code)}">
                  ${columns.map(([, render, cls]) => `<td class="${cls ?? ""}">${render(item)}</td>`).join("")}
                  <td class="row-actions">
                    <button class="btn-icon btn-ghost" type="button" data-edit="${item.id}" aria-label="Редагувати" data-testid="${testid}-edit">${icon("edit")}</button>
                    <button class="btn-icon btn-danger-ghost" type="button" data-delete="${item.id}" aria-label="Видалити" data-testid="${testid}-delete">${icon("trash")}</button>
                  </td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>` : `<p class="muted">Поки порожньо.</p>`}
    </div>`);

  const form = view.querySelector(`[data-testid=${testid}-form]`);
  const fields = form.querySelector(".inline-fields");
  const titleEl = form.querySelector(`[data-testid=${testid}-form-title]`);
  const save = form.querySelector(`[data-testid=${testid}-save]`);
  const cancel = form.querySelector(`[data-testid=${testid}-cancel]`);
  let editing = null;

  const setMode = (item) => {
    editing = item;
    fields.innerHTML = formFields(item);
    titleEl.textContent = item ? `Редагування: ${item.name}` : newLabel;
    save.textContent = item ? "Зберегти" : "Додати";
    cancel.hidden = !item;
    onFormReady?.(form, item);
    if (item) form.scrollIntoView({ block: "nearest" });
  };
  setMode(null);

  cancel.addEventListener("click", (e) => { e.preventDefault(); setMode(null); });
  view.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => {
    setMode(items.find((i) => i.id === Number(b.dataset.edit)));
    form.querySelector("input:not([disabled])")?.focus();
  }));
  view.querySelectorAll("[data-delete]").forEach((b) => b.addEventListener("click", () => {
    const item = items.find((i) => i.id === Number(b.dataset.delete));
    remove(itemPath(item), deleteMessage(item), rerender);
  }));

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!form.reportValidity()) return;
    const body = toBody(new FormData(form), editing);
    await busy(form, async () => {
      try {
        if (editing) await api(itemPath(editing), { method: "PATCH", body });
        else await api(createPath, { method: "POST", body });
        invalidateCatalogMeta();
        flash(editing ? "Збережено." : "Додано.", "ok");
        rerender();
      } catch (err) {
        flash(err.message, "error");
      }
    });
  });
}

export async function adminBrands(view) {
  const brands = await api("/brands");
  simpleScreen(view, {
    section: "brands",
    title: "Бренди",
    lead: "Бренд показується в картці товару, у пошуку й у фільтрах.",
    items: brands,
    testid: "brand",
    newLabel: "Новий бренд",
    createPath: "/brands",
    itemPath: (b) => `/brands/${b.id}`,
    deleteMessage: (b) => `Видалити бренд «${b.name}»?`,
    columns: [
      ["Назва", (b) => `<strong>${esc(b.name)}</strong>`],
      ["Slug", (b) => `<code>${esc(b.slug)}</code>`],
      ["", (b) => `<a href="#/search?brand=${esc(b.slug)}" target="_blank" rel="noopener" class="small">Товари на сайті</a>`],
    ],
    formFields: (b) => `
      <label>Назва <input name="name" required maxlength="80" value="${esc(b?.name ?? "")}" data-testid="bf-name"></label>
      <label>Slug <input name="slug" required pattern="[a-z0-9]+(-[a-z0-9]+)*" value="${esc(b?.slug ?? "")}" data-testid="bf-slug"></label>`,
    onFormReady: (form, b) => { if (!b) autoSlug(form.elements.name, form.elements.slug); },
    toBody: (data) => ({ name: data.get("name").trim(), slug: data.get("slug").trim() }),
  });
}

export async function adminAttributes(view) {
  const attributes = await api("/attributes");
  simpleScreen(view, {
    section: "attributes",
    title: "Характеристики",
    lead: "Довідник характеристик: назва, одиниця і чи є фільтр у каталозі. Значення заповнюються в кожному товарі.",
    items: attributes,
    testid: "attribute",
    newLabel: "Нова характеристика",
    createPath: "/attributes",
    itemPath: (a) => `/attributes/${a.id}`,
    deleteMessage: (a) => `Видалити характеристику «${a.name}»?`,
    columns: [
      ["Назва", (a) => `<strong>${esc(a.name)}</strong>`],
      ["Код", (a) => `<code>${esc(a.code)}</code>`],
      ["Одиниця", (a) => esc(a.unit ?? "—")],
      ["Фільтр", (a) => (a.filterable ? `<span class="pill pill-ok" data-testid="attribute-filterable">так</span>` : `<span class="pill">ні</span>`)],
      ["Порядок", (a) => a.position, "num"],
    ],
    formFields: (a) => `
      <label>Назва <input name="name" required maxlength="80" value="${esc(a?.name ?? "")}" placeholder="Оперативна пам'ять" data-testid="af-name"></label>
      <label>Код <span class="hint">латиницею, змінити потім не можна</span>
        <input name="code" required pattern="[a-z][a-z0-9_]{0,39}" value="${esc(a?.code ?? "")}" placeholder="ram_gb" ${a ? "disabled" : ""} data-testid="af-code">
      </label>
      <label>Одиниця <input name="unit" maxlength="20" value="${esc(a?.unit ?? "")}" placeholder="ГБ" data-testid="af-unit"></label>
      <label>Порядок <input name="position" type="number" step="1" value="${a?.position ?? 0}" data-testid="af-position"></label>
      <label class="toggle"><input type="checkbox" name="filterable" ${(a?.filterable ?? true) ? "checked" : ""} data-testid="af-filterable"><span>Фільтр у каталозі</span></label>`,
    onFormReady: (form, a) => {
      if (a) return;
      // Suggest a code from the name: "Оперативна пам'ять" → "operatyvna_pamiat"
      let manual = false;
      form.elements.code.addEventListener("input", () => { manual = form.elements.code.value !== ""; });
      form.elements.name.addEventListener("input", () => {
        if (manual) return;
        form.elements.code.value = slugify(form.elements.name.value)
          .replace(/-/g, "_").replace(/^[^a-z]+/, "").slice(0, 40);
      });
    },
    toBody: (data, editing) => {
      const body = {
        name: data.get("name").trim(),
        unit: data.get("unit").trim() || null,
        position: Number(data.get("position") || 0),
        filterable: data.get("filterable") === "on",
      };
      if (!editing) body.code = data.get("code").trim();
      return body;
    },
  });
}
