import os

from sqlalchemy import create_engine
from sqlalchemy.engine import URL


def mysql_engine():
    url = URL.create(
        "mysql+pymysql",
        username=os.getenv("FRAUDOPS_DB_USER", "fraudops"),
        password=os.getenv("FRAUDOPS_DB_PASSWORD"),
        host=os.getenv("FRAUDOPS_DB_HOST", "127.0.0.1"),
        port=int(os.getenv("FRAUDOPS_DB_PORT", "3306")),
        database="fraudops",
        query={"charset": "utf8mb4"},
    )
    return create_engine(url, pool_pre_ping=True, connect_args={
        "connect_timeout": 3, "read_timeout": 5, "write_timeout": 5,
        "init_command": "SET time_zone = '+00:00'",
    })
