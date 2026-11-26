from logging.config import fileConfig

from alembic import context

from database import Base, engine

# Register all tables from model.py with Base.metadata.
import model


# Read Alembic's configuration.
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# The table definitions Alembic will compare with PostgreSQL.
target_metadata = Base.metadata


# Generate SQL without connecting to PostgreSQL.
def run_migrations_offline():
    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


# Connect to PostgreSQL using database.py and .env.
def run_migrations_online():
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )

            with context.begin_transaction():
                context.run_migrations()

    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()