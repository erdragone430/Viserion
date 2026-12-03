import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.environ["DATABASE_URL"]

engine = create_engine(DATABASE_URL, pool_pre_ping=True)

if DATABASE_URL.startswith("sqlite"):
    # ponytail: WAL mode is the whole fix for reader/writer lock contention
    # between the hourly scraper and the dashboard; no pooling tricks needed.
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA journal_mode=WAL")
        dbapi_conn.execute("PRAGMA foreign_keys=ON")
        # a cron run, an ad-hoc --feed run and the dashboard can overlap; wait for the lock instead of failing
        dbapi_conn.execute("PRAGMA busy_timeout=30000")

SessionLocal = sessionmaker(bind=engine)


def init_db() -> None:
    from .migrate import migrate
    from .models import Base
    migrate(engine)  # before create_all: it must see the old tables to rebuild them
    Base.metadata.create_all(engine)
