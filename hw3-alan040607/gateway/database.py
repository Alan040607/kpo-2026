import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(os.getenv("DATA_DIR", "data/gateway"))


@contextmanager
def database():
    connection = sqlite3.connect(ROOT / "gateway.sqlite")
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize():
    ROOT.mkdir(parents=True, exist_ok=True)
    with database() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS submissions (
            id TEXT PRIMARY KEY, student TEXT NOT NULL, assignment_id TEXT NOT NULL,
            artifact_id TEXT, report_id TEXT, status TEXT NOT NULL,
            error_message TEXT, created_at TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS assignment_idx ON submissions(assignment_id)")
        db.execute("UPDATE submissions SET status='error', error_message=? WHERE status='processing'",
                   ("Обработка прервана перезапуском Gateway. Результат неизвестен.",))


def update(submission_id, **fields):
    allowed = {"artifact_id", "report_id", "status", "error_message"}
    if not fields or not fields.keys() <= allowed:
        raise ValueError("Invalid submission fields")
    with database() as db:
        db.execute("UPDATE submissions SET " + ", ".join(f"{key}=?" for key in fields) + " WHERE id=?",
                   (*fields.values(), submission_id))
