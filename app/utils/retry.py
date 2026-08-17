from datetime import datetime, timezone, timedelta
from app.core.config import settings


def compute_backoff_delay(attempt: int, base_seconds: int | None = None) -> int:
    """
    Compute exponential backoff delay in seconds.

    Attempts:  0 -> base
               1 -> base * 2
               2 -> base * 4
               3 -> base * 8
               4 -> base * 16

    Args:
        attempt: The current attempt number (0-indexed).
        base_seconds: Base delay in seconds. Defaults to settings.retry_base_delay_seconds.

    Returns:
        Delay in seconds.
    """
    base = base_seconds if base_seconds is not None else settings.retry_base_delay_seconds
    return base * (2 ** attempt)


def compute_next_retry_at(attempt: int, base_seconds: int | None = None) -> datetime:
    """
    Compute the absolute datetime for the next retry.

    Args:
        attempt: The current attempt number (0-indexed).
        base_seconds: Base delay in seconds.

    Returns:
        UTC datetime for next retry.
    """
    delay = compute_backoff_delay(attempt, base_seconds)
    return datetime.now(timezone.utc) + timedelta(seconds=delay)


def is_max_retries_exceeded(attempt_count: int) -> bool:
    """Check if the maximum number of retry attempts has been reached."""
    return attempt_count >= settings.max_retry_attempts
