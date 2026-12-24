"""MySQL connections."""

import os


def connect_mysql(prefix: str, *, default_database: str, read_timeout: int | None = None):
    """Connect with the variables <prefix>_HOST, _PORT, _USER, _PASSWORD and _NAME."""
    import pymysql  # loaded on use: most steps of a run never open a connection

    return pymysql.connect(
        host=os.environ[f'{prefix}_HOST'], port=int(os.getenv(f'{prefix}_PORT', '3306')),
        user=os.environ[f'{prefix}_USER'], password=os.environ[f'{prefix}_PASSWORD'],
        database=os.getenv(f'{prefix}_NAME', default_database), charset='utf8mb4',
        connect_timeout=10, read_timeout=read_timeout)


def use_utc(cursor) -> None:
    """Return and compare TIMESTAMP columns in UTC, whatever the server's time zone is."""
    cursor.execute("SET SESSION time_zone = '+00:00'")
