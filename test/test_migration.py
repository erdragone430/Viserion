"""ponytail check: run with `python -m test.test_migration` from the repo root.

v0 -> v1 on a file DB pre-populated with the old schema: verified backup
first, rows preserved as feed='munich', idempotent, and a failed backup
aborts before anything is touched.
"""
from __future__ import annotations

import glob
import os
import sqlite3
import tempfile
from unittest.mock import patch

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from sqlalchemy import create_engine

from db import migrate as m
from db.models import Base

OLD_SCHEMA = """
CREATE TABLE job_postings (id INTEGER PRIMARY KEY, company TEXT NOT NULL, external_id TEXT NOT NULL,
  title TEXT NOT NULL, location TEXT, url TEXT, department TEXT, posted_at DATETIME,
  first_seen_at DATETIME DEFAULT (CURRENT_TIMESTAMP), UNIQUE (company, external_id));
CREATE TABLE scraper_health (company TEXT PRIMARY KEY, last_success_at DATETIME, last_run_at DATETIME,
  consecutive_failures INTEGER, last_error TEXT);
CREATE TABLE sent_telegram_messages (id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL, message_id INTEGER NOT NULL,
  sent_at DATETIME DEFAULT (CURRENT_TIMESTAMP));
INSERT INTO job_postings (company, external_id, title, location, url, first_seen_at) VALUES
  ('acme', '1', 'Intern', 'Munich', 'u1', '2026-07-01 10:00:00'),
  ('acme', '2', 'Werkstudent', 'Munich', 'u2', '2026-07-02 10:00:00');
INSERT INTO scraper_health VALUES ('acme', NULL, NULL, 0, NULL);
INSERT INTO sent_telegram_messages (chat_id, message_id) VALUES ('123', 9);
"""


def _old_db(d):
    path = os.path.join(d, "jobs.db")
    con = sqlite3.connect(path)
    con.executescript(OLD_SCHEMA)
    con.close()
    return path, create_engine(f"sqlite:///{path}")


