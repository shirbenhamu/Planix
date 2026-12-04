# Thin wrapper around PyMySQL that gives the rest of the code two things:
#   1. transaction()  - a context manager that commits on success and rolls back on any error
#   2. init_schema()  - creates the tables from schema.sql (idempotent: CREATE TABLE IF NOT EXISTS)

import os
from contextlib import contextmanager
from typing import Iterator, Optional

import pymysql
from pymysql.cursors import DictCursor

from src.database.db_config import DatabaseConfig

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


class MySQLConnectionManager:
    def __init__(self, config: Optional[DatabaseConfig] = None, connect_fn=pymysql.connect):
        self.config = config or DatabaseConfig.from_env()
        self._connect_fn = connect_fn  # injectable so unit tests can run without a real server

    def connect(self, with_database: bool = True):
        kwargs = dict(
            host=self.config.host,
            port=self.config.port,
            user=self.config.user,
            password=self.config.password,
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=False,
            connect_timeout=self.config.connect_timeout,
        )
        if with_database:
            kwargs["database"] = self.config.database
        return self._connect_fn(**kwargs)

    @contextmanager
    def transaction(self) -> Iterator:
        """Yields a cursor; everything executed on it is one atomic unit of work."""
        conn = self.connect()
        try:
            with conn.cursor() as cursor:
                yield cursor
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def ping(self) -> bool:
        """True when the server is reachable with the configured credentials."""
        try:
            conn = self.connect()
            conn.close()
            return True
        except Exception:
            return False

    @staticmethod
    def load_schema_statements(path: str = SCHEMA_PATH):
        with open(path, "r", encoding="utf-8") as f:
            lines = [line for line in f if not line.strip().startswith("--")]
        return [stmt.strip() for stmt in "".join(lines).split(";") if stmt.strip()]

    def init_schema(self):
        with self.transaction() as cursor:
            for statement in self.load_schema_statements():
                cursor.execute(statement)
