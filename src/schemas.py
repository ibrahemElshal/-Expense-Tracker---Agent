"""Gemini returns decimal strings. Only confirmed integer minor units reach SQLite."""

import re
from datetime import date
from decimal import Decimal, localcontext
from typing import Literal, Self

from iso4217 import Currency
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Category = Literal["fuel", "parking", "spare_parts", "meals", "other"]
Source = Literal["text", "image", "both"]
MAX_INTEGER = 2**63 - 1


def currency_digits(code: str) -> int:
    try:
        digits = Currency(code).exponent
    except ValueError:
        raise ValueError("Expected an ISO currency code") from None
    if digits is None:
        raise ValueError("Currency has no defined minor units")
    return digits


def format_major_units(amount: int, currency: str) -> str:
    digits = currency_digits(currency)
    return f"{Decimal(amount).scaleb(-digits):.{digits}f}"


def to_minor_units(amount: str, currency: str = "EGP") -> int:
    if not isinstance(amount, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", amount):
        raise ValueError("Expected an exact decimal string")
    # Keep every digit until we have checked for fractional minor units.
    with localcontext() as context:
        context.prec = len(amount) + 4
        units = Decimal(amount).scaleb(currency_digits(currency))
    if units != units.to_integral_value() or not 0 < units <= MAX_INTEGER:
        raise ValueError("Expected a positive, representable whole number of minor units")
    return int(units)


class ExpenseDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True,
                              hide_input_in_errors=True)
    category: Category
    description: str = Field(min_length=1, max_length=500)
    expense_date: date | None = None


class ExpenseCandidate(ExpenseDetails):
    amount: str | None = Field(max_length=64)
    currency: str | None = "EGP"  # Explicit null means ambiguous.
    needs_clarification: bool = Field(strict=True)
    clarification_question: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def check_clarification(self) -> Self:
        if self.needs_clarification != (self.clarification_question is not None):
            raise ValueError("Pending items require a clarification question")
        if (self.amount is None or self.currency is None) and not self.needs_clarification:
            raise ValueError("Missing amount or ambiguous currency requires clarification")
        return self


class ExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    expenses: list[ExpenseCandidate]


class ConfirmedExpense(ExpenseDetails):
    submission_id: str = Field(min_length=1)
    item_index: int = Field(strict=True, ge=0, le=MAX_INTEGER)
    amount: int = Field(strict=True, gt=0, le=MAX_INTEGER)
    currency: str = "EGP"
    source_type: Source

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, code: str) -> str:
        code = code.upper()
        currency_digits(code)
        return code

    @classmethod
    def from_candidate(cls, item: ExpenseCandidate, submission_id: str,
                       item_index: int, source_type: Source) -> Self:
        if item.needs_clarification or item.amount is None or item.currency is None:
            raise ValueError("Resolve the clarification before saving")
        currency = item.currency.upper()
        return cls(
            submission_id=submission_id,
            item_index=item_index,
            source_type=source_type,
            amount=to_minor_units(item.amount, currency),
            currency=currency,
            category=item.category,
            description=item.description,
            expense_date=item.expense_date,
        )


class ReceiptCandidate(ExpenseCandidate):
    image_number: int | None = Field(ge=1)
    final_total: str | None = Field(max_length=64)
    caption_amount: str | None = Field(max_length=64)


class ReceiptResult(ExtractionResult):
    expenses: list[ReceiptCandidate]
