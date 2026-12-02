from __future__ import annotations

from typing import Any

from psycopg2.extras import DictCursor
from psycopg2.pool import SimpleConnectionPool

# These names are already used by your existing dao/drivers.py.
# You may later import them directly from the same configuration module it uses.
from dao.drivers import PG_DB_CONFIG, POOL_CONFIG


class AuthDao:
    def __init__(self):
        # Match the existing per-handler pool lifecycle: create, use, close.
        self.pool = SimpleConnectionPool(
            POOL_CONFIG["minconn"], POOL_CONFIG["maxconn"], **PG_DB_CONFIG
        )

    def _fetch_one(self, query: str, params: tuple) -> dict[str, Any] | None:
        conn = self.pool.getconn()
        try:
            # Commits on success, rolls back if an exception leaves this block.
            with conn:
                with conn.cursor(cursor_factory=DictCursor) as cursor:
                    cursor.execute(query, params)
                    row = cursor.fetchone()
                    return dict(row) if row is not None else None
        finally:
            self.pool.putconn(conn)

    def create_user(self, email: str, password_hash: str) -> dict[str, Any]:
        row = self._fetch_one(
            """
            INSERT INTO app_user (email, password_hash)
            VALUES (%s, %s)
            RETURNING user_id, email, created_at
            """,
            (email, password_hash),
        )
        if row is None:
            raise RuntimeError("User insert returned no row")
        return row

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        # Only the login handler receives the hash; never include it in JSON.
        return self._fetch_one(
            """
            SELECT user_id, email, password_hash, created_at
            FROM app_user
            WHERE email = %s
            """,
            (email,),
        )

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        return self._fetch_one(
            """
            SELECT user_id, email, created_at
            FROM app_user
            WHERE user_id = %s
            """,
            (user_id,),
        )

    def close(self) -> None:
        self.pool.closeall()
