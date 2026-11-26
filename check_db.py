from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import configure_mappers

from database import Base, engine

# Importing model registers all its tables with Base.
import model


def check_database():
    try:
        # Detect invalid or ambiguous ORM relationships.
        configure_mappers()

        expected_tables = set(Base.metadata.tables.keys())

        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

            database_name = connection.scalar(
                text("SELECT current_database()")
            )

            session_timezone = connection.scalar(
                text("SHOW timezone")
            )

            existing_tables = set(
                inspect(connection).get_table_names(schema="public")
            )

        print("Database connection: OK")
        print("Model relationships: OK")
        print(f"Database: {database_name}")
        print(f"Database session timezone: {session_timezone}")
        print(f"Application tables defined: {len(expected_tables)}")

        missing_tables = expected_tables - existing_tables

        if missing_tables:
            print()
            print(f"Tables not created yet: {len(missing_tables)}")
            print("This is expected before the first migration.")

            for table_name in sorted(missing_tables):
                print(f"  - {table_name}")

        else:
            print("All application tables exist.")

        print()
        print("This check does not verify every column or constraint.")

    except SQLAlchemyError as error:
        print("Database/model check failed.")
        print(f"Error type: {type(error).__name__}")
        print(
            "Check PostgreSQL is running, your .env settings, "
            "and the database name."
        )
        raise SystemExit(1)

    finally:
        engine.dispose()


if __name__ == "__main__":
    check_database()