from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All settings are read from environment variables (.env)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "shop"
    app_env: str = "dev"  # dev | test | prod

    database_url: str
    db_null_pool: bool = False  # set for Celery workers, see app/db.py
    redis_url: str

    # Auth
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 7

    # Object storage (any S3-compatible backend)
    s3_endpoint_url: str
    s3_public_url: str  # base URL browsers use to fetch files
    s3_access_key: str
    s3_secret_key: str
    s3_bucket: str = "shop-media"
    s3_region: str = "us-east-1"
    max_image_size_mb: int = 5

    # Shop rules
    cart_ttl_days: int = 30
    cart_max_quantity: int = 99
    order_payment_ttl_minutes: int = 30  # unpaid orders are cancelled after this
    shop_timezone: str = "Europe/Kyiv"  # "today" and daily revenue in the admin panel
    low_stock_threshold: int = 5  # admin dashboard warns at this stock or below

    # Background jobs
    celery_broker_url: str = "amqp://guest:guest@rabbitmq:5672//"

    # Email: "smtp" (Mailpit locally), "console" (log only) or "memory" (tests)
    email_backend: str = "console"
    email_from: str = "shop <noreply@shop.local>"
    smtp_host: str = "mailpit"
    smtp_port: int = 1025


@lru_cache
def get_settings() -> Settings:
    return Settings()
