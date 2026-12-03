from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from src.db.base import Base
from src.db import models  # noqa: F401 - registers model metadata


def test_initial_migration_applies_and_downgrades_on_sqlite() -> None:
    engine = create_engine("sqlite://")
    config = Config("alembic.ini")

    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        assert {
            "conversations",
            "processing_jobs",
            "safety_policies",
            "safety_violations",
            "invariant_results",
            "audit_records",
            "outbox_events",
        } <= set(inspect(connection).get_table_names())
        differences = compare_metadata(
            MigrationContext.configure(connection, opts={"compare_type": True}),
            Base.metadata,
        )
        assert differences == []

        command.downgrade(config, "base")
        assert set(inspect(connection).get_table_names()) == {"alembic_version"}
