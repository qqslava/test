"""Admin panel in the browser: access, content management, orders, moderation, CSV."""

import base64
import re

from playwright.sync_api import Page, expect

from tests.conftest import (
    ADMIN_EMAIL,
    PASSWORD,
    Api,
    CatalogFactory,
    login_tokens,
    unique,
    wait_for_email,
)

# A real 1x1 PNG: the API checks file signatures, the browser actually renders it
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def image_file(name: str = "photo.png") -> dict:
    return {"name": name, "mimeType": "image/png", "buffer": PNG}


def confirm(page: Page) -> None:
    page.get_by_test_id("confirm-ok").click()


def row(page: Page, slug: str):
    return page.locator(f"[data-testid=admin-product-row][data-slug='{slug}']")


# --- Access ---


def test_guest_is_sent_to_login(page: Page):
    page.goto("/#/admin/products")
    expect(page).to_have_url(re.compile(r"#/login\?next="))


def test_customer_sees_no_admin_panel(customer_page: Page):
    customer_page.goto("/#/admin")
    expect(customer_page.get_by_test_id("admin-forbidden")).to_be_visible()
    expect(customer_page.get_by_test_id("nav-admin")).to_be_hidden()


def test_admin_link_in_header_opens_dashboard(admin_page: Page):
    admin_page.goto("/")
    admin_page.get_by_test_id("nav-admin").click()
    expect(admin_page.get_by_test_id("admin-title")).to_have_text("Overview")
    expect(admin_page.get_by_test_id("revenue-day")).to_have_count(14)


# --- Products ---


def test_create_product_with_specs_and_photo(admin_page: Page, catalog: CatalogFactory):
    category = catalog.category()
    brand = catalog.brand()
    ram = catalog.attribute("RAM", "GB")
    name = f"Test Laptop {unique('n')[-8:]}"

    admin_page.goto("/#/admin/products/new")
    admin_page.get_by_test_id("pf-name").fill(name)
    # Slug is transliterated from the Ukrainian name
    slug = admin_page.get_by_test_id("pf-slug").input_value()
    assert re.fullmatch(r"test-laptop-[a-z0-9-]+", slug), slug
    admin_page.get_by_test_id("pf-description").fill("First paragraph.\n\nSecond paragraph.")
    admin_page.get_by_test_id("pf-price").fill("750")
    admin_page.get_by_test_id("pf-old-price").fill("1000")
    expect(admin_page.get_by_test_id("pf-discount")).to_contain_text("−25%")
    admin_page.get_by_test_id("pf-stock").fill("4")
    admin_page.get_by_test_id("pf-category").select_option(str(category["id"]))
    admin_page.get_by_test_id("pf-brand").select_option(str(brand["id"]))
    admin_page.locator(f"[data-testid=spec-input][data-code='{ram['code']}']").fill("16")
    admin_page.get_by_test_id("pf-save").click()

    # After creating, the form switches to edit mode where photos can be added
    expect(admin_page).to_have_url(re.compile(rf"#/admin/products/{slug}$"))
    product = catalog.track_product(slug)
    assert product["specs"] == {ram["code"]: 16}  # typed as a number, so filters work
    assert (product["price"], product["old_price"], product["stock"]) == ("750.00", "1000.00", 4)

    admin_page.get_by_test_id("image-input").set_input_files(image_file())
    expect(admin_page.get_by_test_id("admin-image")).to_have_count(1)
    expect(admin_page.get_by_test_id("image-main")).to_be_visible()

    # The storefront shows it all
    admin_page.goto(f"/#/product/{slug}")
    expect(admin_page.get_by_test_id("product-title")).to_have_text(name)
    expect(admin_page.get_by_test_id("gallery-main")).to_be_visible()
    expect(admin_page.get_by_test_id("product-description").locator("p")).to_have_count(2)


def test_edit_description_and_price(admin_page: Page, catalog: CatalogFactory):
    product = catalog.product(price="1000.00")

    admin_page.goto(f"/#/admin/products/{product['slug']}")
    admin_page.get_by_test_id("pf-description").fill("Updated description")
    admin_page.get_by_test_id("pf-price").fill("899.50")
    admin_page.get_by_test_id("pf-save").click()
    expect(admin_page.get_by_test_id("flash")).to_have_text("Saved.")

    admin_page.goto(f"/#/product/{product['slug']}")
    expect(admin_page.get_by_test_id("product-price")).to_have_attribute("data-amount", "899.50")
    expect(admin_page.get_by_test_id("product-description")).to_have_text("Updated description")


