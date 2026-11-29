"""Run slow work after the response is sent, without a worker dyno.

Heroku cuts any request at 30 seconds, so slow jobs (AI contract
generation) run in a thread of the web process and store their result in
the database; the page polls for it. A dyno restart can kill a running
job: callers must detect jobs stuck in their "running" state and let the
user retry. Good enough for a single-user app; a queue (RQ/Celery +
worker dyno) would be the next step if this ever needs to scale.
"""

import logging
import threading

from django.conf import settings
from django.db import close_old_connections

logger = logging.getLogger(__name__)


def run_in_background(func, *args, **kwargs):
    if settings.BACKGROUND_TASKS_SYNC:  # tests: run inline, deterministically
        func(*args, **kwargs)
        return None

    def runner():
        close_old_connections()
        try:
            func(*args, **kwargs)
        except Exception:
            logger.exception("Background task %s failed", getattr(func, "__name__", func))
        finally:
            close_old_connections()

    thread = threading.Thread(target=runner, name=f"bg-{getattr(func, '__name__', 'task')}", daemon=True)
    thread.start()
    return thread