def demo() -> None:
    with tempfile.TemporaryDirectory() as d:
        path, engine = _old_db(d)
        for i in range(7):  # pre-existing older backups: retention keeps the 5 newest incl. the new one
            open(f"{path}.bak-2026010{i}T000000000000Z", "w").close()
        m.migrate(engine)
        Base.metadata.create_all(engine)

        con = sqlite3.connect(path)
        assert con.execute("PRAGMA user_version").fetchone()[0] == m.SCHEMA_VERSION
        rows = con.execute("SELECT feed, company, external_id, title, notify_status, notified_at, is_active, missed_runs"
                           " FROM job_postings ORDER BY id").fetchall()
        assert rows == [("munich", "acme", "1", "Intern", "sent", "2026-07-01 10:00:00", 1, 0),
                        ("munich", "acme", "2", "Werkstudent", "sent", "2026-07-02 10:00:00", 1, 0)], rows
        # new unique key: same job allowed once per feed, still rejected twice in one feed
        ins = "INSERT INTO job_postings (feed, company, external_id, title, notify_status) VALUES (?, 'acme', '1', 'x', 'pending')"
        con.execute(ins, ("europe_tech",))
        try:
            con.execute(ins, ("munich",))
            raise AssertionError("per-feed unique constraint missing")
        except sqlite3.IntegrityError:
            pass
        con.rollback()
        assert con.execute("SELECT feed, seeded_at, last_job_count, last_incomplete FROM scraper_health").fetchall() == [("munich", None, None, None)]
        assert con.execute("SELECT chat_id, thread_id FROM sent_telegram_messages").fetchall() == [("123", None)]
        con.close()

        backups = sorted(glob.glob(path + ".bak-*"))
        assert len(backups) == m.KEEP_BACKUPS and backups[0].endswith("20260103T000000000000Z"), backups
        bak = sqlite3.connect(backups[-1])  # the real (newest) one
        assert bak.execute("SELECT count(*) FROM job_postings").fetchone()[0] == 2
        assert "feed" not in [c[1] for c in bak.execute("PRAGMA table_info(job_postings)")], "backup is pre-migration"
        bak.close()

        m.migrate(engine)  # idempotent: no second backup, no error
        assert sorted(glob.glob(path + ".bak-*")) == backups
        engine.dispose()

    # backup failure aborts with the DB untouched
    with tempfile.TemporaryDirectory() as d:
        path, engine = _old_db(d)
        with patch.object(m.sqlite3, "connect", side_effect=OSError("disk full")):
            try:
                m.migrate(engine)
                raise AssertionError("migration must abort when the backup fails")
            except m.MigrationError as e:
                assert "disk full" in str(e)
        con = sqlite3.connect(path)
        assert con.execute("PRAGMA user_version").fetchone()[0] == 0
        assert "feed" not in [c[1] for c in con.execute("PRAGMA table_info(job_postings)")]
        con.close()

        # failure inside the step rolls back the whole rebuild
        with patch.object(m, "_v1", side_effect=lambda con: (con.execute("DROP TABLE job_postings"), 1 / 0)):
            try:
                m.migrate(engine)
                raise AssertionError("expected rollback")
            except m.MigrationError:
                pass
        con = sqlite3.connect(path)
        assert con.execute("SELECT count(*) FROM job_postings").fetchone()[0] == 2, "DDL must roll back too"
        con.close()
        engine.dispose()

    # v1 -> v7: only the new scraper_health / run_log columns, rows kept
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "jobs.db")
        engine = create_engine(f"sqlite:///{path}")
        with patch.object(m, "SCHEMA_VERSION", 1), patch.object(m, "_v2", lambda con: None):
            m.migrate(engine)  # stamped v1
        engine.dispose()
        con = sqlite3.connect(path)
        con.executescript(OLD_SCHEMA.split("INSERT")[0]
                          + "INSERT INTO job_postings (company, external_id, title) VALUES ('acme', '1', 'x');"
                          " INSERT INTO scraper_health (company, consecutive_failures) VALUES ('acme', 2);"
                          " CREATE TABLE run_log (id INTEGER PRIMARY KEY, feed TEXT NOT NULL, started_at DATETIME);"
                          " INSERT INTO run_log (feed, started_at) VALUES ('europe_tech', '2026-12-01 10:00:00');")
        con.close()
        engine = create_engine(f"sqlite:///{path}")
        m.migrate(engine)
        con = sqlite3.connect(path)
        assert con.execute("PRAGMA user_version").fetchone()[0] == m.SCHEMA_VERSION
        assert con.execute("SELECT company, consecutive_failures, last_incomplete, last_full_pass_at"
                           " FROM scraper_health").fetchall() == [("acme", 2, None, None)]
        assert con.execute("SELECT feed, workday_group FROM run_log").fetchall() == [("europe_tech", None)]
        assert con.execute("SELECT count(*) FROM run_host_stats").fetchone()[0] == 0  # v5 table created
        assert con.execute("SELECT last_full_attempt_at, seen_ids FROM scraper_health").fetchall() == [(None, None)]  # v6
        assert con.execute("SELECT count(*) FROM page_watch").fetchone()[0] == 0  # v7 table created
        assert con.execute("SELECT count(*) FROM job_postings").fetchone()[0] == 1  # not rebuilt
        con.close()
        assert len(glob.glob(path + ".bak-*")) == 1
        engine.dispose()

    # fresh DB: stamped, create_all builds v1 directly, no backup
    with tempfile.TemporaryDirectory() as d:
        engine = create_engine(f"sqlite:///{d}/fresh.db")
        m.migrate(engine)
        Base.metadata.create_all(engine)
        assert glob.glob(f"{d}/fresh.db.bak-*") == []
        engine.dispose()
    print("ok")


if __name__ == "__main__":
    demo()
