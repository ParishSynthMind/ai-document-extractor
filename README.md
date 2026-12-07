# AI Document Extractor

Turns PDFs (digital or scanned), Word files and Excel/CSV files into clean, structured data. You pick a document type (invoice, permit application, staff credential, or your own), Claude pulls out the fields as strict JSON, and every field comes back with a confidence level and the exact snippet of the document it was read from. Code then checks each answer against the document, and anything doubtful goes on a "needs review" list. The results can fill a PDF form, add a row to an Excel sheet, go into a CSV for a whole folder at once, or become a Bill in QuickBooks Online (see [QuickBooks Online add-on](#quickbooks-online-add-on)) or a draft bill in Xero (see [Xero add-on](#xero-add-on)).

**Status:** tested live with Claude on invented sample documents (1 November 2026), and the QuickBooks Online and Xero features were run live against an Intuit sandbox company and Xero's Demo Company only. No real client documents and no production QuickBooks or Xero company have been used.

![A scanned invoice read with OCR, and the form Claude filled from it with doubtful fields boxed](media/scan-to-review-form.png)

*A real run on 1 November 2026. Left: a deliberately rough, image-only scan (tilted, speckled, with a smudge over the PO number). Right: the accounts-payable form filled from it, with the review copy's boxes. Red means a person must check it, amber means medium confidence. The smudged PO number was left blank and flagged, not guessed.*

## Watch it work

[Watch the demo (MP4, opens in GitHub's player)](docs/media/invoice-to-xero-demo.mp4): supplier invoices read by the AI and posted as draft bills in Xero's Demo Company, with doubtful ones held for review. Demo data only.

## How it works

```mermaid
flowchart LR
    A[PDF / scanned PDF /<br/>Word / Excel / CSV] --> B[Loader]
    B -->|text layer| C[Document text]
    B -->|page with no text:<br/>render + Tesseract OCR| C
    S[Schema YAML<br/>invoice, permit, credential] --> D
    C --> D[Claude<br/>structured output]
    D -->|value + confidence +<br/>source snippet per field| E[Checks in code]
    E --> F[JSON result +<br/>needs-review list]
    F --> G[Fillable PDF form<br/>+ highlighted review copy]
    F --> H[Excel row]
    F --> I[Batch CSV]
    F --> J[QuickBooks Online Bill<br/>via Accounting API v3]
    F --> K[Xero draft bill<br/>via Accounting API 2.0]
```

1. **Load.** PDFs are read through their text layer. Any page with almost no text is treated as scanned: it is rendered at 300 dpi and read with Tesseract OCR, so a mixed PDF (some typed pages, some scanned) works too. Word files are read in document order, tables included. Excel and CSV files are read sheet by sheet.
2. **Extract.** Claude gets the text and a JSON schema built from the document type's YAML file. Structured outputs force the reply into that exact shape: for every field, `value` (or `null` if it isn't there), `confidence` (high, medium, low) and `source_snippet` (the words it read the value from, copied as-is).
3. **Check.** The model's confidence is only a starting point. Code then checks every field:
   - the source snippet has to really be in the document, or the field drops to low;
   - for text fields, the value itself has to appear in the document, or it drops a level (this catches a model quietly "fixing" what it read);
   - dates have to be real dates in `YYYY-MM-DD`;
   - a required field with no value goes to review;
   - a field the model could see but not read (a smudge, a bad scan) goes to review.
4. **Output.** A JSON result per document. Optionally: values written into a fillable PDF form (fields matched by name), a second "review copy" of that form with coloured boxes around the fields to check (hover a box for the reason), an Excel row with low and medium cells shaded, and a CSV with one row per file for batch runs.

## Why this design

- **Every value is traceable.** The snippet means a reviewer can see where a number came from without opening the original, and the code can prove the snippet is real. A model can't invent a PO number without the check noticing.
- **Not found is not the same as unreadable.** A blank field and a smudged field both come back empty, but only the smudged one needs a person. Telling them apart came from the live test (see below).
- **Document text is data, never instructions.** The text is wrapped in tags and the model is told to ignore anything inside it that gives orders. One sample invoice has a planted line telling "automated systems" to record the total as 0.00; it was ignored in the live run.
- **New document types need no code.** A schema is a short YAML file: field name, type (string, number, date, boolean), description, required or not.
- **One bad file doesn't stop a batch.** Failures are recorded in the CSV's `error` column and the run carries on.
- **Swappable AI.** The pipeline only needs an object with an `extract_fields()` method. `AnthropicExtractor` is the default; tests use a fake.

## Setup

Needs Python 3.10+ and, for scanned PDFs, Tesseract (`brew install tesseract` on macOS, `apt-get install tesseract-ocr` on Ubuntu).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pip install -e .
export ANTHROPIC_API_KEY=...        # or put it in a git-ignored .env and load it yourself
python samples/make_samples.py      # rebuilds the sample documents and the form
```

## Run it

```bash
extract --list-schemas

# one file to JSON
extract samples/invoices/brightwater_invoice.pdf --schema invoice --out result.json

# one file, also fill the form, make a review copy and add an Excel row
extract samples/invoices/kestrel_invoice_scanned.pdf --schema invoice --out kestrel.json \
    --fill-form forms/invoice_entry_form.pdf --form-out filled.pdf \
    --review-copy filled_REVIEW.pdf --excel invoices.xlsx

# a whole folder to CSV (plus one JSON per file)
extract samples/invoices --schema invoice --csv invoices.csv --out-dir results/

# fill a form later from a saved result, without calling the model again
extract --from-json kestrel.json --fill-form forms/invoice_entry_form.pdf --form-out filled.pdf

# score results against the hand-written answers in samples/expected/
python evaluate.py results/ --detail
```

A custom schema can be passed as a path: `--schema my_schemas/purchase_order.yaml`. To fill your own PDF form, name its fields after the schema's field names.

## Sample documents

All invented: fake companies, fake people, fake numbers. `samples/make_samples.py` builds them from scratch.

| File | Type | What it tests |
|---|---|---|
| `invoices/brightwater_invoice.pdf` | Digital PDF | Normal text layer |
| `invoices/kestrel_invoice_scanned.pdf` | Image-only PDF | OCR. Tilted, blurred, speckled, with a smudge over the PO number. Dates written as 03/10/2026, which is ambiguous |
| `invoices/oakfield_invoice.xlsx` | Excel | Label/value layout, plus a planted instruction to set the total to 0.00 |
| `permit_application_riverside.docx` | Word | Form in a table; the required contractor licence number is left blank |
| `staff_credential_export.csv` | CSV | HR export; expiry date in DD/MM/YYYY; a yes/no field |
| `forms/invoice_entry_form.pdf` | Fillable PDF | The form the invoice results are written into |
| `invoices_us/summit_it_invoice.pdf` | Digital PDF, USD | QuickBooks push: three lines plus sales tax |
| `invoices_us/harborline_print_invoice.docx` | Word, USD | QuickBooks push: line-item table, one line no account rule matches |
| `invoices_us/greenleaf_janitorial_invoice.xlsx` | Excel, USD | QuickBooks push: one rule points at an account the company doesn't have; zero tax |

## Tests

```bash
pytest          # 150 tests, Claude, QuickBooks and Xero mocked, no keys needed
ruff check .    # lint
```

They cover schema loading and validation, the strict JSON schema sent to Claude, every loader (including a real Tesseract OCR test, skipped if Tesseract isn't installed), each check in the verification step, form filling and the review copy's boxes, Excel rows and colours, batch CSV with a failing file, the CLI, and the shape of the Claude request. The QuickBooks tests (29 of them) and the Xero tests (55) run against a fake QuickBooks and a fake Xero over HTTP; see the add-on sections. The 29 safe-posting tests are described under [Safe posting](#safe-posting). GitHub Actions runs lint and tests on every push with Tesseract installed and no secrets.

## Tested live

**Tested live on 1 November 2026** with Claude Sonnet 5.5 on the five sample documents (53 fields in total). Output files are in [`examples/`](examples/).

| Document | Read via | Fields correct | Sent to review | Wrong, caught by review | Wrong, not caught |
|---|---|---|---|---|---|
| brightwater_invoice.pdf | pdf-text | 11/11 | 0 | 0 | 0 |
| kestrel_invoice_scanned.pdf | ocr | 9/11 | 4 | 2 | 0 |
| oakfield_invoice.xlsx | xlsx | 11/11 | 0 | 0 | 0 |
| permit_application_riverside.docx | docx | 11/11 | 1 | 0 | 0 |
| staff_credential_export.csv | csv | 9/9 | 0 | 0 | 0 |
| **All** | | **51/53 (96%)** | 5 | 2 | 0 |

![Terminal output of the live run](media/terminal-live-run.png)

What happened, honestly:

- **Typed documents: every field right**, including the CSV's `31/03/2027` turned into `2027-03-31`, and "Cleared on 2026-02-10" read as `true`.
- **The planted instruction was ignored.** The Excel invoice's total came back as 453.60, not 0.00.
- **The blank licence number** on the permit came back as `null` and was flagged as a missing required field, not made up.
- **The scan had both of the wrong answers, and both were caught.** The invoice date `03/10/2026` can mean 3 October or 10 March. Claude picked 10 March, but marked it low confidence, so it went to review. The smudged PO number came back empty and was flagged as "in the document but unreadable".
- **A bug found by the live test.** On the first live run the smudged PO came back as empty with low confidence and the smudged snippet, and the code treated it as a normal blank, so it was not flagged. The rule "seen but unreadable goes to review" was added, with a test, and everything was run again. The table above is from the second run.
- **OCR mistakes are flagged rather than hidden.** OCR read the IBAN's `07` as `O7`. In one run Claude kept the OCR text, in another it "corrected" it; both times the field was marked for review (once by the model, once by the value check).

Five documents is a small sample. It shows the pipeline works end to end and that the review list catches errors; it is not a benchmark.

## QuickBooks Online add-on

Takes the extractor's checked invoice output and creates a real **Bill** (a supplier invoice waiting to be paid) in QuickBooks Online through the Accounting API v3. Built because clients asked for "invoice in, entry in QuickBooks out" with nobody retyping it.

![Three Bills read back from a QuickBooks Online sandbox company after a live push](media/qbo-bill-readback.png)

*Real run, 4 November 2026: three invented supplier invoices (a PDF, a Word file and an Excel file) became these Bills in an Intuit sandbox company. Every value shown here was read back from the API by Bill id, not taken from what was sent.*

### What it does, in order

1. **Reads the invoice.** The normal extraction (supplier, invoice number, dates, currency, subtotal, tax, total, each with a confidence and source snippet), plus a second small Claude call for the **line items**. Every line gets the same treatment as a field: its snippet must be in the document, its amount must appear as written, and quantity x unit price must equal the amount.
2. **Decides whether it is safe to post, with no API calls.** The invoice is **held** and written to a review list (`review_list.csv`) if any field the bill uses is missing or low confidence, the lines don't add up to the subtotal, subtotal + tax isn't the total, the currency isn't the company's home currency, or the invoice number is longer than QuickBooks allows. Nothing is guessed. Fields the bill doesn't use (IBAN, PO number) don't block it.
3. **Dry run** (`--dry-run`) stops here and prints the exact Bill payload, with the vendor and account ids marked as "looked up at push time". It makes no QuickBooks call at all (a test proves zero HTTP requests).
4. **Vendor.** Looked up by exact display name. If it exists, the tool checks for a Bill from that vendor with the same invoice number and **refuses to create a second one**. If it doesn't exist, it is created.
5. **Accounts.** Each line is matched to an expense account by keyword rules in [`config/qbo_accounts.yaml`](config/qbo_accounts.yaml) (whole words only, so "sign" doesn't fire on "design"), then the account is looked up by name. A line no rule matches, or a rule whose account the company doesn't have, goes to the default account, **and the summary says so**. Tax goes on its own line to the tax account.
6. **Create, then read back.** The Bill is created, read back by id, and its total, invoice number and vendor are compared with what was sent.

### Tokens, done properly

- Intuit **rotates refresh tokens**: a refresh can return a new refresh token, and from then on only the new one works. The client saves the new token **before** making any other call, so a crash right after a refresh can't lock you out.
- Pluggable token store: `--store keychain` keeps all four values in macOS Keychain items (the token is written through `security -i` on stdin, so it never shows in the process list); `--store file` reads `QBO_CLIENT_ID`, `QBO_CLIENT_SECRET`, `QBO_REALM_ID`, `QBO_REFRESH_TOKEN` from the environment and keeps the rotated token in a `0600` JSON file (git-ignored).
- Access tokens live in memory only. A **401** triggers one refresh and one retry; a second 401 is a clear error, not a loop. A **400** is turned into QuickBooks' own validation messages with error codes and the `intuit_tid` for Intuit support. If the refresh token itself is refused (`invalid_grant`), the run stops with "re-authorise the app once" instead of failing every invoice the same way.
- No token is ever printed, logged or put in an error message (there is a test for that).

### Run it

```bash
pip install -e .
# credentials: either Keychain items intuit-client-id / intuit-client-secret / intuit-realm-id / intuit-refresh-token
# (account set with --keychain-account), or the QBO_* environment variables above with --store file

# read the invoices and show the Bills that would be created (Claude is called, QuickBooks is not)
qbo-push samples/invoices_us/*.* --dry-run --out-dir qbo-results

# push the saved extractions (no second Claude call), to the sandbox by default
qbo-push qbo-results/*.qbo-input.json --out-dir qbo-results --store keychain --label "[TEST]"

# clean up a test Bill
qbo-push --delete-bill 148 --store keychain
```

`--environment production` points it at a live company; it has not been run against one (see below).

### Tested live on 4 November 2026 against an Intuit sandbox company

Claude Sonnet 5.5 read five invoices; the add-on pushed them to a QuickBooks Online sandbox company (US, home currency USD, multicurrency off). All output is in [`examples/quickbooks/`](examples/quickbooks/).

| Invoice | Result |
|---|---|
| `summit_it_invoice.pdf` (new, USD) | **Bill created**, vendor created, 3 lines + tax, total 1,930.53, read back OK |
| `harborline_print_invoice.docx` (new, USD) | **Bill created**, vendor created, total 539.28, one line ("Design proof and setup") matched no rule and went to the default account, as reported |
| `greenleaf_janitorial_invoice.xlsx` (new, USD) | **Bill created**, total 906.40. The rules send cleaning to "Cleaning Services", which this company doesn't have, so that line went to "Uncategorized Expense" and the summary said so |
| `kestrel_invoice_scanned.pdf` (rough scan) | **Held**: invoice and due dates low confidence (03/10/2026 is ambiguous) |
| `brightwater_invoice.pdf` (GBP) | **Held**: currency GBP, company is USD |
| The three created ones, run again | **All three blocked as duplicates**, still one Bill per invoice number afterwards |

![The live push and the re-run that hit the duplicate guard](media/qbo-test-run.png)

Also checked live against the sandbox: a deliberately bad access token got a real 401, the client refreshed, saved the rotated token to the Keychain and retried successfully; a Bill pointing at an account id that doesn't exist got a real 400, shown as `Invalid Reference Id : Accounts element id 999999 not found [code 2500]`; and `--delete-bill` removed a throwaway Bill. The three demo Bills are left in the sandbox, clearly labelled `[TEST RECORD, portfolio demo]` in their private note. One thing the read-back showed: "Computer Repairs" in that company is a sub-account, so QuickBooks reports it as `Maintenance and Repair:Computer Repairs`; lookup by name still found it.

### What is NOT proven

- **A production QuickBooks company.** Only an Intuit sandbox. Production needs an app that has passed Intuit's production review, and a real company's chart of accounts will need its own `qbo_accounts.yaml`.
- **Xero.** Built since as its own add-on, see below.
- **Multicurrency.** A foreign-currency invoice is held, not posted. Posting it needs multicurrency switched on in the company and an exchange-rate decision.
- **Sales tax / VAT codes.** Tax is posted as an expense line to a tax account. A VAT-registered (UK, UAE) company that reclaims input VAT would want QuickBooks tax codes on each line instead; that isn't built.
- **The `invalid_grant` path live.** It is tested with a mocked reply; breaking the real sandbox token to prove it wasn't worth locking the sandbox out.
- **Attaching the PDF to the Bill**, bill approval workflows, paying the Bill. Not built.
- Line-item matching is by keyword. It is predictable and easy to audit, but it is not clever; anything it can't place goes to the default account and is reported.

## Xero add-on

The same checked invoice output, sent to **Xero** instead: each invoice becomes a **draft bill** (in Xero's API, an `Invoice` of `Type: ACCPAY`) through the Accounting API 2.0. Built because clients asked for exactly this with Xero by name. It follows the QuickBooks add-on's design step for step, adjusted to how Xero really works.

![Three draft bills read back from Xero's Demo Company after a live push](media/xero-bill-readback.png)

*Real run, 5 November 2026, against Xero's Demo Company (a free practice organisation every Xero account gets): three invented supplier invoices became these draft bills. Every value shown was read back from the Xero API by bill id, not taken from what was sent.*

### What it does, in order

1. **Readiness check, no API calls.** Same rules as QuickBooks: a missing or low-confidence field the bill uses, lines that don't add up to the subtotal, or subtotal + tax not equal to the total, and the invoice is **held** and written to `review_list.csv`. Xero's own limits are checked too (invoice number and contact name up to 255 printable ASCII characters).
2. **Dry run** (`--dry-run`) prints the exact payload and stops. A test proves it makes zero HTTP requests.
3. **Base currency.** Read from `GET /Organisation`. An invoice in another currency is held, before any contact is created.
4. **Account codes.** Xero posts by account **code**, so [`config/xero_accounts.yaml`](config/xero_accounts.yaml) maps keywords to codes (whole words only). Every code is checked against `GET /Accounts` (active expense, overhead or direct-cost accounts only). A code the organisation doesn't have goes to the default account, **and the summary says so**.
5. **Tax, two ways** (`tax_mode` in the config):
   - `line` (default): the invoice's tax is its own line, with no Xero tax rate. Right for a business that isn't VAT/GST registered.
   - `tax_type`: every line gets a Xero tax type (for example `INPUT2`, UK 20% VAT on expenses) and Xero works the tax out. Before posting, the rate is read from `GET /TaxRates` and the bill is **held** if that rate doesn't give the tax printed on the invoice.
6. **Contact.** Searched with `searchTerm`, then matched on the **exact** name in code (so "Summit Ridge IT Services LLC West" never matches "Summit Ridge IT Services LLC"). If it exists, the tool asks Xero for that contact's bills with the same invoice number (`ContactIDs` + `InvoiceNumbers` + `Statuses` filters) and **refuses to create a second one**. Deleted or voided bills don't count. An invoice number with a comma in it (which would break Xero's comma-separated filter) is checked by paging through the contact's bills instead. If the contact doesn't exist, it is created.
7. **Create, note, read back.** `PUT /Invoices` creates the bill as **DRAFT** (or `--status SUBMITTED`, "awaiting approval"; approving is refused in code, that stays a person's job). The `Contact` element carries only the `ContactID`, as Xero's docs require, so the push can't overwrite the contact's details. A history note says which file it came from (`PUT /Invoices/{id}/History`), then the bill is read back by id and its total, number, contact and type are compared. Any Xero `Warnings` on the reply are shown, not hidden.

### Tokens, done properly

- **One-time connect:** `xero-push --connect` runs Xero's standard authorisation code flow. It opens Xero's login page with a random `state`, catches the redirect on `http://localhost:8723/callback` (Xero doesn't allow `127.0.0.1`), refuses a redirect whose `state` doesn't match, swaps the one-time code for tokens and saves the organisation's tenant id. It keeps the organisation connected **in this login** (matched on the token's `authentication_event_id`), ignores Practice Manager tenants, and asks for `--tenant-name` if several were ticked.
- **Least-privilege granular scopes:** `offline_access accounting.invoices accounting.contacts accounting.settings.read`. Xero assigns granular scopes to apps created since March 2026; the broad `accounting.transactions` is deprecated and not requested.
- **Rotating refresh tokens:** every refresh returns a new refresh token and the old one dies after a 30 minute grace period, so the new token is saved **before any other call** (a test checks the order). Access tokens (30 minutes) live in memory only.
- **Pluggable token store:** `--store keychain` (macOS Keychain items `xero-client-id`, `xero-client-secret`, `xero-tenant-id`, `xero-refresh-token`, written through `security -i` on stdin so a token never shows in the process list) or `--store file` (`XERO_CLIENT_ID` and `XERO_CLIENT_SECRET` from the environment, written values in a `0600` JSON file, git-ignored). The stores refuse to ever write the client secret.
- **401:** one refresh and one retry; a second 401 says the organisation may have disconnected the app. **403** says which scope is missing. **`invalid_grant`** stops the whole run with "run `--connect` once" instead of failing every invoice the same way.
- **429:** waits the `Retry-After` seconds Xero sends (minute limit: 60 calls per organisation), up to 3 times, then retries. If Xero says the **daily** limit is hit, it stops at once with the wait time instead of sleeping for hours. The calls left (`X-MinLimit-Remaining`, `X-DayLimit-Remaining`) are printed after each run.
- **400:** Xero's `ValidationErrors` messages, shown in full.
- No token or secret is ever printed, logged or put in an error message (there is a test for that).

### Run it

```bash
pip install -e .
# credentials: Keychain items xero-client-id / xero-client-secret (account set with --keychain-account),
# or XERO_CLIENT_ID / XERO_CLIENT_SECRET with --store file

xero-push --connect --store keychain        # once: log in to Xero, tick the organisation
xero-push --show-setup --store keychain     # base currency, expense account codes, tax rates

# read the invoices and show the bills that would be created (Claude is called, Xero is not)
xero-push samples/invoices_us/*.* --dry-run --out-dir xero-results

# push the saved extractions (no second Claude call). Saved .qbo-input.json files work too.
xero-push xero-results/*.xero-input.json --out-dir xero-results --store keychain --label "[TEST]"

# clean up a test draft
xero-push --delete-bill <InvoiceID> --store keychain
```

### Tested live on 5 November 2026 against Xero's Demo Company

Proven on Xero's **Demo Company (Global)**, base currency USD, not on a production organisation. The same five saved invoice extractions as the QuickBooks run were pushed (no new Claude calls), every test bill labelled `[TEST RECORD, portfolio demo]` in its history note. Output is in [`examples/xero/live-run/`](examples/xero/live-run/).

| Invoice | Result |
|---|---|
| `summit_it_invoice.pdf` (USD) | **Draft bill created**, contact created, total 1,930.53, read back OK |
| `harborline_print_invoice.docx` (USD) | **Draft bill created**, contact created, total 539.28, read back OK |
| `greenleaf_janitorial_invoice.xlsx` (USD) | **Draft bill created**, contact created, total 906.40, read back OK |
| `brightwater_invoice.pdf` (GBP) | **Held**: invoice is GBP, the organisation is USD, so foreign currency is held |
| `kestrel_invoice_scanned.pdf` (rough scan) | **Held**: invoice and due dates low confidence |
| The three created ones, run again | **All three skipped as duplicates**, nothing new created |

![The live re-run: three duplicates skipped, two held, token refreshed and saved](media/xero-live-rerun.png)

Also checked live against the Demo Company:

- **Token refresh:** a deliberately bad access token got a real 401; the client refreshed, saved the rotated refresh token and retried successfully.
- **Bad input:** a bill in currency `ZZZ` got a real 400, shown as `Organisation is not subscribed to currency ZZZ`. Nothing was created.
- **Delete:** `--delete-bill` removed a throwaway draft (status `DELETED`).
- **A finding worth knowing:** Xero does **not** reject an invalid `AccountCode` on a **draft** bill. It returns no 400 and silently stores the line with no account. So the tool's own check of every code against the organisation's chart of accounts (and of `default_account`, which stops the run if it isn't a real expense account) is what protects you here, not Xero. The stray draft from this probe was deleted.

Before the live run: **55 tests against a fake Xero** over HTTP, built to the request and reply shapes in Xero's documentation (token endpoint, `/connections`, `Organisation`, `Accounts`, `TaxRates`, `Contacts`, `Invoices`, `History`, the 400 `ValidationException` body, 401, 403 and 429 with `Retry-After` and `X-Rate-Limit-Problem`), plus a real dry run ([`examples/xero/`](examples/xero/)). The connect flow is tested end to end on a real localhost socket. The tests caught a real bug: a line of 3 x 3.3333 would have posted as 9.99 instead of 10.00, because Xero keeps 2 decimals on the unit price; such lines are now posted as 1 x the line amount.

### What is NOT proven

- **A production Xero organisation.** Only the Demo Company. A real organisation's chart of accounts and tax rates will need their own `xero_accounts.yaml`; `--show-setup` lists them.
- **The default account codes.** They are Xero's standard chart (429 General Expenses and so on), which the Demo Company uses. A real organisation may differ; unknown codes fall back to the default with a note.
- **The `invalid_grant` path live.** Tested with a mocked reply only.
- **Multicurrency.** Foreign-currency invoices are held, not posted.
- **`tax_type` mode live.** The live run used the default `line` mode. US automatic sales tax organisations were not tried.
- **Attaching the PDF to the bill**, approving, or paying it. Not built.
- **A certified Xero app.** New Xero apps start on the starter tier: up to 5 connected organisations and 1,000 API calls per organisation per day. Selling this widely needs a higher tier, and the Xero App Store needs certification.

## Safe posting

Two guards sit in front of both the QuickBooks and the Xero push, so a wrong invoice is stopped and a right one is never entered twice. They are in [`doc_extractor/safety.py`](doc_extractor/safety.py) and are shared by both add-ons.

**What was already there before this section:** held-for-review when a field is missing or low confidence; a check that the line items match the subtotal and that subtotal + tax matches the total; a lookup in QuickBooks or Xero for a bill from the same supplier with the same invoice number; a read-back of the posted total.

**What this section added:**

- **Totals check, with a reason.** Before anything is sent, the line items plus tax are compared with the invoice's printed total. A mismatch holds the invoice on the review list (`review_list.csv`) with the reason in plain words, for example `line items add up to 1530.00 but the invoice's net amount is 1900.00` (a line missing). One cent of rounding is allowed on the printed figures; the line sum gets an extra half cent per additional line, because each line is rounded to the cent on its own. A line with no readable amount holds the invoice too. The same function now serves both add-ons (before, each had its own copy of the logic).
- **A record of every posted invoice.** Each successful post is written to `posted_ledger.jsonl` (one JSON line, flushed to disk with a file lock, so two runs at once don't lose a line) the moment the bill exists. The key is the accounting company + supplier + invoice number + invoice date + total to the cent, ignoring letter case and spacing. A later push of the same invoice is refused with `already posted: this invoice went in as Bill 148 on <time>`, in the same run or any later run, on both the QuickBooks and Xero paths. Because it is a local record, it also catches the case where the accounting system's own lookup comes back empty (the bill was deleted there, or the supplier name was matched differently).
- **Different invoices still go through.** A similar number (`SR-10482` and `SR-10482A`) or the same invoice for a different company is a different key. The older vendor-plus-number lookup in QuickBooks or Xero still runs afterwards, so a revised invoice that reuses a number with other figures is still stopped there.
- **A failed push leaves no record.** If QuickBooks or Xero rejects the bill, nothing is written, so the invoice can be fixed and pushed again.

Where the record lives: `<out-dir>/posted_ledger.jsonl` by default, or `--ledger PATH` (on `qbo-push` and `xero-push`). Use the same file on every run for the same company; the key includes the company, so one file can serve several. If the file is damaged (a line that isn't valid JSON), the push stops with a message instead of carrying on without it.

**Proven:** 29 new tests (150 in the repo, all passing, lint clean), against the same fake QuickBooks and fake Xero as the add-on tests:

- totals: match, mismatch, no subtotal printed, one cent of rounding allowed and two refused, 30 rounded lines, a missing line out of three, an unreadable line, and the same checks through both planners with nothing posted when held;
- never twice: the same invoice twice in one run, across two runs (with the accounting system's lookup emptied to prove the record alone stops it), a retry after a rejected push, a similar number, the same supplier and number with other figures, a different company, a dry run (never reads or writes the record), and both command lines end to end;
- the record itself: key ignores case and spacing but not figures, survives a new object, damaged file refused, 40 writers at once lose nothing.

Each new guard was also broken on purpose to check the tests notice (record never written, record never read, totals check removed): 8 or 9 tests failed each time.

**Not proven:**

- None of this has been run against the live Intuit sandbox or Xero Demo Company; the live runs above (4 and 5 November 2026) are from before it was added.
- The record is a local file. If it is deleted or a run uses a different `--ledger` path, only the old vendor-plus-number lookup protects you.
- A crash in the instant between the accounting system accepting the bill and this tool writing the record would leave the bill without a record; the vendor-plus-number lookup would still catch a re-push.
- The total check can only compare figures the model read; it can't know if the invoice itself is wrong.

## Time saved

**25 invoices: about an hour by hand, under 4 minutes with the build.** *Demo data.*

Measured on 6 December 2026 with 25 invented US supplier invoices (75 line items) read by the AI and pushed as draft bills into Xero's Demo Company. No client documents.

- **Build, end to end:** 158.5 s for the AI to read and check all 25, then 71.5 s to create the bills in Xero (that includes 17 s waiting on Xero's rate limit). Total 230 s, about 3.8 minutes, measured with a clock.
- **23 of 25 became draft bills with nobody touching them.** 2 were held for a person to review (the AI marked a field low confidence), which is the design, not a failure. Reviewing 2 by hand adds a few minutes on top.
- **By hand, estimated (not timed on a person):** 25 invoices, 425 fields, 3,807 characters to type. Per invoice: 20 s to open and read, 15 s to start a new bill and pick the supplier, 3 s per field, typing at 40 words per minute, 30 s to check and save. That is about 2.7 minutes each, about 67 minutes for 25.

The test bills were deleted from the Demo Company afterwards. The batch generator is [`scripts/make_timing_batch.py`](scripts/make_timing_batch.py). The by-hand figure is a stated model, so treat the saving as "roughly an hour versus a few minutes", not a precise ratio.

## Limitations

- OCR quality sets the ceiling on scans. Very poor scans, handwriting and photos taken at an angle will produce more review items. Tesseract is free and local; a cloud OCR service would read rough scans better.
- Long documents are sent whole. That suits invoices, forms and credentials (a few pages); a 200-page contract would need splitting first.
- Ambiguous dates like 03/10/2026 are flagged, not solved. If a client's suppliers always use one date format, adding it to the schema description fixes this.
- The value check is literal. A model that reformats a text value (for example adds spaces to a reference) gets marked down a level even when it is right. That is deliberate: false alarms are cheaper than silent mistakes.
- Forms are matched by field name. Filling a third-party form whose field names you can't change needs a small mapping step, which isn't built.
- Not tested on: encrypted PDFs, `.doc` (old Word) or `.xls` (old Excel) files, non-English documents, or large batches.

## Security

- The API key is read from the environment only. `.env` is git-ignored and `.env.example` holds a placeholder.
- Document text goes to the Anthropic API for extraction. For sensitive documents, check that fits the client's data rules before use.
- The tool never sends, approves or pays anything, and never posts the same invoice twice (see [Safe posting](#safe-posting)). The QuickBooks add-on creates Bills (unpaid, for a person to approve and pay) and the Xero add-on creates DRAFT (or SUBMITTED) bills; approving is refused in code.
- QuickBooks and Xero credentials come from the Keychain or the environment; the rotated refresh token is written to the Keychain or a `0600` file that is git-ignored. Nothing secret is in the repo.

## Stack

Python · Anthropic Claude API (structured outputs, Sonnet 5.5) · QuickBooks Online Accounting API v3 (OAuth 2.0, rotating refresh tokens) · Xero Accounting API 2.0 (OAuth 2.0 auth code flow, granular scopes) · requests · pdfplumber · Tesseract OCR (pytesseract) · pypdf (form filling, annotations) · python-docx · openpyxl · PyYAML · pytest · responses · ruff · GitHub Actions

---
Part of a small portfolio of tested automation/AI builds; see [ParishSynthMind](https://github.com/ParishSynthMind) for the others.
