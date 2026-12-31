"""Gemini Developer API configuration and multimodal expense extraction."""

import os
import re
import time
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import httpx
from dotenv import dotenv_values
from google import genai
from google.genai import errors, types

from src.prompts import EXTRACTION_PROMPT, RECEIPT_PROMPT
from src.receipts import validate_receipts
from src.schemas import ReceiptCandidate, ReceiptResult
from src.schemas import ExpenseCandidate, ExtractionResult, currency_digits, to_minor_units

MODEL = "gemini-3.6-flash"

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def create_client(env_file: Path = ENV_FILE) -> genai.Client | None:
    """Prefer the environment over a project-local development key."""
    key = os.getenv("GEMINI_API_KEY")
    if key is None:
        key = dotenv_values(env_file, interpolate=False).get("GEMINI_API_KEY")
    key = (key or "").strip()
    if not key or key == "your_gemini_api_key_here":
        return None
    return genai.Client(api_key=key, vertexai=False)


class ExtractionError(Exception):
    """Only safe, actionable messages should be shown in the UI."""


class CredentialError(ExtractionError):
    """Gemini rejected the configured credentials."""


def response_schema(with_images: bool = False) -> dict:
    schema = (ReceiptResult if with_images else ExtractionResult).model_json_schema()
    item = schema["$defs"]["ReceiptCandidate" if with_images else "ExpenseCandidate"]
    item["required"] = list(item["properties"])
    # Gemini supports a subset of JSON Schema. Pydantic enforces lengths locally.
    for field in item["properties"].values():
        for part in [field, *field.get("anyOf", [])]:
            for key in ("default", "minLength", "maxLength"):
                part.pop(key, None)
    return schema


def _is_credential_error(error: errors.APIError) -> bool:
    if error.code in (401, 403):
        return True
    if error.code != 400 or not isinstance(error.details, dict):
        return False
    payload = error.details.get("error", error.details)
    if not isinstance(payload, dict):
        return False
    details = payload.get("details") or []
    return isinstance(details, list) and any(
        isinstance(detail, dict) and detail.get("reason") in ("API_KEY_INVALID", "API_KEY_EXPIRED")
        for detail in details
    )


def _generate(client: genai.Client, text: str, progress: Callable[[str], None],
              receipts: list[tuple[str, bytes]]):
    contents = [types.Part.from_text(text=text)] if text.strip() else []
    for mime, data in receipts:
        contents.append(types.Part.from_bytes(data=data, mime_type=mime))
    config = types.GenerateContentConfig(
        system_instruction=EXTRACTION_PROMPT + (RECEIPT_PROMPT if receipts else ""),
        response_mime_type="application/json",
        response_json_schema=response_schema(bool(receipts)),
        http_options=types.HttpOptions(timeout=30000, retry_options=types.HttpRetryOptions(attempts=1)),
    )
    max_retries = 3
    for attempt in range(max_retries + 1):
        try:
            return client.models.generate_content(model=MODEL, contents=contents, config=config)
        except errors.APIError as exc:
            if _is_credential_error(exc):
                raise CredentialError(
                    "Gemini rejected access. Check GEMINI_API_KEY and the key's Gemini permissions, then send again."
                ) from None
            if exc.code == 413:
                raise ExtractionError("Gemini could not accept this upload. Use smaller receipt photos.") from None
            if exc.code not in (408, 429) and not 500 <= exc.code < 600:
                raise ExtractionError("Gemini rejected the request. Check the message and photos, then send again.") from None
        except (httpx.TransportError, TimeoutError, ConnectionError):
            pass
        except ValueError:
            raise ExtractionError("Invalid Gemini response. Send the draft again.") from None
        except Exception:
            raise ExtractionError("Gemini request failed. Check your configuration and retry.") from None
        if attempt < max_retries:
            delay = 2**attempt
            progress(f"Gemini unavailable. Retry {attempt + 1}/{max_retries} in {delay}s.")
            time.sleep(delay)
    raise ExtractionError("Gemini is still unavailable. Please retry later.")


