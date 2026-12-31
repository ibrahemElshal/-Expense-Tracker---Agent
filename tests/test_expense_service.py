import pytest

from src.expense_service import PendingExpense, apply_answer
from src.schemas import ExpenseCandidate


def pending(amount=None, currency="EGP"):
    return PendingExpense("original", 2, "both", ExpenseCandidate(
        amount=amount, currency=currency, description="fuel", category="fuel",
        needs_clarification=True, clarification_question="What was the exact payment?",
    ))


@pytest.mark.parametrize("answer", ["about 150", "120 or 150", "-150", "0", "1.234", "EGP"])
def test_invalid_reply_does_not_confirm(answer):
    with pytest.raises(ValueError):
        apply_answer(pending(), answer)


def test_currency_only_reply_preserves_reported_amount_and_identity():
    item = apply_answer(pending("1.234", None), "KWD")
    assert (item.amount, item.currency, item.submission_id, item.item_index, item.source_type) == (
        1234, "KWD", "original", 2, "both",
    )


def test_currency_required_when_ambiguous():
    with pytest.raises(ValueError):
        apply_answer(pending(None, None), "150")
    item = apply_answer(pending(None, None), "١٥٠ USD")
    assert (item.amount, item.currency) == (15000, "USD")
