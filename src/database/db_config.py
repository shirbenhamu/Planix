# MySQL connection settings.
# Values are read from environment variables so credentials never live in the code.
# The defaults match the docker-compose.yml service shipped with the project.

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class DatabaseConfig:
    host: str = "127.0.0.1"
    port: int = 3306
    user: str = "planix"
    password: str = "planix"
    database: str = "planix"
    connect_timeout: int = 3

    @classmethod
    def from_env(cls) -> "DatabaseConfig":
        return cls(
            host=os.getenv("PLANIX_DB_HOST", cls.host),
            port=int(os.getenv("PLANIX_DB_PORT", cls.port)),
            user=os.getenv("PLANIX_DB_USER", cls.user),
            password=os.getenv("PLANIX_DB_PASSWORD", cls.password),
            database=os.getenv("PLANIX_DB_NAME", cls.database),
            connect_timeout=int(os.getenv("PLANIX_DB_CONNECT_TIMEOUT", cls.connect_timeout)),
        )


def get_data_source() -> str:
    """Which storage backend the application should use: 'mysql' (default) or 'txt'."""
    return os.getenv("PLANIX_DATA_SOURCE", "mysql").strip().lower()
