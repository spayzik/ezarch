import os

from sqlalchemy import URL, create_engine
from sqlalchemy.pool import NullPool

engine = create_engine(
    URL.create(
        "postgresql+psycopg",
        username="postgres",
        password=os.environ["DB_PASSWORD"],
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "55432")),
        database=os.getenv("DB_NAME", "ezarch"),
    ),
    connect_args={"options": "-c jit=off"},
    poolclass=NullPool,
)
