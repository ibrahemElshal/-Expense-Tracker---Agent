from pathlib import Path
from unittest.mock import patch

import pytest


def test_missing_key_guidance(tmp_path):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    app = Path(__file__).resolve().parents[1] / "app.py"
    from src.database import initialize_database

    with (
        patch("src.database.initialize_database", lambda: initialize_database(tmp_path / "test.db")),
        patch("src.ai_service.create_client", return_value=None),
    ):
        view = AppTest.from_file(str(app)).run()
    assert (tmp_path / "test.db").exists()
    assert not view.exception
    assert "GEMINI_API_KEY" in view.warning[0].value


def test_chat_partial_save_followup_and_extraction_retry(tmp_path):
    from streamlit.testing.v1 import AppTest

    from src.ai_service import ExtractionError
    from src.database import get_history, initialize_database, save_expenses
    from src.schemas import ExtractionResult

    path = tmp_path / "chat.db"
    app = Path(__file__).resolve().parents[1] / "app.py"
    result = ExtractionResult(expenses=[
        dict(category="parking", description="parking", amount="80", needs_clarification=False),
        dict(category="spare_parts", description="قطع غيار", amount=None,
             needs_clarification=True, clarification_question="دفعت كام مقابل قطع الغيار؟"),
    ])
    with (
        patch("src.database.initialize_database", lambda: initialize_database(path)),
        patch("src.ai_service.create_client", return_value=object()),
        patch("src.chat.save_expenses", lambda items: save_expenses(items, path)),
        patch("src.chat.extract_expenses", side_effect=[ExtractionError("Review and retry"), result]) as extract,
    ):
        view = AppTest.from_file(str(app)).run()
        send(view, "دفعت 80 parking واشتريت قطع غيار")
        submission_id = view.session_state.submission_id
        assert view.error[0].value == "Review and retry"
        assert "80 parking" in view.text_area[0].value
        assert get_history(path) == []
        view.button[0].click().run()
        assert "80.00 EGP" in " ".join(t.value for t in view.text)
        assert "دفعت كام مقابل قطع الغيار؟" in " ".join(t.value for t in view.text)
        assert get_history(path)[0]["submission_id"] == submission_id
        send(view, "١٥٠")
        view.run()
        assert not view.exception
        assert extract.call_count == 2
        assert [(r["submission_id"], r["item_index"], r["amount"]) for r in get_history(path)] == [
            (submission_id, 1, 15000), (submission_id, 0, 8000),
        ]


def send(view, text):
    view.text_area[0].input(text)
    view.button[0].click().run()
    return view


def test_retry_save_and_intentional_repeat(tmp_path):
    import sqlite3
    from unittest.mock import Mock

    from streamlit.testing.v1 import AppTest

    from src.database import get_history, initialize_database, save_expenses
    from src.schemas import ExtractionResult

    path = tmp_path / "retry.db"
    result = ExtractionResult(expenses=[
        dict(category="fuel", description="fuel", amount="120", needs_clarification=False),
    ])
    writer = Mock(side_effect=sqlite3.OperationalError("private"))
    with (
        patch("src.database.initialize_database", lambda: initialize_database(path)),
        patch("src.ai_service.create_client", return_value=object()),
        patch("src.chat.save_expenses", writer),
        patch("src.chat.extract_expenses", return_value=result) as extract,
    ):
        view = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
        send(view, "Paid 120 for fuel")
        assert get_history(path) == []
        assert not any(t.value.startswith("Saved") for t in view.text)
        assert "private" not in " ".join(t.value for t in view.text)
        original = writer.call_args.args[0]
        view.run()
        assert writer.call_count == 1
        writer.side_effect = lambda items: save_expenses(items, path)
        view.button[0].click().run()
        view.run()
        assert writer.call_args.args[0] == original
        assert extract.call_count == 1
        assert len(get_history(path)) == 1
        send(view, "Paid 120 for fuel")
        assert len({r["submission_id"] for r in get_history(path)}) == 2


