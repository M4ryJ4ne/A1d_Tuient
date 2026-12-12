import os
import sqlite3
from contextlib import closing, contextmanager


class Outbox:
    def __init__(self, path, profile):
        self.path = path
        self.key = (profile.server, profile.ca_sha256)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        with self.connection() as database:
            database.execute("""CREATE TABLE IF NOT EXISTS pending (
                server TEXT, ca TEXT, request_id TEXT NOT NULL, message TEXT NOT NULL,
                PRIMARY KEY (server, ca))""")

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path)) as database, database:
            yield database

    def get(self):
        with self.connection() as database:
            row = database.execute("SELECT request_id, message FROM pending WHERE server=? AND ca=?",
                                   self.key).fetchone()
        return dict(zip(("request_id", "message"), row)) if row else None

    def put(self, data):
        with self.connection() as database:
            result = database.execute("INSERT OR IGNORE INTO pending VALUES (?, ?, ?, ?)",
                                      (*self.key, data["request_id"], data["message"]))
            return result.rowcount == 1

    def remove(self, data):
        with self.connection() as database:
            database.execute("DELETE FROM pending WHERE server=? AND ca=? AND request_id=?",
                             (*self.key, data["request_id"]))
