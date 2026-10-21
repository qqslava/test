// Entry point: header (catalog menu, search), router.

import { adminRoutes } from "./admin/index.js";
import { icon } from "./icons.js";
import { getCatalogMeta, logout, refreshHeader } from "./session.js";
import { clearFlash, emptyState, esc, plural } from "./ui.js";
import { viewLogin, viewRegister } from "./views/account.js";
import { viewCart } from "./views/cart.js";
import { viewCategory, viewHome, viewSearch } from "./views/catalog.js";
import { viewOrder, viewOrders } from "./views/orders.js";
import { viewProduct } from "./views/product.js";

const root = document.getElementById("view");

// ---------- Header icons ----------

document.querySelectorAll("[data-icon]").forEach((el) => {
  el.insertAdjacentHTML("afterbegin", icon(el.dataset.icon));
});

document.querySelector("[data-testid=nav-logout]").addEventListener("click", () => logout());

// ---------- Search ----------

const searchForm = document.querySelector("[data-testid=search-form]");
const searchInput = document.querySelector("[data-testid=search-input]");
searchForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const q = searchInput.value.trim();
  location.hash = q ? `#/search?q=${encodeURIComponent(q)}` : "#/search";
});

// ---------- Catalog mega menu ----------

const menuButton = document.querySelector("[data-testid=catalog-button]");
const menu = document.querySelector("[data-testid=catalog-menu]");

function showBranch(slug, tree) {
  const node = tree.find((n) => n.slug === slug) ?? tree[0];
  menu.querySelectorAll("[data-testid=menu-root]").forEach((a) => {
    a.toggleAttribute("aria-current", a.dataset.slug === node.slug);
  });
  menu.querySelector(".menu-branch").innerHTML = `
    <a class="menu-branch-title" data-testid="menu-branch-link" data-slug="${esc(node.slug)}" href="#/c/${esc(node.slug)}">${esc(node.name)} ${icon("chevron", "icon icon-xs")}</a>
    <div class="menu-children">
      ${node.children.map((c) => `
        <a href="#/c/${esc(c.slug)}" data-testid="menu-child" data-slug="${esc(c.slug)}">
          <span class="tile-icon">${icon(c.icon)}</span>
          <span><strong>${esc(c.name)}</strong><small>${c.product_count} товар${plural(c.product_count, "", "и", "ів")}</small></span>
        </a>`).join("")}
    </div>`;
}

async function openMenu() {
  const { tree } = await getCatalogMeta();
  menu.innerHTML = `
    <div class="menu-roots">
      ${tree.map((c) => `
        <a href="#/c/${esc(c.slug)}" data-testid="menu-root" data-slug="${esc(c.slug)}">
          ${icon(c.icon)}<span>${esc(c.name)}</span>${icon("chevron", "icon icon-xs chev")}
        </a>`).join("")}
    </div>
    <div class="menu-branch"></div>`;
  showBranch(tree[0]?.slug, tree);
  menu.querySelectorAll("[data-testid=menu-root]").forEach((a) => {
    a.addEventListener("mouseenter", () => showBranch(a.dataset.slug, tree));
    a.addEventListener("focus", () => showBranch(a.dataset.slug, tree));
  });
  menu.hidden = false;
  menuButton.setAttribute("aria-expanded", "true");
  document.body.classList.add("menu-open");
}

function closeMenu() {
  menu.hidden = true;
  menuButton.setAttribute("aria-expanded", "false");
  document.body.classList.remove("menu-open");
}

menuButton.addEventListener("click", () => (menu.hidden ? openMenu() : closeMenu()));
menu.addEventListener("click", (e) => { if (e.target.closest("a")) closeMenu(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });
document.addEventListener("click", (e) => {
  if (!menu.hidden && !menu.contains(e.target) && !menuButton.contains(e.target)) closeMenu();
});

// ---------- Router ----------

const routes = [
  [/^\/$/, (el) => viewHome(el)],
  [/^\/c\/([^/]+)$/, (el, m, params) => viewCategory(el, decodeURIComponent(m[1]), params)],
  [/^\/search$/, (el, m, params) => viewSearch(el, params)],
  [/^\/product\/([^/]+)$/, (el, m, params) => viewProduct(el, decodeURIComponent(m[1]), params)],
  [/^\/login$/, (el, m, params) => viewLogin(el, params)],
  [/^\/register$/, (el, m, params) => viewRegister(el, params)],
  [/^\/cart$/, (el) => viewCart(el)],
  [/^\/orders$/, (el) => viewOrders(el)],
  [/^\/orders\/(\d+)$/, (el, m) => viewOrder(el, m[1])],
  ...adminRoutes,
];

let latestRender = 0;

async function render() {
  // Each render draws into its own detached element and is mounted only if no newer
  // navigation started meanwhile. Otherwise a slow, stale render could finish last and
  // overwrite the page the user has already moved to.
  const ticket = ++latestRender;
  const target = document.createElement("div");
  const [path, query = ""] = (location.hash.slice(1) || "/").split("?");
  const params = new URLSearchParams(query);
  root.setAttribute("aria-busy", "true");
  root.dataset.ready = "false";
  closeMenu();
  searchInput.value = path === "/search" ? params.get("q") ?? "" : searchInput.value;

  try {
    const route = routes.find(([pattern]) => pattern.test(path));
    if (route) {
      await route[1](target, path.match(route[0]), params);
    } else {
      target.innerHTML = emptyState("Сторінку не знайдено.", `<a class="btn" href="#/">На головну</a>`);
    }
  } catch (err) {
    target.innerHTML = `<div class="empty" data-testid="load-error">Не вдалося завантажити сторінку: ${esc(err.message)}</div>`;
  }

  if (ticket !== latestRender) return; // a newer navigation owns the page now
  root.replaceChildren(target);
  document.body.classList.toggle("is-admin", path.startsWith("/admin"));
  root.removeAttribute("aria-busy");
  root.dataset.ready = "true";
}

let lastPath = null;
window.addEventListener("hashchange", () => {
  if (document.querySelector("[data-testid=flash]").dataset.kind === "error") clearFlash();
  // Scroll up when moving to another page, but not when only filters/tabs change
  const path = location.hash.split("?")[0];
  if (path !== lastPath) window.scrollTo({ top: 0 });
  lastPath = path;
  render();
});

// Screens that changed data (admin bulk actions) ask for a fresh render of the same URL
window.addEventListener("app:rerender", () => render());

lastPath = location.hash.split("?")[0];
refreshHeader().then(render);
