"""Database session management using aiosqlite.
Provides connection pooling and transaction management.
"""
import logging
import aiosqlite
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator, Optional

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Manages SQLite database connections with connection pooling."""

    def __init__(self, db_path: str):
        self.db_path = Path(db_path)
        self._pool: Optional[aiosqlite.Connection] = None

    async def connect(self) -> aiosqlite.Connection:
        """Get or create database connection."""
        if self._pool is None:
            # Ensure directory exists
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

            self._pool = await aiosqlite.connect(
                str(self.db_path),
                timeout=30.0,
                isolation_level=None,  # Autocommit mode
            )
            self._pool.row_factory = aiosqlite.Row
            # Enable WAL mode for better concurrency
            await self._pool.execute("PRAGMA journal_mode=WAL")
            await self._pool.execute("PRAGMA foreign_keys=ON")
            await self._pool.execute("PRAGMA synchronous=NORMAL")

        return self._pool

    async def init_pool(self):
        """Initialize connection and run all SQL migrations."""
        import glob
        conn = await self.connect()
        for migration in sorted(glob.glob(str(Path(__file__).parent / "migrations" / "*.sql"))):
            with open(migration, "r", encoding="utf-8") as f:
                await conn.executescript(f.read())
        await conn.commit()
        logger.info("Database migrations complete")

    async def close_pool(self):
        """Close the connection pool."""
        await self.close()

    async def close(self):
        """Close database connection."""
        if self._pool:
            await self._pool.close()
            self._pool = None

    @asynccontextmanager
    async def transaction(self) -> AsyncGenerator[aiosqlite.Connection, None]:
        """Context manager for database transactions."""
        conn = await self.connect()
        async with conn.cursor() as cursor:
            await cursor.execute("BEGIN")
            try:
                yield conn
                await conn.commit()
            except Exception:
                await conn.rollback()
                raise

    async def execute(self, query: str, params: tuple | list = (), commit: bool = True):
        """Execute a single statement. Commits by default."""
        conn = await self.connect()
        cursor = await conn.execute(query, params)
        if commit:
            await conn.commit()
        return cursor

    async def fetchone(self, query: str, params: tuple | list = ()) -> Optional[aiosqlite.Row]:
        """Fetch single row."""
        conn = await self.connect()
        async with conn.execute(query, params) as cursor:
            return await cursor.fetchone()

    async def fetchall(self, query: str, params: tuple | list = ()) -> list[aiosqlite.Row]:
        """Fetch all rows."""
        conn = await self.connect()
        async with conn.execute(query, params) as cursor:
            return await cursor.fetchall()

    # Aliases used by the shop services
    async def fetch_one(self, query: str, params: tuple | list = ()) -> Optional[aiosqlite.Row]:
        return await self.fetchone(query, params)

    async def fetch_all(self, query: str, params: tuple | list = ()) -> list[aiosqlite.Row]:
        return await self.fetchall(query, params)

    async def execute_script(self, script: str) -> None:
        """Execute a multi-statement SQL script."""
        conn = await self.connect()
        await conn.executescript(script)
        await conn.commit()


# Global database manager instance (initialized in main)
_db_manager: Optional[DatabaseManager] = None


def get_db() -> DatabaseManager:
    """Get global database manager instance."""
    global _db_manager
    if _db_manager is None:
        from app.config import settings
        _db_manager = DatabaseManager(settings.DB_PATH)
    return _db_manager


async def init_db(db_path: str):
    """Initialize database schema."""
    global _db_manager
    _db_manager = DatabaseManager(db_path)
    conn = await _db_manager.connect()

    # Core tables - common to all bots
    await conn.executescript("""
        -- Users table
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            user_id INTEGER UNIQUE NOT NULL,
            username TEXT,
            first_name TEXT,
            last_name TEXT,
            is_admin BOOLEAN DEFAULT FALSE,
            is_banned BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        -- Admin actions log
        CREATE TABLE IF NOT EXISTS admin_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            target_user_id INTEGER,
            details TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        -- Rate limit tracking
        CREATE TABLE IF NOT EXISTS rate_limits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            endpoint TEXT NOT NULL,
            count INTEGER DEFAULT 1,
            window_start TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, endpoint, window_start)
        );

        -- Settings table
        CREATE TABLE IF NOT EXISTS bot_settings (
            key TEXT PRIMARY KEY,
            value TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        -- Indexes
        CREATE INDEX IF NOT EXISTS idx_users_user_id ON users(user_id);
        CREATE INDEX IF NOT EXISTS idx_admin_logs_admin_id ON admin_logs(admin_id);
        CREATE INDEX IF NOT EXISTS idx_rate_limits_user_endpoint ON rate_limits(user_id, endpoint);
    """)
    await conn.commit()


async def close_db():
    """Close database connection."""
    global _db_manager
    if _db_manager:
        await _db_manager.close()
        _db_manager = None