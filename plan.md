# Tareeq Expense Tracker — Implementation Plan

Applied AI & GenAI Development · Sprint 1 · Week 1 · Individual task

**Status** — Handoff code and automated verification complete. Manual browser checks and live Gemini verification remain open. Check off tasks as they are implemented and verified. Follow [AGENTS.md](AGENTS.md) throughout development.

## 1. Project overview

Build a local Streamlit app that lets Tareeq Field Services technicians report expenses in Arabic, English, or a mix of both. Accept messages, receipt photos, or both together. Give Finance a page to review saved expenses.

**Never guess an amount. Confirm a save only after the database commits it.** When a message contains several expenses, save the clear ones and ask about the others.

| Technology | Purpose |
|---|---|
| Python 3.11+ | Application logic |
| Streamlit | Chat, image uploads, session state, and history |
| Gemini Developer API (`google-genai`) | Structured extraction from text and images |
| Pydantic | Response and expense validation |
| SQLite | Persistent storage |
| python-dotenv | Local environment configuration |
| pytest | Automated tests |

## 2. Planned project structure

```text
.
├── AGENTS.md
├── plan.md
├── README.md
├── app.py
├── requirements.txt
├── .env.example
├── .gitignore
├── src/
│   ├── __init__.py
│   ├── ai_service.py
│   ├── schemas.py
│   ├── database.py
│   ├── expense_service.py
│   └── prompts.py
├── data/
│   └── expenses.db
└── tests/
    ├── test_ai_service.py
    ├── test_schemas.py
    ├── test_database.py
    └── test_expense_service.py
```

Keep the views in `app.py`. Let the expense service coordinate extraction, clarification, and saving. Keep the model client and database operations separate so each can be tested independently. Create the database at runtime and exclude it from version control.

## 3. Application workflow

```mermaid
flowchart TD
    A[Receive text or receipt] --> B{Valid input?}
    B -->|No| C[Explain how to correct it]
    B -->|Yes| D[Extract structured expenses]
    D -->|Transient failure| E[Retry with backoff]
    E -->|Recovered| F[Validate response]
    E -->|Exhausted| G[Show error and retain input]
    D -->|Success| F
    F -->|Malformed| G
    F -->|No expenses| H[Explain what to submit]
    F -->|Each candidate| I{Clear and valid?}
    I -->|No| J[Ask about the pending item]
    J --> K[Apply reply to the matching item]
    K --> I
    I -->|Yes| L[Save validated expenses]
    L -->|Committed| M[Confirm and show in history]
    L -->|Failed| N[Roll back and retain validated items]
    N -->|Retry save| L
```

## 4. Implementation phases

### Phase 1 — Project setup

- [x] Create the project structure and a Python virtual environment.
- [x] List dependencies in `requirements.txt` and install them.
- [x] Load `GEMINI_API_KEY` from the environment or local `.env` and pass it explicitly to the Gemini client. Keep only a placeholder in `.env.example`.
- [x] Ignore local secrets, virtual environments, databases, and receipt files.
- [x] Verify that Streamlit launches and gives clear guidance when the key is missing.

### Phase 2 — Data models and database

- [x] Define separate Pydantic models for extracted candidates and expenses ready to save.
- [x] Create the SQLite table on first launch. Enforce uniqueness on `(submission_id, item_index)`.
- [x] Implement parameterized inserts and history queries with transaction handling.
- [x] Test exact monetary conversion, persistence, and duplicate prevention.

| Field | SQLite type | Rule |
|---|---|---|
| `id` | INTEGER | Primary key |
| `submission_id` | TEXT | Stable identifier for the original submission |
| `item_index` | INTEGER | Stable position within the submission |
| `amount` | INTEGER | Positive amount in currency minor units |
| `currency` | TEXT | Default to EGP when omitted. Clarify ambiguous currencies. |
| `category` | TEXT | Fuel, parking, spare parts, meals, or other |
| `description` | TEXT | Short description grounded in the input |
| `expense_date` | TEXT | Purchase date if known, otherwise null |
| `source_type` | TEXT | Text, image, or both |
| `created_at` | TEXT | Timestamp recorded when saved |

Parse amounts with decimal arithmetic. Store 120.50 EGP as 12050 piasters. Preserve explicitly stated currencies.

### Phase 3 — AI integration