def test_old_price_below_price_is_rejected(admin_page: Page, catalog: CatalogFactory):
    product = catalog.product(price="1000.00")
    admin_page.goto(f"/#/admin/products/{product['slug']}")
    admin_page.get_by_test_id("pf-old-price").fill("900")
    expect(admin_page.get_by_test_id("pf-discount")).to_have_attribute("data-invalid", "true")
    admin_page.get_by_test_id("pf-save").click()
    expect(admin_page.get_by_test_id("flash")).to_have_text("The old price must be higher than the new one.")


def test_reorder_photos_changes_main_image(admin_page: Page, catalog: CatalogFactory, admin: Api):
    product = catalog.product()
    for name in ("first.png", "second.png"):
        admin.post(
            f"/products/{product['id']}/images", expected=201, files={"file": (name, PNG, "image/png")}
        )
    second_id = admin.get(f"/products/{product['slug']}")["images"][1]["id"]

    admin_page.goto(f"/#/admin/products/{product['slug']}")
    images = admin_page.get_by_test_id("admin-image")
    expect(images).to_have_count(2)
    images.first.get_by_test_id("image-right").click()
    expect(images.first).to_have_attribute("data-id", str(second_id))

    assert admin.get(f"/products/{product['slug']}")["images"][0]["id"] == second_id


def test_delete_photo(admin_page: Page, catalog: CatalogFactory, admin: Api):
    product = catalog.product()
    admin.post(
        f"/products/{product['id']}/images", expected=201, files={"file": ("a.png", PNG, "image/png")}
    )
    admin_page.goto(f"/#/admin/products/{product['slug']}")
    admin_page.get_by_test_id("image-delete").click()
    confirm(admin_page)
    expect(admin_page.get_by_test_id("admin-image")).to_have_count(0)
    assert admin.get(f"/products/{product['slug']}")["images"] == []


def test_inline_stock_edit_and_hiding(admin_page: Page, catalog: CatalogFactory, admin: Api):
    product = catalog.product(stock=5)
    admin_page.goto(f"/#/admin/products?q={product['slug']}")
    line = row(admin_page, product["slug"])

    line.get_by_test_id("inline-stock").fill("0")
    line.get_by_test_id("inline-stock").press("Enter")
    expect(line.get_by_test_id("inline-stock")).to_have_attribute("data-level", "out")

    line.get_by_test_id("inline-active").uncheck()
    expect(line).to_have_attribute("data-active", "false")

    current = admin.get(f"/products/{product['slug']}")
    assert (current["stock"], current["is_active"]) == (0, False)
    # Hidden from the shop
    assert Api().http.get(f"/products/{product['slug']}").status_code == 404


def test_filters_find_hidden_products(admin_page: Page, catalog: CatalogFactory):
    category = catalog.category()
    shown = catalog.product(category_id=category["id"])
    hidden = catalog.product(category_id=category["id"], is_active=False)

    admin_page.goto(f"/#/admin/products?category={category['slug']}")
    expect(admin_page.get_by_test_id("admin-product-row")).to_have_count(2)
    admin_page.get_by_test_id("admin-filter-visibility").select_option("hidden")
    expect(admin_page).to_have_url(re.compile(r"visibility=hidden"))
    expect(admin_page.get_by_test_id("admin-product-row")).to_have_count(1)
    expect(row(admin_page, hidden["slug"])).to_be_visible()
    expect(row(admin_page, shown["slug"])).to_have_count(0)


def test_bulk_hide(admin_page: Page, catalog: CatalogFactory, admin: Api):
    category = catalog.category()
    a = catalog.product(category_id=category["id"])
    b = catalog.product(category_id=category["id"])

    admin_page.goto(f"/#/admin/products?category={category['slug']}")
    admin_page.get_by_test_id("select-all").check()
    expect(admin_page.get_by_test_id("bulk-count")).to_have_text("Selected: 2")
    admin_page.get_by_test_id("bulk-hide").click()
    expect(admin_page.locator("[data-testid=admin-product-row][data-active=false]")).to_have_count(2)
    assert not admin.get(f"/products/{a['slug']}")["is_active"]
    assert not admin.get(f"/products/{b['slug']}")["is_active"]


def test_duplicate_product_starts_hidden(admin_page: Page, catalog: CatalogFactory):
    product = catalog.product(price="1234.00")
    admin_page.goto(f"/#/admin/products/{product['slug']}")
    admin_page.get_by_test_id("product-duplicate").click()
    expect(admin_page.get_by_test_id("pf-price")).to_have_value("1234.00")
    expect(admin_page.get_by_test_id("pf-active")).not_to_be_checked()
    admin_page.get_by_test_id("pf-save").click()
    copy_slug = f"{product['slug']}-copy"
    expect(admin_page).to_have_url(re.compile(rf"#/admin/products/{copy_slug}$"))
    copy = catalog.track_product(copy_slug)
    assert copy["is_active"] is False


# --- Categories, brands, characteristics ---


