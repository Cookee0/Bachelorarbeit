# Initializes the DB connections and provides functions for querying the DB.
import os
import pathlib
import sqlite3

# Project folder: derived from this file's location (src/..), so the repo works
# wherever it is cloned. Can be overridden with the environment variables
# BA_ROOT (project folder) and BA_BENCH (benchmark folder).
ROOT = pathlib.Path(
    os.environ.get("BA_ROOT", pathlib.Path(__file__).resolve().parents[1])
)
BENCH = pathlib.Path(os.environ.get("BA_BENCH", ROOT / "benchmark/Bachelorarbeit"))
DBS = {
    "official": ROOT / "data/official.sqlite",
    "extended": ROOT / "data/extended.sqlite",
}


def connect_readonly(path):
    """Read-only connection. No query may change the DB."""
    return sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True)


def tables(con):
    # Names of all user tables, sorted.
    return [
        t
        for (t,) in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]


def columns(con, table):
    # Column names of a table in declaration order.
    return [row[1] for row in con.execute(f'PRAGMA table_info("{table}")')]
