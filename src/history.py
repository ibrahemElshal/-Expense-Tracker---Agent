"""Finance view of committed expense records."""

import sqlite3

import streamlit as st

from src.database import get_history
from src.schemas import format_major_units

CATEGORIES = {
    "fuel": "Fuel", "parking": "Parking", "spare_parts": "Spare parts",
    "meals": "Meals", "other": "Other",
}
SOURCES = {"text": "Text", "image": "Receipt", "both": "Text and receipt"}


def render_history():
    st.title("Expense history")
    try:
        records = get_history()
    except sqlite3.Error:
        st.error("Could not read expense history. Check the database and reload this page.")
        return
    if not records:
        st.info("No expenses have been saved yet.")
        return

    rows = [
        {
            "Amount": format_major_units(record["amount"], record["currency"]),
            "Currency": record["currency"],
            "Category": CATEGORIES[record["category"]],
            "Description": record["description"],
            "Purchase date": record["expense_date"] or "—",
            "Source": SOURCES[record["source_type"]],
            "Saved (UTC)": record["created_at"],
        }
        for record in records
    ]
    st.dataframe(rows, hide_index=True, width="stretch")


if __name__ == "__main__":
    render_history()