def test_create_subcategory_shows_in_catalog_menu(admin_page: Page, catalog: CatalogFactory):
    parent = catalog.category()
    name = f"Subcategory {unique('c')[-8:]}"

    admin_page.goto("/#/admin/categories")
    admin_page.locator(f"[data-testid=category-row][data-slug='{parent['slug']}']").get_by_test_id(
        "category-add-child"
    ).click()
    expect(admin_page.get_by_test_id("cf-parent")).to_have_value(str(parent["id"]))
    admin_page.get_by_test_id("cf-name").fill(name)
    admin_page.locator("[data-testid=cf-icon][data-value=gamepad]").check(force=True)
    admin_page.get_by_test_id("cf-save").click()
    expect(admin_page.get_by_test_id("flash")).to_have_text("Category created.")

    slug = admin_page.locator("[data-testid=category-row]").filter(has_text=name).get_attribute(
        "data-slug"
    )
    child = catalog.track_category(slug)
    assert child["breadcrumbs"][-1]["id"] == parent["id"]
    assert child["icon"] == "gamepad"


def test_category_with_products_cannot_be_deleted(admin_page: Page, catalog: CatalogFactory):
    category = catalog.category()
    catalog.product(category_id=category["id"])
    admin_page.goto("/#/admin/categories")
    admin_page.locator(f"[data-testid=category-row][data-slug='{category['slug']}']").get_by_test_id(
        "category-delete"
    ).click()
    confirm(admin_page)
    expect(admin_page.get_by_test_id("flash")).to_contain_text("has products")


def test_brand_create_edit_delete(admin_page: Page, admin: Api):
    name = f"Brand {unique('b')[-8:]}"
    admin_page.goto("/#/admin/brands")
    admin_page.get_by_test_id("bf-name").fill(name)
    slug = admin_page.get_by_test_id("bf-slug").input_value()
    admin_page.get_by_test_id("brand-save").click()

    brand_row = admin_page.locator(f"[data-testid=brand-row][data-key='{slug}']")
    expect(brand_row).to_be_visible()
    brand_row.get_by_test_id("brand-edit").click()
    admin_page.get_by_test_id("bf-name").fill(f"{name} Pro")
    admin_page.get_by_test_id("brand-save").click()
    expect(brand_row).to_contain_text(f"{name} Pro")

    brand_row.get_by_test_id("brand-delete").click()
    confirm(admin_page)
    expect(brand_row).to_have_count(0)
    assert all(b["slug"] != slug for b in admin.get("/brands"))


def test_new_characteristic_appears_in_product_form(admin_page: Page, admin: Api):
    name = f"Warranty {unique('a')[-6:]}"
    admin_page.goto("/#/admin/attributes")
    admin_page.get_by_test_id("af-name").fill(name)
    code = admin_page.get_by_test_id("af-code").input_value()
    assert re.fullmatch(r"warranty_[a-z0-9_]+", code), code
    admin_page.get_by_test_id("af-unit").fill("mo")
    admin_page.get_by_test_id("attribute-save").click()
    expect(admin_page.locator(f"[data-testid=attribute-row][data-key='{code}']")).to_be_visible()
    try:
        admin_page.goto("/#/admin/products/new")
        expect(admin_page.locator(f"[data-testid=spec-field][data-code='{code}']")).to_contain_text(name)
    finally:
        attribute = next(a for a in admin.get("/attributes") if a["code"] == code)
        admin.delete(f"/attributes/{attribute['id']}", expected=204)


# --- Orders ---


def _order_for(customer: dict, catalog: CatalogFactory) -> dict:
    product = catalog.product(stock=5)
    customer["api"].put(f"/cart/items/{product['id']}", json={"quantity": 1})
    return customer["api"].post(
        "/orders",
        expected=201,
        json={"contact_name": "Admin Test", "phone": "+380501234567", "shipping_address": "Uman, 1"},
    )


def test_order_goes_through_statuses_and_customer_is_emailed(
    admin_page: Page, customer: dict, catalog: CatalogFactory
):
    order = _order_for(customer, catalog)

    admin_page.goto(f"/#/admin/orders?q={customer['email']}")
    rows = admin_page.get_by_test_id("admin-order-row")
    expect(rows).to_have_count(1)
    rows.first.get_by_test_id("admin-order-link").click()
    expect(admin_page.get_by_test_id("admin-order-email")).to_have_text(customer["email"])

    card = admin_page.get_by_test_id("admin-order")
    admin_page.get_by_test_id("order-action-paid").click()
    expect(card).to_have_attribute("data-status", "paid")
    admin_page.get_by_test_id("order-action-shipped").click()
    expect(card).to_have_attribute("data-status", "shipped")
    expect(admin_page.get_by_test_id("order-action-cancelled")).to_have_count(0)  # too late

    wait_for_email(customer["email"], f"Order #{order['id']} has shipped")


