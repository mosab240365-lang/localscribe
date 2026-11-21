"""One transactional SQLite checkpoint per source version and settings."""
import hashlib
import json
from pathlib import Path
import sqlite3

from core import models_root


def job_path(source, model, language):
    source = Path(source).resolve()
    stat = source.stat()
    identity = [str(source), stat.st_size, stat.st_mtime_ns, model, language]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    return models_root().parent / "jobs" / (key + ".sqlite")


class Job:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE IF NOT EXISTS segments (
              id INTEGER PRIMARY KEY, start REAL, end REAL, text TEXT, original TEXT);
        """)

    def state(self):
        return {k: json.loads(v) for k, v in self.db.execute("SELECT * FROM state")}

    def update(self, **values):
        self.db.executemany("INSERT OR REPLACE INTO state VALUES (?,?)",
                            [(k, json.dumps(v)) for k, v in values.items()])

    def save(self, **values):
        with self.db:
            self.update(**values)

    def commit_chunk(self, rows, **values):
        with self.db:
            self.db.executemany("INSERT INTO segments(start,end,text,original) VALUES(?,?,?,?)",
                                [(a,b,t,t) for a,b,t in rows])
            self.update(**values)

    def rows(self, after=0):
        return [dict(r) for r in self.db.execute(
            "SELECT id,start,end,text FROM segments WHERE id>? ORDER BY id", (after,))]

    def edit(self, row, text):
        with self.db:
            self.db.execute("UPDATE segments SET text=? WHERE id=?", (text,row))

    def close(self):
        self.db.close()
