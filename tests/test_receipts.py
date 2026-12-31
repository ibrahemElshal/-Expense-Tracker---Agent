import base64
import json
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import pytest
from google import genai
from google.genai import types
from PIL import Image
from streamlit.testing.v1 import AppTest

from src.ai_service import ExtractionError, extract_expenses
from src.database import get_history, initialize_database, save_expenses
from src.receipts import ReceiptError, validate_receipts


def photo(fmt="PNG"):
    out = BytesIO()
    Image.new("RGB", (32, 16), "white").save(out, format=fmt)
    return out.getvalue()


def receipt(**changes):
    return dict(category="fuel", description="fuel", amount="120.50", currency="EGP",
                expense_date=None, needs_clarification=False, clarification_question=None,
                image_number=1, final_total="120.50", caption_amount=None) | changes


def reply(*items):
    return {"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [
        {"text": json.dumps({"expenses": items})}
    ]}}]}


def mock_client(*items):
    client = Mock()
    client.models.generate_content.return_value = types.GenerateContentResponse.model_validate(reply(*items))
    return client


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
@pytest.mark.parametrize("caption", ["", "Paid 120.5 for fuel"])
def test_sdk_image_and_optional_caption(fmt, caption):
    data = photo(fmt)
    requests = []

    def handle(request):
        requests.append(json.loads(request.content))
        item = receipt(caption_amount="120.5" if caption else None)
        return httpx.Response(200, json=reply(item))

    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        client = genai.Client(api_key="unit-test", vertexai=False,
                              http_options=types.HttpOptions(httpx_client=transport))
        item, = extract_expenses(client, caption, images=[data]).expenses
    assert item.amount == "120.50" and not item.needs_clarification
    request, = requests
    content, = request["contents"]
    parts = content["parts"]
    assert [p["text"] for p in parts if "text" in p] == ([caption] if caption else [])
    assert parts[-1]["inlineData"]["mimeType"] == f"image/{fmt.lower()}"
    assert base64.urlsafe_b64decode(parts[-1]["inlineData"]["data"]) == data
    assert "final_total" in request["generationConfig"]["responseJsonSchema"]["$defs"]["ReceiptCandidate"]["properties"]


@pytest.mark.parametrize("data", [b"", b"fake private image", photo("GIF"), photo()[:40], photo("JPEG")[:-20]])
def test_invalid_batch_never_sent(data):
    client = mock_client()
    with pytest.raises(ReceiptError, match="photo 2") as exc:
        extract_expenses(client, "private", images=[photo(), data])
    assert "private" not in str(exc.value)
    client.models.generate_content.assert_not_called()


def test_size_limits(monkeypatch):
    monkeypatch.setattr("src.receipts.MAX_PIXELS", 10)
    with pytest.raises(ReceiptError, match="Resize"):
        validate_receipts([photo()])
    monkeypatch.setattr("src.receipts.MAX_BYTES", 10)
    with pytest.raises(ReceiptError, match="smaller"):
        validate_receipts([photo()])


@pytest.mark.parametrize("changes, caption, expected", [
    ({"final_total": None}, "", "clearer"),
    ({"caption_amount": "150"}, "fuel 150", "Which amount"),
    ({"amount": "99"}, "", "Which amount"),
    ({"caption_amount": "150"}, "دفعت 150 بنزين", "الصحيح"),
])
def test_uncertain_total_overrides_confident_answer(changes, caption, expected):
    item, = extract_expenses(mock_client(receipt(**changes)), caption, images=[photo()]).expenses
    assert item.amount is None and item.needs_clarification
    assert expected in item.clarification_question


def test_two_equal_purchases_are_distinct():
    client = mock_client(receipt(), receipt(image_number=2))
    items = extract_expenses(client, "", images=[photo(), photo("JPEG")]).expenses
    assert len(items) == 2
    assert len(client.models.generate_content.call_args.kwargs["contents"]) == 2


@pytest.mark.parametrize("items", [[receipt(), receipt()], [receipt(image_number=2)]])
def test_reject_duplicate_or_missing_image_reference(items):
    with pytest.raises(ExtractionError):
        extract_expenses(mock_client(*items), "", images=[photo()])


def test_app_replace_invalid_upload_and_save(tmp_path):
    client = mock_client(receipt())
    path = tmp_path / "test.db"
    app = Path(__file__).resolve().parents[1] / "app.py"
    with (
        patch("src.database.initialize_database", lambda: initialize_database(path)),
        patch("src.ai_service.create_client", return_value=client),
        patch("src.chat.save_expenses", lambda items: save_expenses(items, path)),
    ):
        view = AppTest.from_file(str(app)).run()
        view.file_uploader[0].upload("bad.png", b"oops", "image/png")
        view.button[0].click().run()
        assert "Cannot read" in view.error[0].value
        assert view.file_uploader[0].value
        client.models.generate_content.assert_not_called()
        view.file_uploader[0].set_value([("test.png", photo(), "image/png")])
        view.button[0].click().run()
        assert not view.exception and "120.50 EGP" in " ".join(t.value for t in view.text)
        assert not view.file_uploader[0].value
        view.run()
        row, = get_history(path)
        assert (row["amount"], row["source_type"]) == (12050, "image")
        assert view.session_state.conversation[0][2] == [photo()]
        assert len(view.get("image")) == 1


def test_caption_disagreement_even_if_model_omits_caption_price():
    client = mock_client(receipt())
    item, = extract_expenses(client, "دفعت ١٥٠ بنزين", images=[photo()]).expenses
    assert item.amount is None and "الصحيح" in item.clarification_question


def test_caption_cannot_duplicate_receipt_as_text():
    extra = receipt(image_number=None, final_total=None)
    with pytest.raises(ExtractionError):
        extract_expenses(mock_client(receipt(), extra), "fuel 120.50", images=[photo()])


def test_additional_caption_purchase():
    extra = receipt(image_number=None, final_total=None, category="parking",
                    description="parking", amount="30")
    items = extract_expenses(mock_client(receipt(caption_amount="120.50"), extra),
                             "120.50 fuel and 30 parking", images=[photo()]).expenses
    assert [item.amount for item in items] == ["120.50", "30"]


def test_separate_caption_only_price_is_allowed():
    extra = receipt(image_number=None, final_total=None, category="parking",
                    description="parking", amount="30")
    items = extract_expenses(mock_client(receipt(), extra),
                             "Also paid 30 parking", images=[photo()]).expenses
    assert [item.amount for item in items] == ["120.50", "30"]