- [x] Configure a Gemini model that supports image input and structured JSON output through the Google Gen AI SDK (`google-genai`).
- [x] Write a prompt for Arabic, English, and mixed-language input. Treat user text and receipt content as data.
- [x] Extract each distinct expense and validate the response with Pydantic.
- [x] Leave missing, approximate, conflicting, or unreadable amounts unset and ask a focused question.
- [x] Handle an empty expense list with helpful guidance and no database write.

For `دفعت 120 بنزين و50 ركنة واشتريت قطع غيار`, expect a response like this.

```json
{
  "expenses": [
    {
      "amount": "120.00",
      "currency": "EGP",
      "category": "fuel",
      "description": "بنزين",
      "expense_date": null,
      "needs_clarification": false,
      "clarification_question": null
    },
    {
      "amount": "50.00",
      "currency": "EGP",
      "category": "parking",
      "description": "ركنة",
      "expense_date": null,
      "needs_clarification": false,
      "clarification_question": null
    },
    {
      "amount": null,
      "currency": "EGP",
      "category": "spare_parts",
      "description": "قطع غيار",
      "expense_date": null,
      "needs_clarification": true,
      "clarification_question": "دفعت كام مقابل قطع الغيار؟"
    }
  ]
}
```

- [ ] Verify live Gemini extraction with synthetic examples once a key is configured.

### Phase 4 — Receipt image processing

- [x] Accept JPEG, PNG, and WebP images with or without captions. Validate type and readability before extraction.
- [x] Send the caption and images together. Count a receipt and matching caption once.
- [x] Use the clearly identified final total. Avoid adding line items, taxes, or change again.
- [x] Ask for a clearer photo or the exact amount when the total is unreadable. Ask which amount is correct when the caption conflicts with the receipt.

- [ ] Check real model interpretation of synthetic receipt images when a Gemini key is configured.

### Phase 5 — Chat and clarification

- [x] Display conversation history, image previews, and save confirmations.
- [x] Assign a new submission ID for each intentional submission. Preserve item identities across reruns and retries.
- [x] Keep unresolved items in session state and tell the technician which expenses were saved.
- [x] Match follow-ups to pending items. Ask which item the user means when the reply is ambiguous.
- [x] Revalidate the clarified item and save it once.

**Example conversation**

> **Technician** — دفعت 120 بنزين واشتريت قطع غيار
>
> **Assistant** — تم تسجيل 120 جنيه بنزين. دفعت كام مقابل قطع الغيار؟
>
> **Technician** — 350
>
> **Assistant** — تم تسجيل 350 جنيه قطع غيار بنجاح.

### Phase 6 — Expense history

- [x] Create a separate history page showing committed records, newest first.
- [x] Show the amount in major units, currency, category, description, purchase date, source, and save time.
- [x] Distinguish an empty history from a failed database read.
- [x] Restart the app and confirm previously saved records remain visible.

### Phase 7 — Error handling and retries

- [x] Retry timeouts, rate limits, and server errors up to three times after the first attempt. Account for SDK retries, use exponential backoff, and display progress.
- [x] Explain credential, input, and model response errors clearly. Retain failed submissions in the current session for correction or retry.
- [x] Roll back failed writes and offer to retry saving the validated items without repeating extraction.
- [x] Keep secrets, private messages, and receipt content out of logs and error messages.

### Phase 8 — Testing and documentation

- [x] Use mocked model responses and temporary SQLite databases. Run `python -m pytest`.
- [ ] Launch with `python -m streamlit run app.py` and manually check chat, receipts, clarification, and history.
- [x] Write a short README covering setup, dependencies, API key configuration, launch, and storage location.
- [x] Verify the README from a clean environment and record any checks that could not run.
- [x] Review submission files for credentials and private receipts.
- [ ] Student confirms they can explain the full flow using the README walkthrough.

## 5. Acceptance tests

| ID | Scenario | Expected result |
|---|---|---|
| T01 | `دفعت 120 بنزين` | One fuel expense for 120 EGP |
| T02 | `Paid 50 for parking` | One parking expense for 50 EGP |
| T03 | `دفعت 80 parking` | One parking expense for 80 EGP |
| T04 | `Paid 50 for parking and 200 for lunch` | Two separate records |
| T05 | `اشتريت قطع غيار` | Ask for the amount and save nothing |
| T06 | `About 100 for fuel` | Ask for the exact amount |
| T07 | Clear receipt alone or with matching caption | One final total per submission |
| T08 | Blurry receipt total | Ask for clarification without guessing |
| T09 | Caption and receipt disagree | Ask which amount is correct |
| T10 | Parking for 80 and unpriced parts, followed by `150` | Save parking immediately and parts once after the reply |
| T11 | Temporary model outage | Retry and recover without duplicate saves |
| T12 | Persistent outage or malformed response | Show error and retain input |
| T13 | Failed database write | No false confirmation. Save retry works without a model call. |
| T14 | Streamlit rerun | No duplicate rows. A deliberate repeat purchase remains valid. |
| T15 | Application restart | History still contains saved expenses |
| T16 | Non-expense message | No database insertion |
| T17 | 120.50 EGP | Store 12050 piasters and display 120.50 EGP |

