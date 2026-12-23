# Expense review

A Python CLI that checks employee expense claims against PDF receipts. Gemini classifies each item and assesses the business purpose. Python verifies amounts and applies the policy.

[View all 40 decisions](results.csv) · 22 approved · 6 rejected · 12 for manual review

![Reviewing a EUR 30 claim with a EUR 10 bus ticket](docs/review.png)

*Local report with sample merchant names and receipt details. The fare mismatch is from claim #13.*

## Run

Use Python 3.11+ and put the supplied `claims.csv` and `documents/` folder in the repository root. From there, run these commands in PowerShell.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Set `GEMINI_API_KEY` in `.env` using [Google AI Studio](https://aistudio.google.com/api-keys). Save the file and run the pipeline.

```powershell
.\.venv\Scripts\python.exe -m expenses --report --output candidate.csv
.\.venv\Scripts\python.exe tests/test_results.py results.csv candidate.csv
Start-Process .\report.html
```

Allow about 3–4 minutes at 12 requests per minute, longer if the API retries. This example keeps the submitted `results.csv` intact and compares the new run against it. Without `--output`, the CLI writes `results.csv`.

The optional `--report` flag creates a local HTML report. Select **Manual review** and use **Next** to step through flagged claims. No web server is needed.

## Decision logic

1. [Read the PDF](expenses/documents.py). Parse the supplied layout with pypdf, sum line amounts with `Decimal` and check the printed EUR total. Use that total in the CSV. Group repeats by merchant and document reference.
2. [Classify the items](expenses/ai.py). Gemini Flash-Lite (`gemini-flash-lite-latest`) supports structured output and fits the request budget. The prompt includes the claim description, merchant, document type, date, time and item labels. The employee field, amounts and PDFs stay local. Pydantic validates the response structure. Python checks the item count and whether a reported client name appears in the description. Generic labels such as “client” do not qualify for the higher meal limit.
3. [Apply the rules](expenses/policy.py). Sum by category and choose the largest. Check duplicates, credits, amount mismatches and exclusions before granting approval. Apply [limits](policy.toml) to meal and room charges separately. The EUR 200 purchase limit uses the full invoice when equipment, software or services dominate.

### Judgment calls

- **#11 and #29** lack a clear business purpose. Request an itemized explanation before reimbursement.
- **#17** includes a EUR 110 room, EUR 20 dinner and EUR 10 parking. The room and meal meet their limits. Parking is treated as incidental business travel because the policy gives no separate parking rule.
- **#33** lists a business meeting as the reason for a taxi ride at 03:10 on Saturday. Verify the meeting time and route before approving the fare.
- **#8/#23 and #21/#25** are duplicate pairs. Hold both copies until a reviewer confirms which claim to pay.

## Tests and regressions

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe -m expenses --offline --output replay.csv
.\.venv\Scripts\python.exe tests/test_results.py results.csv replay.csv
```

Tests need no API key or PDFs. Offline replay requires the inputs and cached responses from a completed run. The default rate is 12 requests per minute (`REQUESTS_PER_MINUTE`), including retries. Temporary failures get up to three retries with backoff. Rerun to resume from validated responses.

After changing the prompt or model, run with `--refresh --output candidate.csv` and compare that file with `results.csv` using the last command. Review every changed category, amount and decision against the PDF, especially new approvals. This caught a printing receipt that changed from services to other while improving course classification.

## With more time

Add OCR for scans and support more layouts. The parser currently stops if it cannot verify a total. Pin the model version and measure false approvals against independently reviewed examples.
