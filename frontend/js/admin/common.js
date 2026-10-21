// Building blocks shared by all admin screens: layout, pager, confirm dialog, slugs.

import { icon } from "../icons.js";
import { esc, queryString } from "../ui.js";

export const PAGE_SIZE = 20;

const SECTIONS = [
  ["", "Огляд", "dashboard"],
  ["products", "Товари", "box"],
  ["categories", "Категорії", "layers"],
  ["brands", "Бренди", "tag"],
  ["attributes", "Характеристики", "list"],
  ["orders", "Замовлення", "orders"],
  ["reviews", "Відгуки", "comment"],
  ["users", "Клієнти", "users"],
  ["import", "Імпорт / експорт", "file"],
];

// Wraps a screen in the admin layout. `section` is the sidebar item to highlight.
export function adminLayout(section, content) {
  return `
    <div class="admin" data-testid="admin">
      <nav class="admin-nav" aria-label="Адмінка" data-testid="admin-nav">
        <p class="admin-nav-title">Адмінка</p>
        ${SECTIONS.map(([key, label, ic]) => `
          <a href="#/admin${key ? `/${key}` : ""}" data-testid="admin-nav-${key || "dashboard"}"
            ${key === section ? 'aria-current="page"' : ""}>${icon(ic)}<span>${label}</span></a>`).join("")}
        <a href="#/" class="admin-nav-back" data-testid="admin-nav-shop">${icon("arrowLeft")}<span>До магазину</span></a>
      </nav>
      <div class="admin-main">${content}</div>
    </div>`;
}

export function adminHead(title, actions = "", lead = "") {
  return `
    <header class="admin-head">
      <div>
        <h1 data-testid="admin-title">${title}</h1>
        ${lead ? `<p class="lead">${lead}</p>` : ""}
      </div>
      ${actions ? `<div class="admin-actions">${actions}</div>` : ""}
    </header>`;
}

// Numbered pager that rewrites the `page` param of the current admin URL
export function adminPager(total, page, basePath, params) {
  const pages = Math.ceil(total / PAGE_SIZE);
  if (pages <= 1) return "";
  const link = (n) => `#${basePath}?${queryString({ ...Object.fromEntries(params), page: n > 1 ? n : "" })}`;
  // Long lists: first, last and a window around the current page
  const shown = Array.from({ length: pages }, (_, i) => i + 1)
    .filter((n) => n === 1 || n === pages || Math.abs(n - page) <= 2);
  let prev = 0;
  const parts = [];
  for (const n of shown) {
    if (n - prev > 1) parts.push(`<span class="pager-gap">…</span>`);
    parts.push(`<a href="${link(n)}" data-testid="admin-page" data-page="${n}" ${n === page ? 'aria-current="page"' : ""}>${n}</a>`);
    prev = n;
  }
  return `<nav class="pager admin-pager" aria-label="Сторінки" data-testid="admin-pager">${parts.join("")}</nav>`;
}

export function pageFromParams(params) {
  const page = Number(params.get("page") ?? 1);
  return Number.isInteger(page) && page > 0 ? page : 1;
}

// Applies filter-form values to the URL, so filters survive reloads and back/forward
export function bindFilterForm(form, basePath) {
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    location.hash = `#${basePath}?${queryString(values)}`;
  });
  form.querySelectorAll("select").forEach((s) => s.addEventListener("change", () => form.requestSubmit()));
}

// Native <dialog>: resolves true on confirm, false on cancel/Escape
export function confirmDialog(message, { ok = "Видалити", danger = true } = {}) {
  return new Promise((resolve) => {
    const dialog = document.createElement("dialog");
    dialog.className = "confirm";
    dialog.dataset.testid = "confirm-dialog";
    dialog.innerHTML = `
      <form method="dialog">
        <p>${esc(message)}</p>
        <div class="form-row">
          <button class="btn ${danger ? "btn-danger" : "btn-buy"}" value="ok" data-testid="confirm-ok">${esc(ok)}</button>
          <button class="btn btn-ghost" value="cancel" data-testid="confirm-cancel">Скасувати</button>
        </div>
      </form>`;
    document.body.append(dialog);
    dialog.addEventListener("close", () => {
      resolve(dialog.returnValue === "ok");
      dialog.remove();
    });
    dialog.showModal();
  });
}

// Ukrainian → latin per the official 2010 transliteration, then a URL-safe slug
const TRANSLIT = {
  а: "a", б: "b", в: "v", г: "h", ґ: "g", д: "d", е: "e", є: "ie", ж: "zh", з: "z", и: "y",
  і: "i", ї: "i", й: "i", к: "k", л: "l", м: "m", н: "n", о: "o", п: "p", р: "r", с: "s",
  т: "t", у: "u", ф: "f", х: "kh", ц: "ts", ч: "ch", ш: "sh", щ: "shch", ь: "", ю: "iu",
  я: "ia", "'": "", "ʼ": "", "’": "", ы: "y", э: "e", ё: "e", ъ: "",
};

export function slugify(text) {
  return String(text)
    .toLowerCase()
    .split("")
    .map((c) => TRANSLIT[c] ?? c)
    .join("")
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 120);
}

// Fills `slugInput` from `nameInput` until the user edits the slug by hand
export function autoSlug(nameInput, slugInput) {
  let manual = Boolean(slugInput.value);
  slugInput.addEventListener("input", () => { manual = slugInput.value !== ""; });
  nameInput.addEventListener("input", () => {
    if (!manual) slugInput.value = slugify(nameInput.value);
  });
}

export const dateTime = (iso) =>
  new Date(iso).toLocaleString("uk-UA", { dateStyle: "medium", timeStyle: "short" });

export const STATUS_LABELS = {
  pending: "Очікує оплати",
  paid: "Оплачено",
  shipped: "Відправлено",
  completed: "Виконано",
  cancelled: "Скасовано",
};

export const statusBadge = (status) =>
  `<span class="status" data-status="${esc(status)}" data-testid="order-status">${STATUS_LABELS[status] ?? esc(status)}</span>`;

// Category tree → flat list with depth, for <select>s and indented tables
export function flattenTree(tree, depth = 0, out = []) {
  for (const node of tree) {
    out.push({ ...node, depth });
    flattenTree(node.children, depth + 1, out);
  }
  return out;
}

// <option>s of the category tree, indented by depth. `by` picks the value: id or slug
export function categoryOptions(tree, selected, { empty = "", by = "id", exclude = null } = {}) {
  return (empty ? `<option value="">${esc(empty)}</option>` : "")
    + flattenTree(tree)
      .filter((c) => !exclude || !exclude(c))
      .map((c) => `
        <option value="${esc(c[by])}" ${String(c[by]) === String(selected) ? "selected" : ""}>${"— ".repeat(c.depth)}${esc(c.name)}</option>`)
      .join("");
}

// Disables a form while a request runs, so double clicks don't send twice
export async function busy(form, task) {
  const controls = form.querySelectorAll("button, input, select, textarea");
  controls.forEach((c) => { c.dataset.wasDisabled = c.disabled; c.disabled = true; });
  form.setAttribute("aria-busy", "true");
  try {
    return await task();
  } finally {
    controls.forEach((c) => { c.disabled = c.dataset.wasDisabled === "true"; delete c.dataset.wasDisabled; });
    form.removeAttribute("aria-busy");
  }
}
