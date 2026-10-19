"""Catalog 2.0 in the browser: menu, category pages, filters, breadcrumbs, reviews."""

import re

from playwright.sync_api import Page, expect

from tests.conftest import CatalogFactory


def result_total(page: Page):
    return page.get_by_test_id("result-count")


def test_catalog_menu_leads_to_subcategory(page: Page, catalog: CatalogFactory):
    parent = catalog.category(icon="laptop")
    child = catalog.category(parent_id=parent["id"], icon="gamepad")
    product = catalog.product(category_id=child["id"])

    page.goto("/")
    page.get_by_test_id("catalog-button").click()
    menu = page.get_by_test_id("catalog-menu")
    expect(menu).to_be_visible()

    menu.locator(f"[data-testid=menu-root][data-slug='{parent['slug']}']").hover()
    menu.locator(f"[data-testid=menu-child][data-slug='{child['slug']}']").click()

    expect(menu).to_be_hidden()
    expect(page).to_have_url(re.compile(rf"#/c/{child['slug']}$"))
    expect(page.get_by_test_id("category-title")).to_have_text(child["name"])
    expect(page.get_by_test_id("product-card")).to_have_count(1)
    expect(page.get_by_test_id("product-card").first).to_have_attribute(
        "data-slug", product["slug"]
    )


def test_parent_category_lists_products_of_subcategories(page: Page, catalog: CatalogFactory):
    parent = catalog.category()
    first = catalog.category(parent_id=parent["id"])
    second = catalog.category(parent_id=parent["id"])
    catalog.product(category_id=first["id"])
    catalog.product(category_id=second["id"])

    page.goto(f"/#/c/{parent['slug']}")

    expect(page.get_by_test_id("subcategory")).to_have_count(2)
    expect(result_total(page)).to_have_attribute("data-total", "2")


def test_breadcrumbs_on_product_page(page: Page, catalog: CatalogFactory):
    parent = catalog.category()
    child = catalog.category(parent_id=parent["id"])
    product = catalog.product(category_id=child["id"])

    page.goto(f"/#/product/{product['slug']}")

    crumbs = page.get_by_test_id("breadcrumbs")
    expect(crumbs).to_contain_text(parent["name"])
    expect(crumbs).to_contain_text(child["name"])
    crumbs.get_by_test_id("crumb").filter(has_text=parent["name"]).click()
    expect(page.get_by_test_id("category-title")).to_have_text(parent["name"])


def test_filters_narrow_results_and_can_be_removed(page: Page, catalog: CatalogFactory):
    category = catalog.category()
    alpha = catalog.brand()
    beta = catalog.brand()
    ram = catalog.attribute("RAM", "GB")
    code = ram["code"]
    catalog.product(category_id=category["id"], brand_id=alpha["id"], specs={code: 8})
    catalog.product(category_id=category["id"], brand_id=alpha["id"], specs={code: 16})
    catalog.product(category_id=category["id"], brand_id=beta["id"], specs={code: 16})

    page.goto(f"/#/c/{category['slug']}")
    expect(result_total(page)).to_have_attribute("data-total", "3")

    # Brand filter
    page.locator(f"[data-testid=facet-brand][data-value='{alpha['slug']}']").check()
    expect(page).to_have_url(re.compile(rf"brand={alpha['slug']}"))
    expect(result_total(page)).to_have_attribute("data-total", "2")

    # The brand facet still offers the other brand, with its own count
    beta_box = page.locator(f"[data-testid=facet-brand][data-value='{beta['slug']}']")
    expect(beta_box.locator("xpath=..").locator(".count")).to_have_text("1")

    # Spec filter on top of it
    page.locator(f"[data-testid=facet-spec][data-code='{code}'][data-value='16']").check()
    expect(result_total(page)).to_have_attribute("data-total", "1")

    # Removing the brand chip keeps the spec filter
    page.locator(f"[data-testid=filter-chip][data-key=brand][data-value='{alpha['slug']}']").click()
    expect(result_total(page)).to_have_attribute("data-total", "2")

    page.get_by_test_id("filters-reset").click()
    expect(result_total(page)).to_have_attribute("data-total", "3")


def test_sorting_by_price(page: Page, catalog: CatalogFactory):
    category = catalog.category()
    cheap = catalog.product(category_id=category["id"], price="100.00")
    pricey = catalog.product(category_id=category["id"], price="900.00")

    page.goto(f"/#/c/{category['slug']}")
    page.get_by_test_id("sort-select").select_option("price_desc")

    cards = page.get_by_test_id("product-card")
    expect(cards.first).to_have_attribute("data-slug", pricey["slug"])
    expect(cards.last).to_have_attribute("data-slug", cheap["slug"])


def test_discount_is_shown_on_card_and_page(page: Page, catalog: CatalogFactory):
    product = catalog.product(price="750.00", old_price="1000.00")

    page.goto(f"/#/search?q={product['slug']}")
    card = page.get_by_test_id("product-card")
    expect(card).to_contain_text("−25%")

    card.get_by_test_id("product-name").click()
    expect(page.get_by_test_id("product-price")).to_have_attribute("data-amount", "750.00")
    expect(page.get_by_test_id("product-page")).to_contain_text("−25%")


def test_customer_leaves_and_edits_a_review(customer_page: Page, catalog: CatalogFactory):
    product = catalog.product()

    customer_page.goto(f"/#/product/{product['slug']}?tab=reviews")
    expect(customer_page.get_by_test_id("no-reviews")).to_be_visible()

    form = customer_page.get_by_test_id("review-form")
    form.locator("[data-testid=review-rating][data-value='4'] + label").click()
    customer_page.get_by_test_id("review-text").fill("Добрий ноутбук")
    customer_page.get_by_test_id("review-submit").click()

    review = customer_page.get_by_test_id("review")
    expect(review).to_have_count(1)
    expect(review).to_have_attribute("data-mine", "true")
    expect(review).to_have_attribute("data-rating", "4")
    expect(review).to_contain_text("Добрий ноутбук")
    expect(customer_page.get_by_test_id("tab-reviews")).to_have_text("Відгуки (1)")

    # Editing replaces the review instead of adding a second one
    form.locator("[data-testid=review-rating][data-value='5'] + label").click()
    customer_page.get_by_test_id("review-submit").click()
    expect(customer_page.get_by_test_id("flash")).to_have_text("Відгук оновлено.")
    expect(review).to_have_count(1)
    expect(review).to_have_attribute("data-rating", "5")


def test_guest_is_invited_to_log_in_to_review(page: Page, catalog: CatalogFactory):
    product = catalog.product()
    page.goto(f"/#/product/{product['slug']}?tab=reviews")
    expect(page.get_by_test_id("review-form")).to_have_count(0)
    expect(page.get_by_test_id("review-login-link")).to_be_visible()
