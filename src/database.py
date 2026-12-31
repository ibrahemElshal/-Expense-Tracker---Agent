"""Local expense storage. Each operation owns and closes its connection."""

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from src.schemas import ConfirmedExpense

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "expenses.db"


def initialize_database(path: Path = DB_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY,
                submission_id TEXT NOT NULL CHECK(length(trim(submission_id)) > 0),
                item_index INTEGER NOT NULL CHECK(typeof(item_index) = 'integer' AND item_index >= 0),
                amount INTEGER NOT NULL CHECK(typeof(amount) = 'integer' AND amount > 0),
                currency TEXT NOT NULL DEFAULT 'EGP' CHECK(currency GLOB '[A-Z][A-Z][A-Z]'),
                category TEXT NOT NULL CHECK(category IN ('fuel','parking','spare_parts','meals','other')),
                description TEXT NOT NULL CHECK(length(trim(description)) > 0),
                expense_date TEXT,
                source_type TEXT NOT NULL CHECK(source_type IN ('text','image','both')),
                created_at TEXT NOT NULL,
                UNIQUE (submission_id, item_index)
            )
        """)


def save_expenses(items: list[ConfirmedExpense], path: Path = DB_PATH) -> list[int]:
    """Return committed IDs in input order. A changed retry aborts the batch."""
    ids = []
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        for item in items:
            if not isinstance(item, ConfirmedExpense):
                raise TypeError("Only confirmed expenses can be saved")
            values = item.model_dump(mode="json")
            db.execute("""
                INSERT INTO expenses (submission_id, item_index, amount, currency,
                                      category, description, expense_date, source_type, created_at)
                VALUES (:submission_id, :item_index, :amount, :currency,
                        :category, :description, :expense_date, :source_type, :created_at)
                ON CONFLICT(submission_id, item_index) DO NOTHING
            """, {**values, "created_at": datetime.now(timezone.utc).isoformat(timespec="microseconds")})
            row = db.execute("""
                SELECT * FROM expenses WHERE submission_id = :submission_id AND item_index = :item_index
            """, values).fetchone()
            if row is None or any(row[key] != value for key, value in values.items()):
                raise sqlite3.IntegrityError("Submission item differs from the saved expense")
            ids.append(row["id"])
    return ids


def get_history(path: Path = DB_PATH) -> list[sqlite3.Row]:
    """Return committed records newest first. Let read errors reach the caller."""
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        return db.execute("SELECT * FROM expenses ORDER BY created_at DESC, id DESC").fetchall()
