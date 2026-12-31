"""Turn extraction results and explicit clarification answers into save batches."""

import re
from dataclasses import dataclass

from src.schemas import ConfirmedExpense, ExpenseCandidate, Source

NUMBER = r"[0-9]+(?:\.[0-9]+)?"
ANSWER = re.compile(rf"(?:(?P<amount>{NUMBER})(?:\s*(?P<currency>[A-Za-z]{{3}}))?|(?P<code>[A-Za-z]{{3}}))")
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")


@dataclass(frozen=True)
class PendingExpense:
    submission_id: str
    index: int
    source: Source
    candidate: ExpenseCandidate

    def confirm(self, candidate: ExpenseCandidate) -> ConfirmedExpense:
        return ConfirmedExpense.from_candidate(candidate, self.submission_id, self.index, self.source)


def is_short_answer(text: str) -> bool:
    return bool(ANSWER.fullmatch(text.strip().translate(DIGITS)))


def apply_answer(item: PendingExpense, text: str) -> ConfirmedExpense:
    match = ANSWER.fullmatch(text.strip().translate(DIGITS))
    if not match:
        raise ValueError("Enter the exact amount and, if needed, its currency code.")
    amount = match["amount"]
    currency = match["currency"] or match["code"]
    candidate = item.candidate
    if amount is None and (candidate.amount is None or candidate.currency is not None):
        raise ValueError("Enter the exact amount.")
    if currency is None and candidate.currency is None:
        raise ValueError("Include the currency code, such as EGP.")
    resolved = ExpenseCandidate.model_validate({
        **candidate.model_dump(),
        "amount": amount or candidate.amount,
        "currency": currency or candidate.currency,
        "needs_clarification": False,
        "clarification_question": None,
    })
    return item.confirm(resolved)


def prepare_expenses(candidates: list[ExpenseCandidate], submission_id: str,
                     source: Source) -> tuple[list[ConfirmedExpense], list[PendingExpense]]:
    confirmed, pending = [], []
    for index, candidate in enumerate(candidates):
        item = PendingExpense(submission_id, index, source, candidate)
        if candidate.needs_clarification:
            pending.append(item)
        else:
            confirmed.append(item.confirm(candidate))
    return confirmed, pending
