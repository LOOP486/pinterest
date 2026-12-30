import sqlite3
from contextlib import contextmanager

from .config import DB_PATH

TABLE_SCHEMA = """
CREATE TABLE IF NOT EXISTS searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    description TEXT NOT NULL,
    parsed_json TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id INTEGER NOT NULL,
    category TEXT NOT NULL,
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    query TEXT,
    title TEXT,
    page_url TEXT,
    thumb_url TEXT,
    image_url TEXT,
    local_path TEXT,
    width INTEGER DEFAULT 0,
    height INTEGER DEFAULT 0,
    favorited INTEGER DEFAULT 0,
    discarded INTEGER DEFAULT 0,
    round INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (search_id) REFERENCES searches(id)
);
"""

INDEX_SCHEMA = """
CREATE INDEX IF NOT EXISTS idx_images_search ON images(search_id);
CREATE INDEX IF NOT EXISTS idx_images_category ON images(category);
CREATE UNIQUE INDEX IF NOT EXISTS uniq_image_per_search ON images(search_id, source, source_id);
"""


def _column_exists(con: sqlite3.Connection, table: str, column: str) -> bool:
    return any(row["name"] == column for row in con.execute(f"PRAGMA table_info({table})"))


def _add_column_if_missing(
    con: sqlite3.Connection,
    table: str,
    column: str,
    definition: str,
) -> None:
    if not _column_exists(con, table, column):
        con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db() -> None:
    with connect() as con:
        con.executescript(TABLE_SCHEMA)
        _add_column_if_missing(con, "images", "category", "TEXT NOT NULL DEFAULT 'all'")
        _add_column_if_missing(con, "images", "width", "INTEGER DEFAULT 0")
        _add_column_if_missing(con, "images", "height", "INTEGER DEFAULT 0")
        _add_column_if_missing(con, "images", "round", "INTEGER DEFAULT 0")
        _add_column_if_missing(con, "images", "reason", "TEXT NOT NULL DEFAULT ''")
        con.executescript(INDEX_SCHEMA)


@contextmanager
def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()
