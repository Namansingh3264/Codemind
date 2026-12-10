import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def database():
    directory = Path(os.environ.get("CODEMIND_DATA_DIR", ROOT / ".local")).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "codemind.sqlite3"


@contextmanager
def connect(*, write=False):
    conn = sqlite3.connect(database(), timeout=8)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    finally:
        conn.close()
