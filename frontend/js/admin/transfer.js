// CSV import and export of products.

import { api } from "../api.js";
import { icon } from "../icons.js";
import { invalidateCatalogMeta } from "../session.js";
import { esc, flash } from "../ui.js";
import { adminHead, adminLayout, busy } from "./common.js";

async function download(path) {
  const res = await api(path, { raw: true });
  const name = res.headers.get("content-disposition")?.match(/filename="([^"]+)"/)?.[1] ?? "products.csv";
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function report(r) {
  const verdict = r.errors.length
    ? `<p class="report-verdict bad" data-testid="import-verdict" data-ok="false">${icon("alert")} Знайдено помилки: ${r.errors.length}. Нічого не змінено — виправте файл і перевірте ще раз.</p>`
    : r.applied
      ? `<p class="report-verdict ok" data-testid="import-verdict" data-ok="true">Готово: створено ${r.created}, оновлено ${r.updated}.</p>`
      : `<p class="report-verdict ok" data-testid="import-verdict" data-ok="true">Файл у порядку: буде створено ${r.created}, оновлено ${r.updated}.</p>`;
  return `
    <section class="panel" data-testid="import-report" data-created="${r.created}" data-updated="${r.updated}" data-errors="${r.errors.length}" data-applied="${r.applied}">
      <h2>Результат${r.dry_run ? " перевірки" : ""}</h2>
      ${verdict}
      ${r.errors.length ? `
        <div class="table-wrap">
          <table class="table" data-testid="import-errors">
            <thead><tr><th class="num">Рядок</th><th>Slug</th><th>Помилка</th></tr></thead>
            <tbody>${r.errors.map((e) => `
              <tr data-testid="import-error" data-row="${e.row}"><td class="num">${e.row}</td><td><code>${esc(e.slug ?? "—")}</code></td><td>${esc(e.message)}</td></tr>`).join("")}
            </tbody>
          </table>
        </div>` : ""}
      ${r.dry_run && !r.errors.length && r.rows ? `<button class="btn btn-buy btn-lg" type="button" data-testid="import-apply">Застосувати зміни</button>` : ""}
    </section>`;
}

export async function adminTransfer(view) {
  view.innerHTML = adminLayout("import", `
    ${adminHead("Імпорт / експорт", "", "Масове редагування товарів у Excel або Google Sheets.")}

    <div class="admin-grid">
      <section class="panel">
        <h2>1. Вивантажити товари</h2>
        <p class="muted">Файл з усіма товарами: ціни, залишки, описи, характеристики. Відредагуйте його й завантажте назад.</p>
        <div class="form-row">
          <button class="btn" type="button" data-export="semicolon" data-testid="export-excel">${icon("download")} Для Excel</button>
          <button class="btn btn-ghost" type="button" data-export="comma" data-testid="export-csv">${icon("download")} CSV (кома)</button>
        </div>
      </section>

      <section class="panel">
        <h2>2. Завантажити зміни</h2>
        <form class="import-form" data-testid="import-form" novalidate>
          <label class="dropzone dropzone-wide" data-testid="import-dropzone">
            ${icon("upload", "icon icon-lg")}
            <span data-testid="import-file-name"><strong>Оберіть CSV-файл</strong><br><span class="muted small">або перетягніть сюди, до 5 МБ</span></span>
            <input type="file" name="file" accept=".csv,text/csv" data-testid="import-file" hidden>
          </label>
          <button class="btn btn-buy" type="submit" data-testid="import-check">Перевірити файл</button>
        </form>
      </section>
    </div>

    <div data-slot="report"></div>

    <details class="panel help" data-testid="import-help">
      <summary><h2>Як влаштований файл</h2></summary>
      <ul>
        <li>Колонки: <code>slug, name, category, brand, price, old_price, stock, is_active, description</code> і <code>spec.&lt;код&gt;</code> для кожної характеристики.</li>
        <li><code>category</code> і <code>brand</code> — це slug категорії та бренду.</li>
        <li>Рядок з існуючим slug оновлює товар, з новим — створює. Порожня назва чи ціна в оновленні = лишити як є.</li>
        <li>Можна лишити тільки потрібні колонки: <code>slug,price,stock</code> — і оновити лише ціни й залишки.</li>
        <li>Якщо є колонки <code>spec.*</code>, вони замінюють характеристики товару; порожня клітинка прибирає характеристику.</li>
        <li><code>is_active</code>: true/false або так/ні. Десяткова кома в цінах теж працює.</li>
        <li>Усе або нічого: якщо хоч один рядок з помилкою, не змінюється жоден.</li>
      </ul>
    </details>`);

  view.querySelectorAll("[data-export]").forEach((b) => b.addEventListener("click", async () => {
    try {
      await download(`/admin/products/export.csv?delimiter=${b.dataset.export}`);
    } catch (err) {
      flash(err.message, "error");
    }
  }));

  const form = view.querySelector("[data-testid=import-form]");
  const input = form.elements.file;
  const zone = view.querySelector("[data-testid=import-dropzone]");
  const slot = view.querySelector("[data-slot=report]");
  const showName = () => {
    view.querySelector("[data-testid=import-file-name]").innerHTML = input.files[0]
      ? `<strong>${esc(input.files[0].name)}</strong><br><span class="muted small">${Math.ceil(input.files[0].size / 1024)} КБ · натисніть, щоб замінити</span>`
      : "<strong>Оберіть CSV-файл</strong>";
    slot.innerHTML = "";
  };
  input.addEventListener("change", showName);
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("over"));
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("over");
    if (e.dataTransfer.files.length) {
      input.files = e.dataTransfer.files;
      showName();
    }
  });

  const send = async (dryRun) => {
    const data = new FormData();
    data.append("file", input.files[0]);
    const result = await api(`/admin/products/import?dry_run=${dryRun}`, { method: "POST", form: data });
    slot.innerHTML = report(result);
    if (result.applied) invalidateCatalogMeta();
    slot.querySelector("[data-testid=import-apply]")?.addEventListener("click", (e) =>
      busy(e.target.closest("section"), async () => {
        try { await send(false); } catch (err) { flash(err.message, "error"); }
      }));
  };

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!input.files.length) {
      flash("Спершу оберіть файл.", "error");
      return;
    }
    await busy(form, async () => {
      try { await send(true); } catch (err) { flash(err.message, "error"); }
    });
  });
}
