import pytest
from pydantic import ValidationError

from src.schemas import ConfirmedExpense, ExpenseCandidate, ExtractionResult, to_minor_units


@pytest.mark.parametrize("amount, currency, expected", [
    ("120.50", "EGP", 12050), ("0.29", "USD", 29), ("1.234", "KWD", 1234),
    ("101", "JPY", 101), ("92233720368547758.07", "EGP", 2**63 - 1),
])
def test_exact_minor_units(amount, currency, expected):
    assert to_minor_units(amount, currency) == expected


@pytest.mark.parametrize("amount", [
    None, 1.2, "0", "-1", "1.001", "1.00000000000000000000000000000001",
    "about 5", "1e2", "NaN", "Infinity", "92233720368547758.08",
])
def test_never_guess_or_round(amount):
    with pytest.raises(ValueError):
        to_minor_units(amount)


def test_mixed_extraction():
    response = ExtractionResult.model_validate_json("""
        {"expenses": [
            {"amount":"80", "category":"parking", "description":"parking",
             "needs_clarification":false},
            {"amount":null, "category":"spare_parts", "description":"قطع غيار",
             "needs_clarification":true, "clarification_question":"دفعت كام؟"}
        ]}
    """)
    parking, parts = response.expenses
    ready = ConfirmedExpense.from_candidate(parking, "a", 0, "text")
    assert (ready.amount, ready.currency) == (8000, "EGP")
    with pytest.raises(ValueError):
        ConfirmedExpense.from_candidate(parts, "a", 1, "text")


@pytest.mark.parametrize("changes", [
    {"amount": None}, {"amount": 0.1}, {"currency": None}, {"category": "unknown"},
    {"expense_date": "2026-02-30"}, {"description": " "}, {"needs_clarification": True},
    {"clarification_question": "Which total?"}, {"submission_id": "untrusted"},
])
def test_invalid_extraction(changes):
    values = dict(amount="10", category="fuel", description="بنزين", needs_clarification=False)
    with pytest.raises(ValidationError):
        ExpenseCandidate(**(values | changes))


@pytest.mark.parametrize("code", ["$", "XXX", "ZZZ", ""])
def test_unknown_currency_cannot_be_confirmed(code):
    item = ExpenseCandidate(amount="20", currency=code, category="fuel",
                            description="fuel", needs_clarification=False)
    with pytest.raises(ValueError):
        ConfirmedExpense.from_candidate(item, "a", 0, "image")


@pytest.mark.parametrize("amount", [True, 0, -1, 2.5, "100", 2**63])
def test_confirmed_amount_requires_positive_sqlite_integer(amount):
    with pytest.raises(ValidationError):
        ConfirmedExpense(submission_id="a", item_index=0, source_type="text",
                         category="fuel", description="fuel", amount=amount)


def test_currency_clarification_keeps_original_identity():
    pending = ExpenseCandidate(amount="1.234", currency=None, category="meals",
                               description="lunch", needs_clarification=True,
                               clarification_question="Which currency?")
    with pytest.raises(ValueError):
        ConfirmedExpense.from_candidate(pending, "original", 2, "image")
    answer = ExpenseCandidate(**(pending.model_dump() | {
        "currency": "kwd", "needs_clarification": False, "clarification_question": None,
    }))
    ready = ConfirmedExpense.from_candidate(answer, "original", 2, "image")
    assert (ready.currency, ready.amount) == ("KWD", 1234)
    assert (ready.submission_id, ready.item_index) == ("original", 2)
