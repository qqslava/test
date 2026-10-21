"""E2E fixtures.

The tests drive a real browser against the running stack (nginx -> FastAPI -> Postgres,
Redis, RabbitMQ + Celery worker, Mailpit). Test data is created through the public API
with unique names, so tests don't depend on each other or on what's already in the shop,
and everything a test creates is cleaned up afterwards.
"""

import json
import os
import time
import uuid
from collections.abc import Callable, Iterator

import httpx
import pytest
from playwright.sync_api import Page, expect

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8080").rstrip("/")
API_URL = f"{BASE_URL}/api"
MAILPIT_URL = os.environ.get("MAILPIT_URL", "http://localhost:8025").rstrip("/")
ADMIN_EMAIL = os.environ.get("E2E_ADMIN_EMAIL", "e2e-admin@shop.local")
ADMIN_PASSWORD = os.environ.get("E2E_ADMIN_PASSWORD", "e2e-admin-password")
PASSWORD = "e2e-customer-pass"

expect.set_options(timeout=10_000)


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


# --- Playwright configuration ---


@pytest.fixture(scope="session")
def base_url() -> str:
    return BASE_URL


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: dict) -> dict:
    # Escape hatch for environments where Playwright can't download its own browser
    executable = os.environ.get("CHROMIUM_EXECUTABLE")
    if executable:
        return {
            **browser_type_launch_args,
            "executable_path": executable,
            "args": ["--no-sandbox", "--disable-gpu", "--no-zygote"],
        }
    return browser_type_launch_args


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict) -> dict:
    return {**browser_context_args, "locale": "uk-UA", "viewport": {"width": 1280, "height": 900}}


# --- API helpers ---


class Api:
    """Thin JSON client for setting up test data."""

    def __init__(self, token: str | None = None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.http = httpx.Client(base_url=API_URL, headers=headers, timeout=15)

    def request(self, method: str, path: str, expected: int = 200, **kwargs):
        resp = self.http.request(method, path, **kwargs)
        assert resp.status_code == expected, f"{method} {path}: {resp.status_code} {resp.text}"
        return resp.json() if resp.content else None

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, **kw):
        return self.request("POST", path, **kw)

    def put(self, path, **kw):
        return self.request("PUT", path, **kw)

    def patch(self, path, **kw):
        return self.request("PATCH", path, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)


def login_tokens(email: str, password: str) -> dict:
    resp = httpx.post(f"{API_URL}/auth/login", data={"username": email, "password": password})
    assert resp.status_code == 200, f"login {email}: {resp.status_code} {resp.text}"
    return resp.json()


@pytest.fixture(scope="session")
def admin() -> Api:
    return Api(login_tokens(ADMIN_EMAIL, ADMIN_PASSWORD)["access_token"])


