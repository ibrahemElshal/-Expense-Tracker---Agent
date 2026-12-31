"""Technician expense reporting page."""

import streamlit as st

from src.ai_service import create_client
from src.chat import render_chat


def report_expenses():
    st.title("Tareeq Expense Tracker")
    st.caption("Tareeq Field Services · Expense reporting")

    try:
        if "gemini_client" not in st.session_state:
            client = create_client()
            if client is not None:
                st.session_state.gemini_client = client
    except Exception:
        st.error("Gemini setup failed. Check your configuration and reload Gemini settings.")
    else:
        if "gemini_client" not in st.session_state:
            st.warning(
                "Add GEMINI_API_KEY to the project's .env file, then reload Gemini settings. "
                "If you changed the shell environment, restart Streamlit."
            )

    render_chat(st.session_state.get("gemini_client"))
    if "gemini_client" not in st.session_state:
        st.button("Reload Gemini settings")

if __name__ == "__main__":
    report_expenses()