def _check_amount(item: ExpenseCandidate, text: str | None) -> ExpenseCandidate:
    if item.currency is not None:
        currency_digits(item.currency)
    if item.amount is None:
        return item
    if item.currency is not None:
        to_minor_units(item.amount, item.currency)
    elif not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", item.amount) or Decimal(item.amount) <= 0:
        raise ValueError("Invalid amount")

    if text is None:  # Receipt evidence was checked separately.
        return item

    # A plausible number in valid JSON can still be invented. Require text evidence.
    normalized = text.replace("٫", ".").lower()
    for match in re.finditer(r"\d+(?:[.,٬]\d+)*", normalized):
        number = match.group()
        if "," in number or "٬" in number or number.count(".") > 1:
            continue  # Avoid matching a fragment of an ambiguous number.
        if Decimal(number) != Decimal(item.amount):
            continue
        before = normalized[:match.start()].rstrip()
        after = normalized[match.end():].lstrip()
        uncertain = r"(?:\babout|\baround|\broughly|\bapprox(?:imately)?\.?|~|حوالي|تقريب[اً]*)"
        if re.search(uncertain + r"\s*[$€£]?$", before) or re.match(uncertain, after):
            continue
        if re.search(r"(?:[-–/]|\bor|أو|او)$", before) or re.match(r"(?:[-–/]|or\b|أو|او)\s*\d", after):
            continue
        return item
    if re.search("[ء-ي]", text):
        question = f"دفعت كام بالضبط مقابل {item.description}؟"
    else:
        question = f"How much exactly did you pay for {item.description}?"
    return ExpenseCandidate.model_validate({
        **item.model_dump(), "amount": None, "needs_clarification": True,
        "clarification_question": question,
    })


def _receipt_item(raw: ReceiptCandidate, text: str, single_price: str | None) -> ExpenseCandidate:
    item = ExpenseCandidate.model_validate(raw.model_dump(
        exclude={"image_number", "final_total", "caption_amount"}
    ))
    if raw.image_number is None:
        if not text.strip() or raw.final_total is not None or raw.caption_amount is not None:
            raise ValueError("Unattributed receipt data")
        return _check_amount(item, text)

    for value in (raw.final_total, raw.caption_amount, item.amount):
        if value is not None and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
            raise ValueError("Invalid receipt evidence")

    arabic = re.search("[ء-ي]", text or item.description)
    if raw.final_total is None:
        question = (f"ممكن صورة أوضح أو المبلغ المدفوع مقابل {item.description}؟" if arabic
                    else f"Can you send a clearer photo or the exact amount for {item.description}?")
    elif any(value is not None and Decimal(value) != Decimal(raw.final_total)
             for value in (raw.caption_amount, item.amount, single_price)):
        question = (f"إيه المبلغ الصحيح مقابل {item.description}؟" if arabic
                    else f"Which amount is correct for {item.description}?")
    else:
        return _check_amount(item, None)
    return ExpenseCandidate.model_validate({
        **item.model_dump(), "amount": None, "needs_clarification": True,
        "clarification_question": question,
    })


def _receipt_expenses(payload: str, text: str, count: int) -> ExtractionResult:
    result = ReceiptResult.model_validate_json(payload, strict=True)
    # Cross-check a lone caption number even if Gemini missed it. With several
    # purchases a number may instead describe a different expense.
    numbers = re.findall(r"\d+(?:[.,٬]\d+)*", text.replace("٫", "."))
    single_price = None
    if count == len(result.expenses) == len(numbers) == 1:
        if re.fullmatch(r"\d+(?:\.\d+)?", numbers[0]):
            single_price = numbers[0]

    seen = set()
    expenses = []
    for raw in result.expenses:
        if raw.image_number is not None:
            if raw.image_number > count or raw.image_number in seen:
                raise ValueError("Invalid or repeated receipt reference")
            seen.add(raw.image_number)
        expenses.append(_receipt_item(raw, text, single_price))

    # Reject a possible duplicate when only one price supports both entries.
    if len(numbers) == 1:
        totals = {Decimal(raw.final_total) for raw in result.expenses if raw.final_total}
        for raw in result.expenses:
            if raw.image_number is None and raw.amount and Decimal(raw.amount) in totals:
                raise ValueError("Ambiguous caption attribution")
    return ExtractionResult(expenses=expenses)


def extract_expenses(client: genai.Client, text: str,
                     progress: Callable[[str], None] = lambda message: None,
                     *, images: list[bytes] | None = None) -> ExtractionResult:
    """Extract only. The caller owns submission identity and any future writes."""
    receipts = validate_receipts(images or [])
    if not text.strip() and not receipts:
        return ExtractionResult(expenses=[])
    response = _generate(client, text, progress, receipts)
    try:
        if not response.candidates or response.candidates[0].finish_reason != types.FinishReason.STOP:
            raise ValueError("Incomplete output")
        if receipts:
            return _receipt_expenses(response.text, text, len(receipts))
        result = ExtractionResult.model_validate_json(response.text, strict=True)
        return ExtractionResult(expenses=[_check_amount(item, text) for item in result.expenses])
    except (ValueError, TypeError, AttributeError):
        raise ExtractionError("Invalid or incomplete Gemini response. Review your message and retry.") from None
