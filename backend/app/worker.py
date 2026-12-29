"""RQ worker entrypoint. Run with:  rq worker -u $REDIS_URL beast
It processes send jobs off the queue, isolated from the web process."""
from redis import Redis
from rq import Worker, Queue

from .config import get_settings

settings = get_settings()

if __name__ == "__main__":
    conn = Redis.from_url(settings.redis_url)
    worker = Worker([Queue("beast", connection=conn)], connection=conn)
    worker.work(with_scheduler=True)
