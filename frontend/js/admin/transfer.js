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
    ? `<p class="report-verdict bad" data-testid="import-verdict" data-ok="false">${icon("alert")} Errors found: ${r.errors.length}. Nothing was changed — fix the file and check it again.</p>`
    : r.applied
      ? `<p class="report-verdict ok" data-testid="import-verdict" data-ok="true">Done: ${r.created} created, ${r.updated} updated.</p>`
      : `<p class="report-verdict ok" data-testid="import-verdict" data-ok="true">The file is fine: ${r.created} will be created, ${r.updated} updated.</p>`;
  return `
    <section class="panel" data-testid="import-report" data-created="${r.created}" data-updated="${r.updated}" data-errors="${r.errors.length}" data-applied="${r.applied}">
      <h2>${r.dry_run ? "Check result" : "Result"}</h2>
      ${verdict}
      ${r.errors.length ? `
        <div class="table-wrap">
          <table class="table" data-testid="import-errors">
            <thead><tr><th class="num">Row</th><th>Slug</th><th>Error</th></tr></thead>
            <tbody>${r.errors.map((e) => `
              <tr data-testid="import-error" data-row="${e.row}"><td class="num">${e.row}</td><td><code>${esc(e.slug ?? "—")}</code></td><td>${esc(e.message)}</td></tr>`).join("")}
            </tbody>
          </table>
        </div>` : ""}
      ${r.dry_run && !r.errors.length && r.rows ? `<button class="btn btn-buy btn-lg" type="button" data-testid="import-apply">Apply changes</button>` : ""}
    </section>`;
}

export async function adminTransfer(view) {
  view.innerHTML = adminLayout("import", `
    ${adminHead("Import / export", "", "Bulk-edit products in Excel or Google Sheets.")}

    <div class="admin-grid">
      <section class="panel">
        <h2>1. Export products</h2>
        <p class="muted">A file with every product: prices, stock, descriptions, characteristics. Edit it and upload it back.</p>
        <div class="form-row">
          <button class="btn" type="button" data-export="semicolon" data-testid="export-excel">${icon("download")} For Excel</button>
          <button class="btn btn-ghost" type="button" data-export="comma" data-testid="export-csv">${icon("download")} CSV (comma)</button>
        </div>
      </section>

      <section class="panel">
        <h2>2. Upload changes</h2>
        <form class="import-form" data-testid="import-form" novalidate>
          <label class="dropzone dropzone-wide" data-testid="import-dropzone">
            ${icon("upload", "icon icon-lg")}
            <span data-testid="import-file-name"><strong>Choose a CSV file</strong><br><span class="muted small">or drop it here, up to 5 MB</span></span>
            <input type="file" name="file" accept=".csv,text/csv" data-testid="import-file" hidden>
          </label>
          <button class="btn btn-buy" type="submit" data-testid="import-check">Check file</button>
        </form>
      </section>
    </div>

    <div data-slot="report"></div>

    <details class="panel help" data-testid="import-help">
      <summary><h2>File format</h2></summary>
      <ul>
        <li>Columns: <code>slug, name, category, brand, price, old_price, stock, is_active, description</code> and <code>spec.&lt;code&gt;</code> for each characteristic.</li>
        <li><code>category</code> and <code>brand</code> are the category and brand slugs.</li>
        <li>A row with an existing slug updates the product, a new slug creates one. An empty name or price in an update means “keep as is”.</li>
        <li>You can keep only the columns you need: <code>slug,price,stock</code> updates just prices and stock.</li>
        <li>If there are <code>spec.*</code> columns, they replace the product's characteristics; an empty cell removes one.</li>
        <li><code>is_active</code>: true/false or yes/no. A decimal comma in prices works too.</li>
        <li>All or nothing: if even one row has an error, no rows are changed.</li>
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
      ? `<strong>${esc(input.files[0].name)}</strong><br><span class="muted small">${Math.ceil(input.files[0].size / 1024)} KB · click to replace</span>`
      : "<strong>Choose a CSV file</strong>";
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
      flash("Choose a file first.", "error");
      return;
    }
    await busy(form, async () => {
      try { await send(true); } catch (err) { flash(err.message, "error"); }
    });
  });
}
