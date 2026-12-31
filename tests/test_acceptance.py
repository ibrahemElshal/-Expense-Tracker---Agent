"""Exercise the report-to-history flow with the SDK transport mocked."""

import json
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from google import genai
from google.genai import types
from PIL import Image, ImageDraw
from streamlit.testing.v1 import AppTest

from src.database import get_history, initialize_database, save_expenses

APP = Path(__file__).resolve().parents[1] / "app.py"


def item(amount, category, description, **evidence):
    return {
        "amount": amount, "currency": "EGP", "category": category, "description": description,
        "expense_date": None, "needs_clarification": False, "clarification_question": None,
        **evidence,
    }


def receipt_photo():
    photo = Image.new("RGB", (320, 160), "white")
    ImageDraw.Draw(photo).multiline_text(
        (20, 15), "SYNTHETIC FUEL RECEIPT\nSubtotal    100.00\nTax          20.50\nTOTAL EGP   120.50",
        fill="black",
    )
    buffer = BytesIO()
    photo.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.mark.parametrize("text, with_receipt, expected", [
    ("دفعت 120 بنزين", False, [(12000, "fuel", "text")]),
    ("Paid 50 for parking and 200 for lunch", False,
     [(5000, "parking", "text"), (20000, "meals", "text")]),
    ("", True, [(12050, "fuel", "image")]),
    ("Paid 120.50 for fuel", True, [(12050, "fuel", "both")]),
    ("Hello", False, []),
])
def test_report_reaches_history(tmp_path, text, with_receipt, expected):
    database = tmp_path / "expenses.db"
    requests = []

    def gemini_response(request):
        body = json.loads(request.content)
        parts = body["contents"][0]["parts"]
        assert [part["text"] for part in parts if "text" in part] == ([text] if text else [])
        assert sum("inlineData" in part for part in parts) == int(with_receipt)
        requests.append(body)
        if with_receipt:
            expenses = [item("120.50", "fuel", "fuel", image_number=1, final_total="120.50",
                             caption_amount="120.50" if text else None)]
        elif text.startswith("دفعت"):
            expenses = [item("120", "fuel", "بنزين")]
        elif text.startswith("Paid"):
            expenses = [item("50", "parking", "parking"), item("200", "meals", "lunch")]
        else:
            expenses = []
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": json.dumps({"expenses": expenses})}]},
        }]})

    with (
        httpx.Client(transport=httpx.MockTransport(gemini_response)) as transport,
        patch("src.database.initialize_database", lambda: initialize_database(database)),
        patch("src.database.get_history", lambda: get_history(database)),
        patch("src.chat.save_expenses", lambda items: save_expenses(items, database)),
        patch("src.ai_service.create_client") as create_client,
    ):
        create_client.return_value = genai.Client(
            api_key="unit-test", vertexai=False, http_options=types.HttpOptions(httpx_client=transport)
        )
        view = AppTest.from_file(str(APP), default_timeout=30).run()
        if text:
            view.text_area[0].input(text)
        if with_receipt:
            view.file_uploader[0].upload("synthetic.png", receipt_photo(), "image/png")
        view.button[0].click().run()
        assert not view.exception
        view.run()
        rows = list(reversed(get_history(database)))
        assert [(row["amount"], row["category"], row["source_type"]) for row in rows] == expected
        assert len(requests) == 1
        view.switch_page("src/history.py").run()
        assert not view.exception
        if expected:
            assert len(view.dataframe[0].value) == len(expected)
        else:
            assert "No expenses" in view.info[0].value