class CatalogFactory:
    """Creates uniquely named catalog data through the API and removes it afterwards,
    in dependency order: products, then categories (children first), brands, attributes."""

    def __init__(self, admin: Api):
        self.admin = admin
        self.products: list[int] = []
        self.categories: list[int] = []
        self.brands: list[int] = []
        self.attributes: list[int] = []

    def category(self, name: str | None = None, parent_id: int | None = None, icon: str = "box"):
        tag = unique("e2e")
        category = self.admin.post(
            "/categories",
            expected=201,
            json={"name": name or f"E2E {tag}", "slug": tag, "parent_id": parent_id, "icon": icon},
        )
        self.categories.append(category["id"])
        return category

    def brand(self, name: str | None = None):
        tag = unique("e2e-brand")
        brand = self.admin.post("/brands", expected=201, json={"name": name or tag, "slug": tag})
        self.brands.append(brand["id"])
        return brand

    def attribute(self, name: str, unit: str | None = None):
        code = unique("e2e").replace("-", "_")
        attribute = self.admin.post(
            "/attributes", expected=201, json={"code": code, "name": name, "unit": unit}
        )
        self.attributes.append(attribute["id"])
        return attribute

    def product(
        self,
        name: str | None = None,
        price: str = "1500.00",
        stock: int = 5,
        category_id: int | None = None,
        **extra,
    ) -> dict:
        tag = unique("e2e")
        if category_id is None:
            category_id = self.category()["id"]
        product = self.admin.post(
            "/products",
            expected=201,
            json={
                "category_id": category_id,
                "name": name or f"Ноутбук {tag}",
                "slug": tag,
                "description": "Тестовий товар для e2e",
                "price": price,
                "stock": stock,
                **extra,
            },
        )
        self.products.append(product["id"])
        return product

    def track_product(self, slug: str) -> dict:
        """Register a product created through the UI, so it's cleaned up too."""
        product = self.admin.get(f"/products/{slug}")
        self.products.append(product["id"])
        return product

    def track_category(self, slug: str) -> dict:
        category = self.admin.get(f"/categories/{slug}")
        self.categories.append(category["id"])
        return category

    def cleanup(self) -> None:
        for product_id in self.products:
            self.admin.http.delete(f"/products/{product_id}")
        for category_id in reversed(self.categories):  # children were created after parents
            self.admin.http.delete(f"/categories/{category_id}")
        for brand_id in self.brands:
            self.admin.http.delete(f"/brands/{brand_id}")
        for attribute_id in self.attributes:
            self.admin.http.delete(f"/attributes/{attribute_id}")


@pytest.fixture
def catalog(admin: Api) -> Iterator[CatalogFactory]:
    factory = CatalogFactory(admin)
    yield factory
    factory.cleanup()


@pytest.fixture
def make_product(catalog: CatalogFactory) -> Callable[..., dict]:
    """Shortcut: a product in its own fresh category."""
    return catalog.product


@pytest.fixture
def customer() -> dict:
    """A freshly registered customer: {email, password, api, tokens}."""
    email = f"{unique('buyer')}@example.com"
    Api().post("/auth/register", expected=201, json={"email": email, "password": PASSWORD})
    tokens = login_tokens(email, PASSWORD)
    return {
        "email": email,
        "password": PASSWORD,
        "tokens": tokens,
        "api": Api(tokens["access_token"]),
    }


@pytest.fixture
def customer_page(page: Page, customer: dict) -> Page:
    """A page already logged in as `customer` (tokens injected before the app boots)."""
    _inject_tokens(page, customer["tokens"])
    return page


def _inject_tokens(page: Page, tokens: dict) -> None:
    payload = json.dumps(tokens)
    page.add_init_script(
        f"""
        const t = {payload};
        localStorage.setItem("access_token", t.access_token);
        localStorage.setItem("refresh_token", t.refresh_token);
        """
    )


@pytest.fixture
def admin_page(page: Page) -> Page:
    """A page logged in as the e2e admin. Fresh tokens per test: refresh tokens are
    single-use, so tests must not share them."""
    _inject_tokens(page, login_tokens(ADMIN_EMAIL, ADMIN_PASSWORD))
    return page


def stock_of(slug: str) -> int:
    return Api().get(f"/products/{slug}")["stock"]


# --- Mailpit ---


def wait_for_email(to: str, subject: str, timeout: float = 30) -> dict:
    """Poll Mailpit until an email with `subject` reaches `to`. Proves the whole
    background pipeline works: API -> RabbitMQ -> Celery worker -> SMTP."""
    deadline = time.monotonic() + timeout
    seen: set[str] = set()
    while time.monotonic() < deadline:
        found = httpx.get(f"{MAILPIT_URL}/api/v1/search", params={"query": f"to:{to}"}).json()
        for summary in found.get("messages", []):
            message = httpx.get(f"{MAILPIT_URL}/api/v1/message/{summary['ID']}").json()
            if message["Subject"] == subject:
                return message
            seen.add(message["Subject"])
        time.sleep(0.5)
    raise AssertionError(f"No email {subject!r} for {to} within {timeout}s; got: {seen}")
