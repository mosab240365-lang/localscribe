"""One transactional SQLite checkpoint per source version and settings."""
import hashlib
import json
from pathlib import Path
import sqlite3

from core import SHORT_TIMES, model_name, models_root


def job_path(source, model, language):
    source = Path(source).resolve()
    stat = source.stat()
    identity = [str(source), stat.st_size, stat.st_mtime_ns, model, language]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    return models_root().parent / "jobs" / (key + ".sqlite")


def job_paths(source, mode, language):
    """Modes sharing a model share a job; v0.1.2 kept the short one separately."""
    name = model_name(mode)
    keys = [name] + [SHORT_TIMES] * (name == model_name(SHORT_TIMES))
    return [job_path(source, key, language) for key in keys]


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

        self.db.execute("CREATE TABLE IF NOT EXISTS word_timings (segment_id INTEGER PRIMARY KEY, words TEXT NOT NULL)")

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
            for start, end, text, *timing in rows:
                cur = self.db.execute("INSERT INTO segments(start,end,text,original) VALUES(?,?,?,?)",
                                      (start, end, text, text))
                if timing:
                    self.db.execute("INSERT INTO word_timings VALUES (?,?)",
                                    (cur.lastrowid, json.dumps(timing[0], ensure_ascii=False)))
            self.update(**values)

    def rows(self, after=0):
        cursor = self.db.execute("""SELECT id,start,end,text,words FROM segments
            LEFT JOIN word_timings ON segment_id=id WHERE id>? ORDER BY id""", (after,))
        return [dict(r, words=json.loads(r["words"]) if r["words"] else []) for r in cursor]

    def edit(self, row, text):
        with self.db:
            self.db.execute("UPDATE segments SET text=? WHERE id=?", (text,row))

    def close(self):
        self.db.close()
