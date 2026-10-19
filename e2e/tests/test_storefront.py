import re

from playwright.sync_api import Page, expect

from tests.conftest import PASSWORD, Api, stock_of, unique, wait_for_email


def search(page: Page, text: str) -> None:
    page.get_by_test_id("search-input").fill(text)
    page.get_by_test_id("search-input").press("Enter")


def checkout_form(page: Page, phone: str = "+380501234567") -> None:
    page.get_by_test_id("checkout-name").fill("Тест Покупець")
    page.get_by_test_id("checkout-phone").fill(phone)
    page.get_by_test_id("checkout-address").fill("Умань, відділення 1")


# --- Browsing as a guest ---


def test_guest_can_find_a_product(page: Page, make_product):
    product = make_product()
    page.goto("/")

    search(page, product["name"])

    rows = page.get_by_test_id("product-card")
    expect(rows).to_have_count(1)
    expect(rows.first).to_have_attribute("data-slug", product["slug"])
    # data-amount is the raw API value; the visible text is locale-formatted ("1 500,00 грн")
    expect(rows.first.get_by_test_id("product-price")).to_have_attribute("data-amount", "1500.00")


def test_search_with_no_results_explains_what_to_do(page: Page):
    page.goto("/")
    search(page, unique("nothing-like-this"))
    expect(page.get_by_test_id("empty-state")).to_be_visible()


def test_out_of_stock_product_cannot_be_added(page: Page, make_product):
    product = make_product(stock=0)
    page.goto(f"/#/product/{product['slug']}")
    expect(page.get_by_test_id("add-to-cart")).to_be_disabled()
    expect(page.get_by_test_id("product-stock")).to_have_attribute("data-stock", "0")


def test_guest_is_asked_to_log_in_before_adding_to_cart(page: Page, make_product):
    product = make_product()
    page.goto(f"/#/product/{product['slug']}")
    page.get_by_test_id("add-to-cart").click()
    expect(page).to_have_url(re.compile(r"#/login\?next="))


# --- Auth ---


def test_wrong_password_shows_a_clear_error(page: Page, customer):
    page.goto("/#/login")
    page.get_by_test_id("login-email").fill(customer["email"])
    page.get_by_test_id("login-password").fill("not-the-password")
    page.get_by_test_id("login-submit").click()

    expect(page.get_by_test_id("flash")).to_have_text("Невірний email або пароль.")
    expect(page.get_by_test_id("user-email")).to_be_hidden()


def test_login_returns_to_the_page_you_came_from(page: Page, customer):
    page.goto("/#/cart")  # needs login -> redirected
    expect(page).to_have_url(re.compile(r"#/login"))
    page.get_by_test_id("login-email").fill(customer["email"])
    page.get_by_test_id("login-password").fill(PASSWORD)
    page.get_by_test_id("login-submit").click()

    expect(page).to_have_url(re.compile(r"#/cart$"))
    expect(page.get_by_test_id("user-email")).to_have_text(customer["email"])


def test_searching_right_after_registration_is_not_overridden(page: Page, make_product):
    """Regression: the post-registration redirect used to land after the header already
    showed the user as logged in, throwing them from search results back to the home page."""
    product = make_product()
    held = []  # hold the cart request so the redirect is guaranteed to be late
    page.route("**/api/cart", lambda route: held.append(route))

    page.goto("/#/register")
    page.get_by_test_id("register-email").fill(f"{unique('race')}@example.com")
    page.get_by_test_id("register-password").fill(PASSWORD)
    page.get_by_test_id("register-submit").click()
    expect(page.get_by_test_id("user-email")).to_be_visible()

    search(page, product["name"])
    expect(page).to_have_url(re.compile(r"#/search\?q="))

    # Release the held request: the delayed redirect would fire now
    for route in held:
        route.continue_()
    page.unroute("**/api/cart")
    # The flash is shown right before the redirect decision, so it marks "redirect done"
    expect(page.get_by_test_id("flash")).to_have_text("Акаунт створено.")

    expect(page).to_have_url(re.compile(r"#/search\?q="))
    expect(page.get_by_test_id("product-card")).to_have_count(1)


# --- The main journey ---


