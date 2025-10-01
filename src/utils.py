import inspect
import uuid
from typing import Any
from urllib.parse import urlparse, urlunparse

def generate_job_id() -> str:
    return str(uuid.uuid4())

def job_key(job_id: str) -> str:
    return f"job:{job_id}"


async def ensure_awaitable(result: Any) -> Any:
    """Await values when needed to support Redis sync/async responses."""
    if inspect.isawaitable(result):
        return await result
    return result
