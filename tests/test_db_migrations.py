import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import db


class DbMigrationTest(unittest.TestCase):
    def test_init_db_adds_v03_image_columns_to_legacy_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "legacy.db"
            con = sqlite3.connect(db_path)
            try:
                con.executescript(
                    """
                    CREATE TABLE searches (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        description TEXT NOT NULL,
                        parsed_json TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );

                    CREATE TABLE images (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        search_id INTEGER NOT NULL,
                        source TEXT NOT NULL,
                        source_id TEXT NOT NULL,
                        query TEXT,
                        title TEXT,
                        page_url TEXT,
                        thumb_url TEXT,
                        image_url TEXT,
                        local_path TEXT,
                        favorited INTEGER DEFAULT 0,
                        discarded INTEGER DEFAULT 0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                    """
                )
                con.commit()
            finally:
                con.close()

            with patch.object(db, "DB_PATH", db_path):
                db.init_db()
                with db.connect() as con:
                    columns = {
                        row["name"]: dict(row)
                        for row in con.execute("PRAGMA table_info(images)")
                    }

            self.assertIn("category", columns)
            self.assertIn("round", columns)
            self.assertIn("width", columns)
            self.assertIn("height", columns)
            self.assertEqual("'all'", columns["category"]["dflt_value"])
            self.assertEqual("0", columns["round"]["dflt_value"])
            self.assertEqual("0", columns["width"]["dflt_value"])
            self.assertEqual("0", columns["height"]["dflt_value"])


if __name__ == "__main__":
    unittest.main()
