import sqlite3
from contextlib import closing
from datetime import datetime, timezone

import pytest

from src.database import get_history, initialize_database, save_expenses
from src.schemas import ConfirmedExpense, ExpenseCandidate


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "data" / "test.db"
    initialize_database(path)
    return path


def expense(submission="a", index=0, amount="120.50"):
    item = ExpenseCandidate(amount=amount, category="fuel", description="O'Brien's بنزين",
                            expense_date="2026-12-30", needs_clarification=False)
    return ConfirmedExpense.from_candidate(item, submission, index, "both")


def test_persistence_and_history(db):
    assert get_history(db) == []
    ids = save_expenses([expense(), expense(index=1)], db)
    initialize_database(db)
    rows = get_history(db)
    assert [r["id"] for r in rows] == ids[::-1]
    row = dict(rows[1])
    assert datetime.fromisoformat(row.pop("created_at")).tzinfo == timezone.utc
    assert row.pop("id") == ids[0]
    assert row == expense().model_dump(mode="json")
    assert row["amount"] == 12050


def test_retry_and_intentional_repeat(db):
    first = save_expenses([expense()], db)
    original = dict(get_history(db)[0])
    assert save_expenses([expense()], db) == first
    assert dict(get_history(db)[0]) == original
    assert save_expenses([expense("b")], db) != first
    assert len(get_history(db)) == 2


def test_conflicting_retry_rolls_back_batch(db):
    save_expenses([expense()], db)
    with pytest.raises(sqlite3.IntegrityError):
        save_expenses([expense("b"), expense(amount="1")], db)
    assert [row["submission_id"] for row in get_history(db)] == ["a"]
    save_expenses([expense("b"), expense()], db)
    assert len(get_history(db)) == 2


def test_failed_read_is_not_empty_history(tmp_path):
    with pytest.raises(sqlite3.Error):
        get_history(tmp_path / "missing.db")


def test_sqlite_constraints(db):
    save_expenses([expense()], db)
    with closing(sqlite3.connect(db)) as connection:
        for amount, index in [(0, 0), (1.2, 0), (100, -1)]:
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute("UPDATE expenses SET amount = ?, item_index = ?", (amount, index))