## 6. Suggested schedule

| Day | Focus |
|---|---|
| 1 | Setup, schemas, and database |
| 2 | AI integration and structured extraction |
| 3 | Receipt image processing |
| 4 | Chat and clarification flow |
| 5 | History, retries, and failure handling |
| 6 | Automated and manual testing |
| 7 | Documentation, final review, and submission |

Use the deadline shown on the course platform to adjust this schedule.

## 7. Definition of done

- [x] Technicians can submit text, receipt images, or both and report several expenses at once.
- [x] The app validates structured output, asks about uncertain amounts, and saves each resolved expense exactly once.
- [x] Finance can review committed expenses after restarting the app.
- [x] Failures are visible and recoverable, with no false save confirmations.
- [ ] Automated tests pass and manual acceptance scenarios have been verified.
- [x] The submission includes runnable code and a tested README, with no API keys or private receipts.
- [ ] The student can explain extraction, validation, clarification, persistence, and retries.

## 8. Scope and assumptions

Use EGP by default and run locally for the individual assignment. Only committed expenses persist across restarts. Pending clarifications and retry data live in the active Streamlit session. Authentication, cloud deployment, analytics, and reimbursement approvals are outside this first version.

## 9. Implementation log

### 2026-12-31 — Phase 1, project setup (initial checks)

**Changes**

- Created the Python 3.12.4 virtual environment with `python3 -m venv .venv`. Created the `src` package, `tests/`, and `data/.gitkeep`. Later phases will add the database and extraction modules.
- Listed six direct dependencies in `requirements.txt`. Installed five from the local package cache using pip offline after PyPI access failed. Installed versions were google-genai 1.49.0, Pydantic 2.14.4, python-dotenv 1.2.4, Pillow 11.3.0, and pytest 9.2.0.
- Added `.env.example` with a placeholder and `.gitignore` rules for secrets, local data, receipts, virtual environments, and caches. Preserved the existing `.env`.
- Added `src/ai_service.py` to read the environment first, fall back to the project’s `.env`, reject empty or placeholder keys, and pass the key explicitly to the Gemini client.
- Added the Streamlit setup screen in `app.py`. It keeps the client in session state and handles missing credentials and initialization failures without displaying secrets.
- Added configuration tests in `tests/test_ai_service.py` and a Streamlit missing-key test in `tests/test_app.py`. Added local setup instructions in `README.md` and a phase documentation rule in `AGENTS.md`.

**Checks** (using the virtual environment)

| Check | Result |
|---|---|
| `python -m compileall -q app.py src tests` | Passed |
| `python -m pip check` | Installed packages have compatible dependencies. Streamlit is still missing. |
| `python -m pytest -q -rs` | Four passed. The Streamlit UI test skipped because the package was unavailable. |
| Initialize a real SDK client with a dummy key | Passed offline. No request sent or live credential verified. |
| `python -m streamlit run app.py --server.headless true` | Blocked by missing Streamlit |

The installation and launch blockers were resolved in the follow-up below.

### 2026-12-31 — Phase 1 installation and verification (complete)

- Installed Streamlit 1.69.0 and its dependencies in the existing Python 3.12.4 `.venv` using `python -m pip install -r requirements.txt`. Updated the checklist and status in `plan.md`. The existing requirements and README worked unchanged.
- Ran `python -m pip check` and `python -m pytest -q -rs`. No conflicts and all five tests passed. Repeated installation, dependency checks and tests in a fresh temporary virtual environment with the same results.
- Launched `python -m streamlit run app.py --server.headless true --server.address 127.0.0.1 --browser.gatherUsageStats false`. The health endpoint returned `ok`. Stopped the server after verification.
- Browser access was unavailable. Streamlit AppTest with an empty key displayed the expected instructions to set GEMINI_API_KEY and restart. No live Gemini request was made.
- Next, implement the Phase 2 expense schemas and SQLite storage.