def test_cancelling_an_order_asks_first(admin_page: Page, customer: dict, catalog: CatalogFactory):
    order = _order_for(customer, catalog)
    admin_page.goto(f"/#/admin/orders/{order['id']}")
    admin_page.get_by_test_id("order-action-cancelled").click()
    admin_page.get_by_test_id("confirm-cancel").click()
    expect(admin_page.get_by_test_id("admin-order")).to_have_attribute("data-status", "pending")
    admin_page.get_by_test_id("order-action-cancelled").click()
    confirm(admin_page)
    expect(admin_page.get_by_test_id("admin-order")).to_have_attribute("data-status", "cancelled")


# --- Reviews and customers ---


def test_moderator_deletes_a_review(admin_page: Page, customer: dict, catalog: CatalogFactory):
    product = catalog.product()
    spam = f"spam {unique('r')}"
    customer["api"].put(
        f"/products/{product['slug']}/reviews/mine",
        expected=201,
        json={"rating": 1, "text": spam},
    )

    admin_page.goto(f"/#/admin/reviews?q={spam}")
    review = admin_page.get_by_test_id("admin-review")
    expect(review).to_have_count(1)
    review.get_by_test_id("admin-review-delete").click()
    confirm(admin_page)
    expect(review).to_have_count(0)
    assert Api().get(f"/products/{product['slug']}")["rating_count"] == 0


def test_blocked_customer_loses_access(admin_page: Page, customer: dict):
    admin_page.goto(f"/#/admin/users?q={customer['email']}")
    user_row = admin_page.locator(f"[data-testid=admin-user-row][data-email='{customer['email']}']")
    user_row.get_by_test_id("user-toggle-active").click()
    confirm(admin_page)
    expect(user_row).to_have_attribute("data-active", "false")

    assert customer["api"].http.get("/users/me").status_code == 401
    resp = Api().http.post("/auth/login", data={"username": customer["email"], "password": PASSWORD})
    assert resp.status_code in (401, 403)

    # Unblock: they can log in again
    user_row.get_by_test_id("user-toggle-active").click()
    confirm(admin_page)
    expect(user_row).to_have_attribute("data-active", "true")
    login_tokens(customer["email"], PASSWORD)


def test_admin_cannot_block_themselves(admin_page: Page):
    admin_page.goto("/#/admin/users?role=admin")
    me = admin_page.locator(f"[data-testid=admin-user-row][data-email='{ADMIN_EMAIL}']")
    expect(me).to_contain_text("that's you")
    expect(me.get_by_test_id("user-toggle-active")).to_have_count(0)


# --- CSV ---


def _csv_file(text: str) -> dict:
    return {"name": "products.csv", "mimeType": "text/csv", "buffer": text.encode()}


def test_csv_import_checks_first_then_applies(admin_page: Page, catalog: CatalogFactory, admin: Api):
    product = catalog.product(price="1000.00", stock=1)
    admin_page.goto("/#/admin/import")

    # A broken file: nothing is written, errors point at the rows
    admin_page.get_by_test_id("import-file").set_input_files(
        _csv_file(f"slug,price\n{product['slug']},abc\n")
    )
    admin_page.get_by_test_id("import-check").click()
    expect(admin_page.get_by_test_id("import-verdict")).to_have_attribute("data-ok", "false")
    expect(admin_page.get_by_test_id("import-error")).to_have_attribute("data-row", "2")
    expect(admin_page.get_by_test_id("import-apply")).to_have_count(0)

    # A good one: check, then apply
    admin_page.get_by_test_id("import-file").set_input_files(
        _csv_file(f"slug;price;stock\n{product['slug']};849,99;12\n")
    )
    admin_page.get_by_test_id("import-check").click()
    report = admin_page.get_by_test_id("import-report")
    expect(report).to_have_attribute("data-updated", "1")
    assert admin.get(f"/products/{product['slug']}")["price"] == "1000.00"  # dry run only

    admin_page.get_by_test_id("import-apply").click()
    expect(report).to_have_attribute("data-applied", "true")
    updated = admin.get(f"/products/{product['slug']}")
    assert (updated["price"], updated["stock"]) == ("849.99", 12)


def test_csv_export_downloads_a_file(admin_page: Page, catalog: CatalogFactory):
    product = catalog.product()
    admin_page.goto("/#/admin/import")
    with admin_page.expect_download() as info:
        admin_page.get_by_test_id("export-excel").click()
    download = info.value
    assert re.fullmatch(r"products-\d{4}-\d{2}-\d{2}\.csv", download.suggested_filename)
    content = open(download.path(), encoding="utf-8-sig").read()
    assert content.startswith("slug;name;category")
    assert product["slug"] in content
