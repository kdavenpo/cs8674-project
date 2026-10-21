"""Open the project database, creating it from db/schema.sql when it is new."""
import sqlite3
from pathlib import Path 

SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema.sql"

def connect(path):
    """Connect with foreign keys on. A new database gets the schema first."""
    path = str(path)
    is_new = path == ":memory:" or not Path(path).exists()
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys = ON")
    if is_new:
        con.executescript(SCHEMA.read_text(encoding="utf-8"))
    return con 