### 2026-12-31 — Phase 2, data models and database (complete)

- Added candidate, extraction and confirmed expense models in `src/schemas.py`. Decimal conversion rejects fractional minor units and overflow. Added `iso4217` in `requirements.txt` for currency precision. Omitted currency defaults to EGP and explicit null requires clarification.
- Added SQLite initialization, transactional batch inserts and newest-first reads in `src/database.py`. Identical retries return existing IDs after commit. Conflicting retries roll back the entire batch. Read failures propagate to the caller.
- Updated `app.py` to initialize storage before Gemini setup and show a safe storage error. Documented the storage path and launch fallback in `README.md`.
- Added `tests/test_schemas.py` and `tests/test_database.py` and isolated `tests/test_app.py` using temporary storage. Covered precision, pending items, retries, rollback, constraints, history and reopening the database.
- Installed the new dependency in the project and ran `python -m pip install -r requirements.txt` in the separate Phase 1 verification environment. `python -m pip check` found no conflicts in the project. `python -m pytest` passed all 47 tests in both environments.
- Launched `python -m streamlit run app.py` headlessly on localhost. Verified health, setup guidance over the live Streamlit WebSocket and a readable local database. The macOS file watcher failed in the sandbox. Relaunching with `--server.fileWatcherType poll` resolved the warnings. No visual browser check or live Gemini request.
- Phase 3 will connect Gemini structured extraction to the candidate models. Chat and the history page remain scheduled for Phases 5 and 6.

### 2026-12-31 — Phase 3, text extraction (offline checks passed)

- Added multilingual extraction instructions in `src/prompts.py`. Updated `src/ai_service.py` to use Gemini 3.6 Flash through the Developer API, request structured JSON and validate with Pydantic. Text evidence checks flag unsupported amounts and some ambiguous numeric patterns. They cannot verify every semantic interpretation.
- Added bounded retries with 1, 2 and 4 second delays, visible progress and one SDK attempt per call. Pinned the tested Google SDK and added HTTPX explicitly in `requirements.txt` after the separate environment lacked HTTPX.
- Added a session-based preview and no-expense guidance in `app.py`. No database inserts or save claims. Updated `README.md` with preview instructions and limitations.
- Updated `tests/test_ai_service.py` and `tests/test_app.py`. Added `tests/test_extraction.py` for mocked SDK transport, multilingual responses, uncertain amounts, invalid output and retry handling.
- Ran `python -m pip install -r requirements.txt` in the verification environment and `python -m pip check` in the project. No dependency conflicts. `python -m pytest` passed all 67 tests in both environments.
- Ran `python -m streamlit run app.py --server.headless true --server.address 127.0.0.1 --server.fileWatcherType poll --browser.gatherUsageStats false`. Verified setup guidance and disabled extraction over the live Streamlit WebSocket, then stopped the server. AppTest verified draft retention, preview results, reruns and empty history.
- Live model behavior remains unverified because no API key is configured. Browser rendering was not checked. Next, add validated receipt uploads in Phase 4.

### 2026-12-31 — Phase 4, receipt processing (offline checks passed)

- Added JPEG, PNG and WebP verification and decoding in `src/receipts.py`. Chose one receipt per still image, 24 megapixels per photo and 12 MiB per batch to bound local decoding and inline request size.
- Updated `app.py` to retain uploads for correction and invalidate the displayed preview when files change. Documented usage and privacy in `README.md`.
- Updated `src/prompts.py`, `src/schemas.py` and `src/ai_service.py` for one multipart Gemini request with optional caption. Validate image references and compare reported receipt totals with caption amounts. Ask for clarification on conflicts or unreadable totals. Ambiguous duplicates fail safely. The model still determines what is printed on a receipt.
- Added `tests/test_receipts.py` with in-memory image fixtures, mocked responses, SDK request inspection and Streamlit upload checks. Ran `python -m pytest` in both local environments. All 91 tests passed.
- Ran `python -m streamlit run app.py --server.headless true --server.address 127.0.0.1 --server.fileWatcherType poll --browser.gatherUsageStats false`. Confirmed the uploader formats and missing-key guidance over the live WebSocket, then stopped the server. No visual browser inspection. Live extraction remains blocked by missing credentials.
- Next, Phase 5 will connect chat, pending clarification and committed saves.

### 2026-12-31 — Phase 5, chat and clarification (offline checks passed)

