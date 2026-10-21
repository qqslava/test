import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.admin import router as admin_router
from app.api.attributes import router as attributes_router
from app.api.auth import router as auth_router
from app.api.auth import users_router
from app.api.brands import router as brands_router
from app.api.cart import router as cart_router
from app.api.categories import router as categories_router
from app.api.health import router as health_router
from app.api.orders import router as orders_router
from app.api.products import router as products_router
from app.api.reviews import router as reviews_router
from app.config import get_settings
from app.db import engine
from app.storage import get_storage, wait_for_storage

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await wait_for_storage(get_storage())
    yield
    # Gracefully close the connection pool on shutdown
    await engine.dispose()


settings = get_settings()

app = FastAPI(
    title=f"{settings.app_name} API",
    version="0.5.0",
    lifespan=lifespan,
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(categories_router)
app.include_router(brands_router)
app.include_router(attributes_router)
app.include_router(products_router)
app.include_router(reviews_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(admin_router)
