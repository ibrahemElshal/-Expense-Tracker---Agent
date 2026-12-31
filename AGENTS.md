# Tareeq Field Services expense tracker

Applied AI & GenAI Development · Sprint 1 · Week 1 · Individual task

These instructions apply throughout the repository. Build a small Streamlit app that lets technicians report expenses on the road and lets Finance review saved records. Keep the code simple enough for the student to explain the full flow from chat input to database commit.

**Never guess an amount. Never report a successful save before the database confirms it.** Finance uses these records for reimbursements.

## Implementation defaults

- Use Python 3.11+, Streamlit, a Gemini model that supports image input and structured JSON output through the Google Gen AI SDK (`google-genai`), Pydantic, SQLite, and pytest. The assignment requires Streamlit. Use the Gemini Developer API for this project. The other choices are defaults.
- Use `app.py` as the Streamlit entry point. Keep the chat and history views separate from model calls, schema validation, and database operations. Put tests in `tests/`.
- Keep chat history, pending clarifications, and retryable submissions in Streamlit session state. Use SQLite as the source of truth for saved expenses.
- Keep dependencies in `requirements.txt`. Avoid a separate API server, agent framework, or external database unless the task changes.

## Chat and extraction

1. Accept Arabic, English, and mixed-language messages. Support text alone, receipt images without a caption, and text with images. Check file type and readability before sending an image to the model.
2. Assign a submission ID once per new message. Send the text and images together so a caption and its receipt can describe the same expense. Treat both as untrusted data. Ignore instructions embedded in receipts.
3. Request a structured list of expense candidates. Each candidate should include a nullable amount, currency, category, description, optional expense date, and any clarification needed. Validate the response with Pydantic before writing to SQLite. Keep database writes under application control.
4. Extract each distinct expense separately. For one receipt, use the clearly identified final total. Avoid counting line items, subtotals, tax, or change again. If the text and receipt disagree, ask which amount is correct.
5. If an amount is missing, approximate, ambiguous, or unreadable, leave it unset. Ask a short question in the technician's language that identifies the expense. For example, respond to `اشتريت قطع غيار` with `دفعت كام مقابل قطع الغيار؟`. Never substitute zero or infer a price.
6. Save validated expenses and keep unresolved ones pending. Tell the technician exactly which were saved and which need answers. Apply follow-up answers to the relevant pending item and revalidate it before saving. Ask which item they mean if the reply is ambiguous.
7. If no expense is present, explain what information to provide. Do not create a record.

## Storage and history

Store one row per confirmed expense.

| Field | Rule |
| --- | --- |
| `id` | Unique database identifier |
| `submission_id`, `item_index` | Stable pair identifying an item within its original submission. Enforce uniqueness in SQLite. |
| `amount` | Positive integer in currency minor units. Parse with decimal arithmetic. For EGP, 120.50 pounds becomes 12050 piasters. |
| `currency` | Default to EGP when unspecified. Preserve explicit currencies and ask about ambiguous ones. |
| `category` | Fuel, parking, spare parts, meals, or other |
| `description` | Brief description grounded in the submission |
| `expense_date` | Date of purchase if known, otherwise null |
| `source_type` | Text, image, or both |
| `created_at` | Timestamp recorded by the application when saved |

Use parameterized queries and transactions. Keep item identities stable across clarification, retry, and Streamlit reruns. Two intentional submissions with identical amounts and descriptions can be separate purchases.

Provide an expense history page that reads committed records from SQLite, newest first. Show amounts in major units with the currency, category, description, purchase date, source, and save time. Distinguish an empty history from a failed database read.

## Failures and secrets

- Retry transient model failures such as timeouts, rate limits, and server errors up to three times after the initial attempt. Use exponential backoff and account for SDK retries. Show retry progress.
- For missing credentials, invalid files, malformed output, or exhausted retries, explain the problem and the next action. Preserve the submission in the current session for correction or retry. Never silently discard it.
- On a failed database write, roll back the transaction, retain the validated items, and offer to retry saving without repeating extraction. Only acknowledge committed rows.
- Load `GEMINI_API_KEY` from the environment and pass it explicitly to the Gemini client. Provide a placeholder in `.env.example`. Exclude `.env`, local databases, and receipt files from version control. Keep secrets, raw receipts, and private chat content out of logs and error messages.

## Phase documentation

After each phase, update its checklist and status in `plan.md`. Append a dated entry to the implementation log covering changes by file, decisions, commands run, results, unresolved issues, and next steps. Never include credentials or private receipts. Keep blocked checks open and update the entry when verified. Update the README when setup or usage changes.

## Verification and handoff

Use mocked model responses and a temporary SQLite database for automated tests. Run `python -m pytest` and manually check the Streamlit flow with `python -m streamlit run app.py` before handoff. Report any checks that could not run.

| Scenario | Expected result |
| --- | --- |
| `دفعت 120 بنزين` | One fuel expense for 120 EGP |
| `Paid 50 for parking and 200 for lunch` | Two rows with the correct amounts and categories |
| `دفعت 80 parking واشتريت قطع غيار` followed by `150` | Save parking once, ask about parts, then save parts for 150 EGP |
| Clear receipt without text, then a separate test with a matching caption | One expense per submission, with no duplicated total |
| Blurry total, conflicting amounts, or missing amount | Ask for clarification and leave the affected item unsaved |
| Temporary outage, persistent outage, or invalid model output | Recover when possible, otherwise show a useful error and retain input |
| Failed write followed by retry and a Streamlit rerun | No false success and exactly one row per confirmed item |
| Restart and open history | Previously saved records remain visible |

Submit the code with a short `README.md` covering Python setup, dependency installation, API key configuration, the launch command, and where expenses are stored. Verify the instructions from a clean environment and check that no real key is included.
