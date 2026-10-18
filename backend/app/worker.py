"""Celery application.

Run a worker:  celery -A app.worker worker
Run the scheduler: celery -A app.worker beat
"""

from celery import Celery

from app.config import get_settings

settings = get_settings()

celery_app = Celery("shop", broker=settings.celery_broker_url, include=["app.tasks"])

celery_app.conf.update(
    # We never read task results, so don't store them
    task_ignore_result=True,
    # Ack after the task finishes: if a worker dies mid-task, the message is redelivered
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    timezone="UTC",
    # Tests run tasks inline, no broker or worker needed
    task_always_eager=settings.app_env == "test",
    task_eager_propagates=True,
    beat_schedule={
        "cancel-expired-orders": {
            "task": "app.tasks.cancel_expired_orders",
            "schedule": 60.0,  # seconds
        },
    },
)
