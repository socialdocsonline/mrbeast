"""Shared handle to the Redis-backed job queue."""
from redis import Redis
from rq import Queue

from .config import get_settings

settings = get_settings()
redis_conn = Redis.from_url(settings.redis_url)
task_queue = Queue("beast", connection=redis_conn)
