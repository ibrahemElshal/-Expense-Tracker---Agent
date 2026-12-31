import json
from unittest.mock import Mock, patch

import httpx
import pytest
from google import genai
from google.genai import types

from src.ai_service import MODEL, ExtractionError, extract_expenses


def candidate(amount="120", category="fuel", description="بنزين", question=None, **changes):
    return dict(amount=amount, category=category, description=description,
                currency="EGP", expense_date=None, needs_clarification=bool(question),
                clarification_question=question) | changes


def response(*items):
    return types.GenerateContentResponse.model_validate({
        "candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [
            {"text": json.dumps({"expenses": items})}
        ]}}]
    })


def extract(text, *items):
    client = Mock()
    client.models.generate_content.return_value = response(*items)
    return extract_expenses(client, text).expenses


def test_sdk_round_trip_without_network():
    def handle(request):
        assert MODEL in request.url.path
        body = json.loads(request.content)
        assert body["contents"][0]["parts"][0]["text"] == "دفعت 120 بنزين"
        assert "untrusted" in str(body["systemInstruction"])
        config = body["generationConfig"]
        assert config["responseMimeType"] == "application/json"
        assert "expenses" in config["responseJsonSchema"]["properties"]
        return httpx.Response(200, json=response(candidate()).model_dump(
            mode="json", by_alias=True, exclude_none=True))

    with httpx.Client(transport=httpx.MockTransport(handle)) as transport:
        client = genai.Client(api_key="unit-test", vertexai=False,
                              http_options=types.HttpOptions(httpx_client=transport))
        item, = extract_expenses(client, "دفعت 120 بنزين").expenses
    assert (item.category, item.amount, item.currency) == ("fuel", "120", "EGP")


def test_two_expenses():
    items = extract("Paid 50 for parking and 200 for lunch",
                    candidate("50", "parking", "parking"), candidate("200", "meals", "lunch"))
    assert [(i.category, i.amount) for i in items] == [("parking", "50"), ("meals", "200")]


def test_mixed_pending():
    items = extract("دفعت ٨٠ parking واشتريت قطع غيار", candidate("80", "parking", "parking"),
                    candidate(None, "spare_parts", "قطع غيار", "دفعت كام مقابل قطع الغيار؟"))
    assert items[0].amount == "80"
    assert items[1].amount is None and items[1].clarification_question == "دفعت كام مقابل قطع الغيار؟"


@pytest.mark.parametrize("text", ["About 120 for fuel", "دفعت حوالي 120 بنزين", "اشتريت بنزين", "fuel 12"])
def test_unsupported_amount_requires_answer(text):
    item, = extract(text, candidate())
    assert item.amount is None and item.needs_clarification and item.clarification_question


def test_no_expenses():
    assert extract("Hello") == []
    client = Mock()
    assert not extract_expenses(client, " ").expenses
    client.models.generate_content.assert_not_called()


@pytest.mark.parametrize("bad", ["private input", "{}", '{"expenses": [null]}',
                                 '{"expenses":[{"amount":"100"}]}'])
def test_invalid_output_is_private(bad):
    client = Mock()
    result = response()
    result.candidates[0].content.parts[0].text = bad
    client.models.generate_content.return_value = result
    with pytest.raises(ExtractionError, match="Invalid") as exc:
        extract_expenses(client, "private input")
    assert "private" not in str(exc.value)
    assert client.models.generate_content.call_count == 1


@patch("src.ai_service.time.sleep")
def test_timeout_retry_budget(sleep):
    client = Mock()
    progress = Mock()
    client.models.generate_content.side_effect = TimeoutError("private input")
    with pytest.raises(ExtractionError, match="retry later"):
        extract_expenses(client, "private input", progress)
    assert client.models.generate_content.call_count == 4
    assert [call.args[0] for call in sleep.call_args_list] == [1, 2, 4]
    assert progress.call_count == 3


@pytest.mark.parametrize("text", ["120 or 150 for fuel", "fuel 120-150", "fuel 120,000",
                                  "fuel 120 تقريباً", "fuel -120"])
def test_ambiguous_number_is_not_confirmed(text):
    item, = extract(text, candidate())
    assert item.amount is None and item.needs_clarification


@patch("src.ai_service.time.sleep")
def test_sdk_rate_limit_then_recovery(sleep):
    replies = [
        httpx.Response(429, json={"error": {"code": 429, "message": "rate limited"}}),
        httpx.Response(200, json=response().model_dump(mode="json", by_alias=True, exclude_none=True)),
    ]
    progress = Mock()
    with httpx.Client(transport=httpx.MockTransport(lambda request: replies.pop(0))) as transport:
        client = genai.Client(api_key="unit-test", vertexai=False,
                              http_options=types.HttpOptions(httpx_client=transport))
        assert not extract_expenses(client, "Hello", progress).expenses
    progress.assert_called_once()
    sleep.assert_called_once_with(1)


@pytest.mark.parametrize("code, reason, message, attempts", [
    (400, "API_KEY_INVALID", "GEMINI_API_KEY", 1),
    (403, None, "GEMINI_API_KEY", 1),
    (413, None, "smaller receipt photos", 1),
    (500, None, "retry later", 4),
])
def test_sdk_permanent_errors_and_outage_budget(code, reason, message, attempts, caplog):
    from src.ai_service import CredentialError

    private_marker = "synthetic-confidential-details"
    requests = Mock()

    def handle(request):
        requests()
        return httpx.Response(code, json={"error": {
            "code": code, "message": private_marker, "details": [{"reason": reason}],
        }})

    progress = Mock()
    with (
        patch("src.ai_service.time.sleep") as sleep,
        httpx.Client(transport=httpx.MockTransport(handle)) as transport,
    ):
        client = genai.Client(api_key="test-secret", vertexai=False,
                              http_options=types.HttpOptions(httpx_client=transport))
        error_class = CredentialError if message == "GEMINI_API_KEY" else ExtractionError
        with pytest.raises(error_class, match=message) as caught:
            extract_expenses(client, private_marker, progress)
    assert requests.call_count == attempts
    assert sleep.call_count == progress.call_count == attempts - 1
    assert private_marker not in str(caught.value) + caplog.text
    assert "test-secret" not in str(caught.value) + caplog.text