def test_multiple_pending_requires_selection(tmp_path):
    from streamlit.testing.v1 import AppTest

    from src.database import get_history, initialize_database, save_expenses
    from src.schemas import ExtractionResult

    path = tmp_path / "pending.db"
    result = ExtractionResult(expenses=[
        dict(category=category, description=category, amount=None, needs_clarification=True,
             clarification_question=f"How much for {category}?")
        for category in ("parking", "meals")
    ])
    with (
        patch("src.database.initialize_database", lambda: initialize_database(path)),
        patch("src.ai_service.create_client", return_value=object()),
        patch("src.chat.save_expenses", lambda items: save_expenses(items, path)),
        patch("src.chat.extract_expenses", return_value=result) as extract,
    ):
        view = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
        send(view, "Paid for parking and lunch")
        send(view, "150")
        assert "Which expense" in view.error[0].value
        assert get_history(path) == []
        view.selectbox[0].select(1)
        view.button[0].click().run()
        assert get_history(path)[0]["category"] == "meals"
        assert len(view.session_state.pending) == 1
        assert extract.call_count == 1


def test_key_reload_keeps_draft(tmp_path):
    from streamlit.testing.v1 import AppTest

    from src.ai_service import CredentialError
    from src.database import get_history, initialize_database
    from src.schemas import ExtractionResult

    db = tmp_path / "reload.db"
    app = Path(__file__).resolve().parents[1] / "app.py"
    with (
        patch("src.database.initialize_database", lambda: initialize_database(db)),
        patch("src.ai_service.create_client", side_effect=[object(), None, object()]),
        patch("src.chat.extract_expenses", side_effect=[
            CredentialError("Check GEMINI_API_KEY"), ExtractionResult(expenses=[]),
        ]) as extract,
    ):
        view = AppTest.from_file(str(app)).run()
        send(view, "Synthetic expense")
        submission_id = view.session_state.submission_id
        assert view.error[0].value == "Check GEMINI_API_KEY"
        view.run()
        assert view.button[0].disabled
        view.button[1].click().run()
        assert view.text_area[0].value == "Synthetic expense"
        assert view.session_state.submission_id == submission_id
        view.button[0].click().run()
        assert extract.call_count == 2 and not view.exception
        assert get_history(db) == []


def test_real_write_rolls_back_and_retries_entire_batch(tmp_path):
    import sqlite3
    from contextlib import closing

    from streamlit.testing.v1 import AppTest

    from src.database import get_history, initialize_database, save_expenses
    from src.schemas import ExtractionResult

    db = tmp_path / "rollback.db"
    initialize_database(db)
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute("""
            CREATE TRIGGER test_failure BEFORE INSERT ON expenses WHEN NEW.item_index = 1
            BEGIN SELECT RAISE(ABORT, 'synthetic private details'); END
        """)
    result = ExtractionResult(expenses=[
        dict(category=category, description=category, amount=amount, needs_clarification=False)
        for category, amount in [("parking", "50"), ("meals", "200")]
    ])
    app = Path(__file__).resolve().parents[1] / "app.py"
    with (
        patch("src.database.initialize_database", lambda: initialize_database(db)),
        patch("src.ai_service.create_client", return_value=object()),
        patch("src.chat.save_expenses", lambda items: save_expenses(items, db)),
        patch("src.chat.extract_expenses", return_value=result) as extract,
    ):
        view = AppTest.from_file(str(app)).run()
        send(view, "Paid 50 for parking and 200 for lunch")
        assert get_history(db) == []
        assert "Retry save" in view.error[0].value
        assert "private" not in view.error[0].value
        assert not any(t.value.startswith("Saved") for t in view.text)
        with closing(sqlite3.connect(db)) as connection, connection:
            connection.execute("DROP TRIGGER test_failure")
        view.button[0].click().run()
        view.run()
        assert extract.call_count == 1
        assert [r["amount"] for r in get_history(db)] == [20000, 5000]
        assert len([t for t in view.text if t.value.startswith("Saved")]) == 2
