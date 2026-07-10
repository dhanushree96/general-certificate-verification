import socket
import logging
from urllib.parse import urlparse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

logger = logging.getLogger("certverify")

database_url = settings.DATABASE_URL
is_sqlite_fallback = False

# Try checking if PostgreSQL is reachable (only if using Postgres dialect)
if "postgresql" in database_url:
    try:
        # Parse connection details to test socket reachability
        # URL format: postgresql+asyncpg://user:pass@host:port/db
        clean_url = database_url.split("://")[-1]
        host_port = clean_url.split("@")[-1].split("/")[0]
        if ":" in host_port:
            host, port_str = host_port.split(":")
            port = int(port_str)
        else:
            host = host_port
            port = 5432
            
        with socket.create_connection((host, port), timeout=1.0) as s:
            logger.info("PostgreSQL service is reachable. Connecting to Postgres...")
    except Exception:
        logger.warning(
            f"PostgreSQL at '{database_url}' is unreachable. "
            "Falling back to local SQLite database 'certverify.db' for development."
        )
        database_url = "sqlite+aiosqlite:///./certverify.db"
        is_sqlite_fallback = True
else:
    is_sqlite_fallback = "sqlite" in database_url

engine = create_async_engine(database_url, echo=False)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def init_sqlite_db():
    """
    If running SQLite fallback, initialize tables.
    """
    if is_sqlite_fallback:
        logger.info("Initializing local SQLite schema tables...")
        # Resolve imports dynamically inside function to avoid circular imports
        from app.models import Tenant, User, Certificate, Verification, Document
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Local SQLite schema tables initialized successfully.")


async def get_db():
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
