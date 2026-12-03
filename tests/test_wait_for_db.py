from contextlib import contextmanager

from sqlalchemy.exc import OperationalError

from src.core import wait_for_db


def test_database_wait_retries_connection_refusal(monkeypatch) -> None:
    class FakeEngine:
        attempts = 0

        @contextmanager
        def connect(self):
            self.attempts += 1
            if self.attempts < 3:
                raise OperationalError("connect", {}, RuntimeError("not ready"))
            yield object()

        def dispose(self):
            pass

    fake_engine = FakeEngine()
    monkeypatch.setattr(wait_for_db, "create_engine", lambda *args, **kwargs: fake_engine)
    monkeypatch.setattr(wait_for_db.time, "sleep", lambda _: None)

    wait_for_db.wait_for_database(timeout_seconds=5)

    assert fake_engine.attempts == 3
