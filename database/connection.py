"""SQLite connection and schema initialization."""
from pathlib import Path
import sqlite3

PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = PACKAGE_DIR / "fintrix.db"
SCHEMA_PATH = PACKAGE_DIR / "schema.sql"

def get_connection(db_path=None):
    """Return a SQLite connection with foreign-key checks enabled."""
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def initialize_database(db_path=None):
    """Create all FINTRIX tables and indexes if they do not exist."""
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
