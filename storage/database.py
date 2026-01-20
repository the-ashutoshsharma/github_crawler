"""
Database module providing sync/async SQLAlchemy sessions.

Usage:
    # Sync:
    with get_session() as s:
        s.add(obj); s.commit()
    
    # Async (preferred):
    async with get_async_session() as s:
        await s.commit()
"""

import contextlib
import logging
import time
import asyncio
from typing import Generator, AsyncGenerator, Any
from functools import wraps

from sqlalchemy import create_engine, event, Engine, text
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker
)
from sqlalchemy.pool import StaticPool, NullPool
from sqlalchemy.exc import OperationalError, DBAPIError

from config.settings import settings
from models.domain import Base

logger = logging.getLogger("gh_crawler")

# ----------------------------------------------------------------
# CONSTANTS
# ----------------------------------------------------------------

MAX_RETRIES = 5
RETRY_DELAY = 0.2  # seconds (Start fast)

# ----------------------------------------------------------------
# RETRY LOGIC (SQLite Locking)
# ----------------------------------------------------------------

def retry_on_db_lock(max_retries: int = MAX_RETRIES, delay: float = RETRY_DELAY):
    """
    Decorator to handle SQLite 'database is locked' errors.
    Works on both Sync and Async functions automatically.
    """
    def decorator(func):
        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except (OperationalError, DBAPIError) as e:
                    # Retry only on lock errors
                    if "database is locked" in str(e).lower() and attempt < max_retries - 1:
                        sleep_time = delay * (attempt + 1)
                        logger.warning(f"🔒 DB Locked. Retrying {attempt+1}/{max_retries} in {sleep_time}s...")
                        time.sleep(sleep_time)
                    else:
                        raise
            return func(*args, **kwargs)
        
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            for attempt in range(max_retries):
                try:
                    return await func(*args, **kwargs)
                except (OperationalError, DBAPIError) as e:
                    if "database is locked" in str(e).lower() and attempt < max_retries - 1:
                        sleep_time = delay * (attempt + 1)
                        logger.warning(f"🔒 DB Locked (Async). Retrying {attempt+1}/{max_retries} in {sleep_time}s...")
                        await asyncio.sleep(sleep_time)
                    else:
                        raise
            return await func(*args, **kwargs)
        
        # Detect if function is async
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper
    
    return decorator

# ----------------------------------------------------------------
# ENGINE CONFIGURATION
# ----------------------------------------------------------------

# SQLite Optimization: check_same_thread=False allows multi-threaded access
# This is safe because we use Scoped Sessions and/or Connection Pooling
_connect_args = {"check_same_thread": False}

# Development: StaticPool (In-memory/Single file persistence ease)
# Production: NullPool (Close connections immediately to avoid file locks)
_pool_class = StaticPool if settings.ENV == "development" else NullPool

# 1. SYNCHRONOUS ENGINE
engine: Engine = create_engine(
    settings.DB_URL,
    connect_args=_connect_args,
    echo=False,  # Set True to see raw SQL
    poolclass=_pool_class,
    future=True
)

# 2. ASYNCHRONOUS ENGINE
# Convert 'sqlite:///path' -> 'sqlite+aiosqlite:///path'
_async_db_url = settings.DB_URL.replace("sqlite:///", "sqlite+aiosqlite:///")

async_engine: AsyncEngine = create_async_engine(
    _async_db_url,
    echo=False,
    connect_args=_connect_args,
    poolclass=_pool_class, # Match pool strategy
    future=True
)

# ----------------------------------------------------------------
# SQLITE PERFORMANCE TUNING (WAL MODE)
# ----------------------------------------------------------------

@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_conn, connection_record):
    cursor = dbapi_conn.cursor()
    try:
        # Only log once per engine (not per connection)
        cursor.execute("PRAGMA journal_mode")
        if cursor.fetchone()[0] != "wal":
            cursor.execute("PRAGMA journal_mode=WAL")
            logger.info("WAL mode enabled")
        
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA cache_size=-64000")
    except Exception as e:
        logger.warning(f"SQLite pragma setup failed: {e}")
    finally:
        cursor.close()

# ----------------------------------------------------------------
# SESSION FACTORIES
# ----------------------------------------------------------------

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False
)

AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False
)

# ----------------------------------------------------------------
# CONTEXT MANAGERS (Public API)
# ----------------------------------------------------------------

@contextlib.contextmanager
def get_session() -> Generator[Session, None, None]:
    """
    Sync Context Manager.
    Usage:
        with get_session() as session:
            session.add(obj)
            session.commit()
    """
    session = SessionLocal()
    try:
        yield session
    except Exception as e:
        session.rollback()
        logger.error(f"DB Error (Sync): {str(e)}")
        raise
    finally:
        session.close()

@contextlib.asynccontextmanager
async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Async Context Manager.
    Usage:
        async with get_async_session() as session:
            await session.execute(...)
            await session.commit()
    """
    session = AsyncSessionLocal()
    try:
        yield session
    except Exception as e:
        await session.rollback()
        logger.error(f"DB Error (Async): {str(e)}")
        raise
    finally:
        await session.close()

# ----------------------------------------------------------------
# INITIALIZATION & CLEANUP
# ----------------------------------------------------------------

@retry_on_db_lock()
def init_db() -> None:
    """Creates tables if they don't exist."""
    try:
        Base.metadata.create_all(bind=engine)
        logger.info(f"✅ Database initialized: {settings.DB_URL}")
    except Exception as e:
        logger.critical(f"🔥 Database initialization failed: {e}")
        raise

async def dispose_engines() -> None:
    """Closes all connections. Call on app shutdown."""
    engine.dispose()
    await async_engine.dispose()
    logger.info("🛑 Database engines disposed.")