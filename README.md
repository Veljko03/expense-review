# Expense review

A Python CLI that checks employee claims against itemized PDF receipts. Gemini interprets the purchase and its context. Python reconciles the money and applies the reimbursement policy. The [submitted CSV](results.csv) contains one row per claim.

**40 claims · 38 distinct documents · 22 approved · 6 rejected · 12 for manual review**

## Run

Use Python 3.11+ from the repository root. Place the supplied `claims.csv` and `documents/` folder here. The input files, API key, cache and interactive report stay out of Git.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Set `GEMINI_API_KEY` in `.env` using [Google AI Studio](https://aistudio.google.com/api-keys). Save the file, then run the following commands. On macOS or Linux use `python3`, `cp` and `.venv/bin/python` instead.

```powershell
.\.venv\Scripts\python.exe -m expenses --report
Start-Process .\report.html
```

The required output is `results.csv`. The optional report lets a reviewer search, filter by decision or category, inspect individual item labels and open the original PDF. No web server is needed.

Try searching for `#13` to see a fare mismatch, `#17` to separate lodging from dinner and parking, or `#30` to see how three categories on one invoice lead to a single decision.

## How a decision is made

1. **Read the evidence.** [documents.py](expenses/documents.py) parses the supplied text-based PDF layout with pypdf. It joins wrapped labels, sums line amounts with `Decimal` and verifies the printed EUR total. The reported amount always comes from the PDF. Merchant and document reference identify repeats across file names and submission dates.
2. **Interpret each item.** [ai.py](expenses/ai.py) calls Gemini Flash-Lite (`gemini-flash-lite-latest`). It handles abbreviated descriptions, typos and merchant names that can be misleading. It supports structured responses and fits a small request budget. Only the description, merchant, document type, date/time and item labels go into the prompt. The employee field, amounts and PDF files stay local. Pydantic checks allowed values, one label per item and whether a reported client name appears in the description.
3. **Apply the rules.** [policy.py](expenses/policy.py) groups line amounts by category, then applies the limits in [policy.toml](policy.toml). A high-value laptop can determine the category of a mixed purchase while the CSV still shows the entire invoice. Each decision includes its reason. Manual review includes an action for the reviewer.

### Interpretations

- Hold every copy of a duplicate and every credit note for reconciliation. A mismatched amount overrides automatic public transport approval. Alcohol, personal purchases and clear contradictions are rejected. The output has no partial-reimbursement field.
- A vague purpose or an unsupported category goes to review. A workday meal or identifiable office purchase counts as business context. For a client meal the client must be named. A suspiciously timed taxi ride can warrant verification, without making the hour itself a rejection rule.
- Apply meal and nightly limits to the relevant lines. Check separately priced nights individually. For one multi-night line, divide its room charge over the stated nights. The EUR 200 purchase threshold applies to the full document when equipment, software or services dominate. Equal leading totals trigger review with the first category shown.

## Reliability and regression checks

The default is 12 requests/minute, configurable via `REQUESTS_PER_MINUTE`. All attempts are spaced, including retries. Timeouts, HTTP 429, transient server errors and invalid output get up to three retries with backoff. A failed run exits with an error and keeps the prior complete CSV. Run again to resume. The local cache key covers the model, prompt, schema and input. Policy changes reuse existing classifications.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe -m expenses --offline --output replay.csv
.\.venv\Scripts\python.exe tests/test_results.py results.csv replay.csv
```

The tests run without a key or input PDFs. Replay needs the original files and a populated cache. For a prompt or model change, run with `--refresh --output candidate.csv` and compare it against the reviewed baseline using the same comparison command. Inspect every changed decision against its PDF, especially newly approved claims. The comparison ignores wording, so also sample explanations and check that manual actions remain specific. Update the baseline only after review.

**Observed during development.** Adding examples corrected a training course classified as software, but printing moved from services to other. The comparison flagged both copies of that receipt. Clarifying that commissioned work can deliver a physical product restored the category. The final live run completed with 38 successful calls, five recovered HTTP 503 responses and two cache hits.

## With more time

Add OCR and layout detection for scanned or unfamiliar documents. The current parser stops on unsupported input to avoid inventing a total. Pin a specific model revision for repeatable evaluation, collect independent reviewer labels for ambiguous claims and track false approvals across repeated runs.
