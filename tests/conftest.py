"""Database fixtures for integration tests.

Schema: created once per test session by running the Alembic migrations
(``alembic upgrade head``) against ``DATABASE_URL`` — the same path production
uses, so the migration itself is exercised. If the database is unreachable,
every test using these fixtures is skipped (start it with ``docker compose up -d db``)
— or fails, when ``CI_STRICT=1`` is set (see ``skip_or_fail``).

Isolation: each test gets a connection with an outer transaction that is rolled
back at the end; the ``Session`` joins it with ``join_transaction_mode=
"create_savepoint"``, so code under test may call ``session.begin()`` /
``commit()`` freely without persisting anything. Every table is emptied inside
that transaction first, so tests start from an empty schema regardless of what
was seeded into the development database.
"""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import NoReturn

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, delete
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from meal_prep.config import get_settings
from meal_prep.recipes.db import make_engine, metadata

REPO_ROOT = Path(__file__).parent.parent


def skip_or_fail(reason: str) -> NoReturn:
    """Skip the test for a missing external service, or fail it when ``CI_STRICT=1``.

    CI sets ``CI_STRICT=1`` so a service that should be there cannot turn into a green run
    of skipped tests; locally, missing services stay skips.
    """
    if os.environ.get("CI_STRICT") == "1":
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    url = get_settings().DATABASE_URL
    engine = make_engine(url)
    try:
        with engine.connect():
            pass
    except OperationalError as exc:
        engine.dispose()
        reason = str(exc.orig or exc).splitlines()[0]
        skip_or_fail(
            f"database unreachable at DATABASE_URL ({reason}); run docker compose up -d db"
        )

    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))  # configparser escape
    command.upgrade(config, "head")

    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    connection = db_engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    for table in reversed(metadata.sorted_tables):
        session.execute(delete(table))
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()