- Added `src/chat.py` for session chat history, receipt previews, pending answers and write retries. Updated `app.py` to launch the chat. A failed extraction retains the draft and submission ID. Each accepted submission starts a fresh draft.
- Added `src/expense_service.py` for stable item positions, exact follow-up validation and amount display. A bare amount can answer a single pending item. If multiple items are pending, the technician selects one. A failed write retains the same validated batch for retry.
- Updated `README.md` for reporting, answering and retrying. Replaced preview tests with chat tests and added service validation coverage. `python -m pytest` passed all 101 tests in the project and the separate verification environment using mocked Gemini responses and temporary databases.
- Launched `python -m streamlit run app.py` headlessly with polling. Verified chat controls and missing-key guidance over the Streamlit WebSocket. AppTest exercised partial saves, clarification, photo replacement, failed writes, reruns and deliberate repeat purchases. Visual browser and live Gemini checks remain open.
- Phase 6 will add the Finance history view.

### 2026-12-31 — Phase 6, expense history (complete)

- Added separate Streamlit pages in `src/report.py` and `src/history.py` and registered them in `app.py`. History reads committed SQLite rows on each visit without initializing Gemini. Unknown purchase dates display as a dash and save times use UTC.
- Moved exact major-unit formatting into `src/schemas.py` and shared it between history and chat. Updated `src/chat.py` to keep draft captions and receipt bytes when navigating away. Updated `README.md` with the Finance workflow.
- Added `tests/test_history.py` for empty and failed reads, date and currency display, newest-first ordering, a fresh session and draft retention. Ran `python -m pytest -q` in both virtual environments.
- Ran `python -m streamlit run app.py` headlessly with polling against a temporary project copy. Verified the empty history over the live WebSocket, committed a synthetic expense and confirmed it appeared after restarting the server. Visual browser inspection remains open.
- Phase 7 will review failure handling and retry behavior.

### 2026-12-31 — Phase 7, error handling and retries (complete)

- Updated `src/ai_service.py` to distinguish rejected credentials, oversized requests, invalid responses and exhausted retries. Confirmed one SDK attempt per call and a four-attempt application limit with 1, 2 and 4 second delays. Error messages use fixed text and omit server-provided details.
- Updated `src/report.py` and `src/chat.py` to reload local credentials while retaining the draft. Invalid credentials clear the cached Gemini client. A database write failure keeps a single visible error and the validated batch. Added a storage initialization retry in `app.py`. Updated `README.md` with recovery steps.
- Added SDK transport tests in `tests/test_extraction.py` for credential and input failures, bounded retries and private data omission. Added AppTest coverage in `tests/test_app.py` for credential reload and a real SQLite failure on the second insert. The transaction rolled back and retry saved both rows without a second extraction or duplicate.
- Ran `python -m pytest -q` in both virtual environments. All 110 tests passed. Launched Streamlit headlessly with polling and verified the live missing-key controls over its WebSocket. Visual browser inspection and live Gemini checks remain open.
- Phase 8 will complete the handoff checks.

### 2026-12-31 — Phase 8, handoff verification

- Added a walkthrough in `README.md` covering the submission ID, Gemini request, validation, clarification and SQLite commit. Added `tests/test_acceptance.py` using the real SDK with mocked HTTP responses, Streamlit AppTest and temporary SQLite databases.
- Verified Arabic text, two English expenses, a receipt without a caption, a matching caption and an unrelated message through the report and history pages. Existing tests cover mixed-language clarification, unreadable and conflicting totals, outages, invalid responses, rollback, retry and reruns.
- Copied the submission files into a clean temporary directory. Ran `python3 -m venv .venv`, `python -m pip install -r requirements.txt`, `python -m pip check` and `python -m pytest`. All 115 tests passed in the project and the fresh environment. Launched `python -m streamlit run app.py` in the clean copy with headless and polling settings. Verified missing-key guidance, automatic SQLite creation and empty history over the live Streamlit WebSocket. Phase 6 separately verified saved history across a server restart.
- Scanned the submission file list for credential patterns. The example contains only the placeholder. Excluded the local environment, SQLite data, receipts and caches from the verification copy. This workspace has no Git metadata, so tracked-file status could not be checked.
- Live Gemini checks remain open because there is no configured key. The browser access host was unavailable and native Safari inspection timed out. AppTest covers the affected workflows with mocked responses. The student walkthrough is documented and student confirmation remains open.
