"""Streamlit entry point for Tareeq Field Services."""

import sqlite3

import streamlit as st

from src.database import initialize_database

st.set_page_config(page_title="Tareeq Expense Tracker")

try:
    initialize_database()
except (OSError, sqlite3.Error):
    st.error("Cannot open expense storage. Check permissions on the data folder and select Retry storage.")
    st.button("Retry storage")
    st.stop()

page = st.navigation([
    st.Page("src/report.py", title="Report expenses", default=True),
    st.Page("src/history.py", title="Expense history", url_path="history"),
])
page.run()
