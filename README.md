# Tareeq Expense Tracker

Tareeq Expense Tracker is a Streamlit web app for field technicians and Finance. Use the sidebar to switch between its two pages.

- **Report expenses** accepts Arabic, English or mixed-language messages and receipt photos. Use the same page to answer clarification questions and retry failed saves.
- **Expense history** shows committed expenses in SQLite, newest first. It works without a Gemini API key.

## Launch the interface

If the project's virtual environment is already set up, run this from the project folder:

```sh
.venv/bin/python -m streamlit run app.py
```

Open [http://localhost:8501](http://localhost:8501) if your browser does not open automatically.

## First-time setup

Use Python 3.11 or newer. Run these commands from the project directory on macOS or Linux.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
python -m streamlit run app.py
```

The app should show setup guidance without a key. To configure Gemini, add the following line to the local `.env` file, replacing the placeholder with your own key.

```dotenv
GEMINI_API_KEY=your_gemini_api_key_here
```

An environment variable with the same name takes precedence. After adding a key to `.env`, click **Reload Gemini settings**. If Gemini rejects the key, update `.env` and send your draft again. Restart Streamlit if you changed the shell environment.

Keep `.env` private and submit only the placeholder in `.env.example`. Exclude the virtual environment, local data, and receipts from any submission archive.

## Report an expense

Enter a message such as `دفعت 80 parking واشتريت قطع غيار` and click **Send · إرسال**. The app sends the message to Gemini 3.6 Flash through the Gemini Developer API. API usage may incur charges. The app saves the parking expense and asks what you paid for the parts. Reply with `150` to save the parts. If several expenses are pending, select the one you want to answer. Use digits for the exact amount and include a currency code when asked, such as `150 EGP`.

You can attach JPEG, PNG or WebP photos with or without a caption. Use one receipt per still photo, up to 24 megapixels each and 12 MiB combined. **Send** submits the original photos and caption together to Gemini, including embedded metadata. Receipt images and pending answers stay in the current chat session.

During a temporary Gemini outage, the app shows up to three automatic retries. If those run out, send the retained draft again later. For input errors, edit the text or replace the file and send again. If a database write fails, **Retry save** resubmits the validated batch to SQLite. The app confirms successful saves after SQLite commits them.

## Review saved expenses

Open **Expense history** from the sidebar. The table shows committed records newest first, with amounts in major units, currencies, purchase dates and UTC save times. A dash indicates an unknown purchase date. The history page works without a Gemini API key.

## Local storage

Streamlit creates `data/expenses.db` on first launch. SQLite stores confirmed amounts as integer minor units (120.50 EGP becomes 12050 piasters) and save times in UTC. The database persists across restarts. Keep it private and out of version control.

If macOS reports that it cannot start the fsevents stream, use `python -m streamlit run app.py --server.fileWatcherType poll`.

## How a report becomes a saved expense

1. Streamlit keeps the message and any photos in the current session. A new submission gets an ID that stays with it through retries.
2. The extraction service checks uploaded images, then sends valid inputs to Gemini in one request. Pydantic validates the structured response.
3. The app converts confirmed prices to integer minor units and keeps unclear items in the chat. A clarification goes through validation again and keeps its original submission ID and item index.
4. SQLite commits the batch in a transaction. The unique submission ID and item index prevent duplicate rows on retry. The chat confirms the save after commit, and Finance reads the committed rows from SQLite.

## Verification

Run `python -m pytest -q` from the activated virtual environment. The 115 tests cover the chat, receipt uploads, clarification, save retries and history with mocked Gemini responses and temporary SQLite databases. Streamlit startup was also verified in a fresh environment. Live Gemini extraction and manual browser checks remain open.
