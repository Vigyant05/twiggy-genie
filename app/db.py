import os

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

pool = AsyncConnectionPool(
    os.environ["DATABASE_URL"],
    min_size=0,
    max_size=5,
    open=False,
    check=AsyncConnectionPool.check_connection,  # Neon drops idle connections when it suspends
    kwargs={"row_factory": dict_row, "prepare_threshold": None},  # prepared statements clash with pooled connections
)