def test_full_purchase_journey(page: Page, make_product):
    """New visitor registers, finds a laptop, buys two, and gets the confirmation email."""
    product = make_product(price="1500.00", stock=5)
    email = f"{unique('journey')}@example.com"

    # Register
    page.goto("/#/register")
    page.get_by_test_id("register-name").fill("Тест Покупець")
    page.get_by_test_id("register-email").fill(email)
    page.get_by_test_id("register-password").fill(PASSWORD)
    page.get_by_test_id("register-submit").click()
    expect(page.get_by_test_id("user-email")).to_have_text(email)

    # Find and add to cart twice
    search(page, product["name"])
    expect(page.get_by_test_id("product-card")).to_have_count(1)
    page.get_by_test_id("product-name").click()
    expect(page.get_by_test_id("product-title")).to_have_text(product["name"])
    page.get_by_test_id("add-to-cart").click()
    expect(page.get_by_test_id("cart-count")).to_have_text("1")
    page.get_by_test_id("add-to-cart").click()
    expect(page.get_by_test_id("cart-count")).to_have_text("2")

    # Cart shows the right total
    page.get_by_test_id("nav-cart").click()
    expect(page.get_by_test_id("cart-line")).to_have_count(1)
    expect(page.get_by_test_id("cart-total")).to_have_attribute("data-amount", "3000.00")

    # Checkout
    checkout_form(page)
    page.get_by_test_id("checkout-submit").click()

    expect(page).to_have_url(re.compile(r"#/orders/\d+$"))
    expect(page.get_by_test_id("order-status")).to_have_attribute("data-status", "pending")
    expect(page.get_by_test_id("order-total")).to_have_attribute("data-amount", "3000.00")
    expect(page.get_by_test_id("cart-count")).to_have_text("0")
    order_id = page.url.rsplit("/", 1)[1]

    # Stock is reserved...
    assert stock_of(product["slug"]) == 3
    # ...and the email went all the way through RabbitMQ, the worker and SMTP
    message = wait_for_email(email, f"Order #{order_id} received")
    assert product["name"] in message["Text"]


def test_customer_cancels_order_and_stock_returns(customer_page: Page, customer, make_product):
    product = make_product(stock=5)
    buyer: Api = customer["api"]
    buyer.put(f"/cart/items/{product['id']}", json={"quantity": 2})
    order = buyer.post(
        "/orders",
        expected=201,
        json={
            "contact_name": "Тест",
            "phone": "+380501234567",
            "shipping_address": "Умань, відділення 1",
        },
    )
    assert stock_of(product["slug"]) == 3

    customer_page.goto(f"/#/orders/{order['id']}")
    customer_page.get_by_test_id("cancel-order").click()

    expect(customer_page.get_by_test_id("order-status")).to_have_attribute(
        "data-status", "cancelled"
    )
    expect(customer_page.get_by_test_id("cancel-order")).to_have_count(0)
    assert stock_of(product["slug"]) == 5
    wait_for_email(customer["email"], f"Order #{order['id']} cancelled")


def test_checkout_is_blocked_when_stock_runs_out(
    customer_page: Page, customer, admin: Api, make_product
):
    product = make_product(stock=5)
    customer["api"].put(f"/cart/items/{product['id']}", json={"quantity": 3})
    # Someone else bought most of it while the item sat in the cart
    admin.patch(f"/products/{product['id']}", json={"stock": 1})

    customer_page.goto("/#/cart")

    expect(customer_page.get_by_test_id("line-issue")).to_be_visible()
    expect(customer_page.get_by_test_id("checkout-submit")).to_be_disabled()

    # Fixing the quantity unblocks checkout
    customer_page.get_by_test_id("line-qty").fill("1")
    customer_page.get_by_test_id("line-qty").press("Enter")
    customer_page.get_by_test_id("line-qty").blur()
    expect(customer_page.get_by_test_id("checkout-submit")).to_be_enabled()


def test_invalid_phone_does_not_place_an_order(customer_page: Page, customer, make_product):
    product = make_product()
    customer["api"].put(f"/cart/items/{product['id']}", json={"quantity": 1})

    customer_page.goto("/#/cart")
    checkout_form(customer_page, phone="0501234567")
    customer_page.get_by_test_id("checkout-submit").click()

    expect(customer_page).to_have_url(re.compile(r"#/cart$"))
    is_valid = customer_page.get_by_test_id("checkout-phone").evaluate("el => el.validity.valid")
    assert is_valid is False
    assert customer["api"].get("/orders")["total"] == 0


def test_my_orders_lists_only_my_orders(customer_page: Page, customer, make_product):
    product = make_product()
    shipping = {"contact_name": "Тест", "phone": "+380501234567", "shipping_address": "Умань, 1"}

    customer["api"].put(f"/cart/items/{product['id']}", json={"quantity": 1})
    mine = customer["api"].post("/orders", expected=201, json=shipping)

    customer_page.goto("/#/orders")
    rows = customer_page.get_by_test_id("order-row")
    expect(rows).to_have_count(1)
    expect(rows.first).to_have_attribute("data-order-id", str(mine["id"]))
