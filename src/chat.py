"""Streamlit chat. Keep drafts, pending items and save retries in the session."""

import sqlite3
from uuid import uuid4

import streamlit as st

from src.ai_service import CredentialError, ExtractionError, extract_expenses
from src.database import save_expenses
from src.expense_service import apply_answer, is_short_answer, prepare_expenses
from src.schemas import format_major_units
from src.receipts import ReceiptError


def _reply(text):
    st.session_state.conversation.append(("assistant", text, []))


def _accept_message(text, images):
    state = st.session_state
    state.conversation.append(("user", text, images))
    state.submission_id = None
    state.draft_version += 1
    state.pop("draft_text", None)
    state.pop("draft_images", None)


def _save_batch():
    state = st.session_state
    items = state.save_queue
    if not items:
        return
    try:
        save_expenses(items)
    except sqlite3.Error:
        return
    state.save_queue = []
    for item in items:
        arabic = state.reply_in_arabic or any("ء" <= char <= "ي" for char in item.description)
        label = "تم تسجيل" if arabic else "Saved"
        amount = format_major_units(item.amount, item.currency)
        _reply(f"{label} {amount} {item.currency} · {item.description}")


def _process(text, images, selection, client):
    state = st.session_state
    pending = state.pending
    short_answer = not images and bool(pending) and is_short_answer(text)
    if selection is not None and images:
        raise ValueError("Select a new expense when submitting a receipt.")
    if selection is None and short_answer:
        if len(pending) > 1:
            raise ValueError("Which expense does this answer refer to? Select it below and send again.")
        selection = 0
    if selection is not None:
        item = apply_answer(pending[selection], text)
        state.save_queue = [item]
        pending.pop(selection)
        _accept_message(text, [])
        return

    if client is None:
        raise ValueError("Configure GEMINI_API_KEY and retry this draft.")
    progress = st.empty()
    try:
        with st.spinner("Checking expenses…"):
            result = extract_expenses(client, text, progress.info, images=images)
    finally:
        progress.empty()
    source = "both" if images and text.strip() else "image" if images else "text"
    confirmed, unresolved = prepare_expenses(result.expenses, state.submission_id, source)
    _accept_message(text, images)
    state.save_queue = confirmed
    pending.extend(unresolved)
    if not result.expenses:
        _reply("Describe what you paid for and the exact amount. You can also attach a clear receipt.")
    for item in unresolved:
        _reply(f"{item.candidate.description} · {item.candidate.clarification_question}")


def _remember_text(key):
    st.session_state.draft_text = st.session_state[key]


def _remember_images(key):
    st.session_state.draft_images = [upload.getvalue() for upload in st.session_state[key]]


def _clear_restored_images():
    st.session_state.pop("draft_images", None)


def render_chat(client):
    state = st.session_state
    for key, initial in (
        ("conversation", []), ("pending", []), ("save_queue", []),
        ("draft_version", 0), ("submission_id", None), ("reply_in_arabic", False),
    ):
        state.setdefault(key, initial)

    for role, text, images in state.conversation:
        with st.chat_message(role):
            if text:
                st.text(text)
            for image in images:
                st.image(image, width=240)

    if state.save_queue:
        st.error("The database could not save this batch. Use Retry save to try again.")
        if st.button("Retry save"):
            _save_batch()
            st.rerun()
        return

    if state.pending:
        st.caption("Pending expenses")
        for item in state.pending:
            st.text(f"{item.candidate.description} · {item.candidate.clarification_question}")
    version = state.draft_version
    selection = None
    if state.pending:
        labels = [f"{index + 1}. {item.candidate.description}"
                  for index, item in enumerate(state.pending)]
        selection = st.selectbox(
            "Reply to a pending expense (optional)",
            [None, *range(len(state.pending))],
            format_func=lambda index: "Auto / new expense" if index is None else
            labels[index],
            key=f"target-{version}",
        )
    text_key = f"draft-{version}"
    upload_key = f"receipts-{version}"
    text = st.text_area(
        "Expense or reply · تفاصيل المصروف",
        value=state.get("draft_text", "") if text_key not in state else "",
        key=text_key, on_change=_remember_text, args=(text_key,),
    )
    uploads = st.file_uploader(
        "Receipt photos · صور الإيصالات", type=["jpg", "jpeg", "png", "webp"],
        accept_multiple_files=True, key=upload_key,
        on_change=_remember_images, args=(upload_key,),
        help="One receipt per photo. 12 MiB total.",
    )
    images = [upload.getvalue() for upload in uploads] if uploads else state.get("draft_images", [])
    if images and not uploads:
        st.caption(f"{len(images)} receipt photo(s) kept with this draft.")
        st.button("Remove draft photos", on_click=_clear_restored_images)

    if st.button("Send · إرسال", disabled=client is None and not state.pending):
        if not text.strip() and not images:
            st.info("Enter an expense or attach a receipt.")
            return
        if state.submission_id is None:
            state.submission_id = uuid4().hex
        state.reply_in_arabic = any("\u0621" <= char <= "\u064a" for char in text)
        try:
            _process(text, images, selection, client)
        except CredentialError as exc:
            state.pop("gemini_client", None)
            st.error(str(exc))
            return
        except (ExtractionError, ReceiptError, ValueError) as exc:
            st.error(str(exc))
            return
        _save_batch()
        st.rerun()
