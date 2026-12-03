"""Wait briefly for the configured database before running migrations."""

from __future__ import annotations

import logging
import time

from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

from src.core.config import settings

logger = logging.getLogger(__name__)


def wait_for_database(timeout_seconds: int = 60, poll_interval: float = 1.0) -> None:
    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 2},
    )
    deadline = time.monotonic() + timeout_seconds
    try:
        while True:
            try:
                with engine.connect():
                    logger.info("Database connection is ready")
                    return
            except OperationalError as exc:
                if time.monotonic() >= deadline:
                    logger.error(
                        "Database did not become ready before migration timeout",
                        extra={"error_type": type(exc).__name__},
                    )
                    raise
                time.sleep(poll_interval)
    finally:
        engine.dispose()


if __name__ == "__main__":
    wait_for_database()
