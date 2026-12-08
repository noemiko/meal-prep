"""Alembic environment: the database URL comes from ``meal_prep.config.Settings``.

``DATABASE_URL`` is read from the environment or ``.env``; a URL set explicitly
on the Alembic config (e.g. ``Config.set_main_option`` in tests) takes precedence.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from meal_prep.config import get_settings
from meal_prep.recipes.db import metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

if not config.get_main_option("sqlalchemy.url"):
    # "%" must be doubled for configparser interpolation (e.g. URL-encoded passwords).
    config.set_main_option("sqlalchemy.url", get_settings().DATABASE_URL.replace("%", "%%"))

target_metadata = metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
