from app.worker import celery_app


def test_remote_control_is_disabled_for_rabbitmq_4():
    """Regression: with remote control on, the worker declares a transient non-exclusive
    queue (pidbox). RabbitMQ 4 rejects it and the worker crash-loops, so no tasks run."""
    assert celery_app.conf.worker_enable_remote_control is False


def test_tasks_survive_worker_crashes():
    conf = celery_app.conf
    assert conf.task_acks_late is True
    assert conf.task_reject_on_worker_lost is True
