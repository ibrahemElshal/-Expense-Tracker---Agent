import sqlite3
from pathlib import Path
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

from src.database import get_history, initialize_database, save_expenses
from src.schemas import ConfirmedExpense

APP = Path(__file__).resolve().parents[1] / "app.py"


def open_history(db, read=None):
    if read is None:
        read = lambda: get_history(db)
    with (
        patch("src.database.initialize_database", lambda: initialize_database(db)),
        patch("src.database.get_history", read),
        patch("src.ai_service.create_client") as create_client,
    ):
        view = AppTest.from_file(str(APP), default_timeout=30)
        view.switch_page("src/history.py").run()
        create_client.assert_not_called()
    assert not view.exception
    return view


def test_empty_history_and_read_failure_are_distinct(tmp_path):
    db = tmp_path / "expenses.db"
    empty = open_history(db)
    assert "No expenses" in empty.info[0].value
    failure = open_history(db, Mock(side_effect=sqlite3.OperationalError("private db path")))
    assert "Could not read" in failure.error[0].value
    assert "private" not in failure.error[0].value
    assert not failure.info


def test_history_after_new_session(tmp_path):
    db = tmp_path / "expenses.db"
    assert open_history(db).info
    save_expenses([
        ConfirmedExpense(submission_id="first", item_index=0, amount=12050, currency="EGP",
                         category="fuel", description="بنزين", expense_date="2026-12-30",
                         source_type="both"),
        ConfirmedExpense(submission_id="second", item_index=0, amount=1234, currency="KWD",
                         category="parking", description="Parking garage", source_type="text"),
    ], db)
    table = open_history(db).dataframe[0].value
    assert list(table.columns) == [
        "Amount", "Currency", "Category", "Description", "Purchase date", "Source", "Saved (UTC)",
    ]
    assert table["Amount"].tolist() == ["1.234", "120.50"]
    assert table["Currency"].tolist() == ["KWD", "EGP"]
    assert table["Category"].tolist() == ["Parking", "Fuel"]
    assert table["Description"].tolist() == ["Parking garage", "بنزين"]
    assert table["Purchase date"].tolist() == ["—", "2026-12-30"]
    assert table["Source"].tolist() == ["Text", "Text and receipt"]
    assert table["Saved (UTC)"].iloc[0] >= table["Saved (UTC)"].iloc[1]


def test_failed_draft_survives_history_navigation(tmp_path):
    from io import BytesIO

    from PIL import Image

    from src.ai_service import ExtractionError

    db = tmp_path / "draft.db"
    buffer = BytesIO()
    Image.new("RGB", (32, 16)).save(buffer, format="PNG")
    image = buffer.getvalue()
    with (
        patch("src.database.initialize_database", lambda: initialize_database(db)),
        patch("src.database.get_history", lambda: get_history(db)),
        patch("src.ai_service.create_client", return_value=object()),
        patch("src.chat.extract_expenses", side_effect=ExtractionError("Retry later")) as extract,
    ):
        view = AppTest.from_file(str(APP)).run()
        view.text_area[0].input("120 fuel")
        view.file_uploader[0].upload("receipt.png", image, "image/png")
        view.button[0].click().run()
        original_id = view.session_state.submission_id
        view.switch_page("src/history.py").run()
        assert "No expenses" in view.info[0].value
        view.switch_page("src/report.py").run()
        assert view.text_area[0].value == "120 fuel"
        next(button for button in view.button if button.label.startswith("Send")).click().run()
        assert extract.call_count == 2
        assert extract.call_args.kwargs["images"] == [image]
        assert view.session_state.submission_id == original_id
