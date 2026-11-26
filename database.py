from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from config import settings


# ============================================================
# CONNECTION URL
# URL.create handles special characters in the password.
# ============================================================

DATABASE_URL = URL.create(
    drivername="postgresql+psycopg2",
    username=settings.db_user,
    password=settings.db_password,
    host=settings.db_host,
    port=settings.db_port,
    database=settings.db_name,
)


# ============================================================
# ENGINE
# Manages database connections.
# ============================================================

engine = create_engine(
    DATABASE_URL,
    echo=settings.db_echo,

    # Check that a pooled connection is still usable.
    pool_pre_ping=True,

    # Suitable starting values for our small office system.
    pool_size=5,
    max_overflow=5,

    connect_args={
        "connect_timeout": 10,

        # Database sessions use UTC.
        # Reporting rules and display use Asia/Karachi.
        "options": "-c timezone=UTC",
    },
)


# ============================================================
# SESSION FACTORY
# Each request receives its own session.
# ============================================================

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
)


# ============================================================
# SHARED MODEL BASE
# All tables in model.py must inherit from this Base.
# ============================================================

class Base(DeclarativeBase):
    pass


# ============================================================
# FASTAPI DATABASE DEPENDENCY
#
# Endpoints will use:
# db: Session = Depends(get_db)
#
# Endpoints/services explicitly commit successful operations.
# ============================================================

def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()

    try:
        yield db

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()