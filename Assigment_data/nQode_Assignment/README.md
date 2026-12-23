# AI pipeline for expense claims (nQode practical assignment)

For every claim in `claims.csv` the pipeline reads the attached PDF with an AI model, determines the
**category**, the **amount in EUR** and a **decision** (`APPROVED`, `REJECTED`, `MANUAL_REVIEW`) with a short
explanation, and writes `results.csv`.

## How to run

Requirements: Python 3.10+, a Gemini API key (free, https://aistudio.google.com/api-keys; create it in a **new** Google Cloud project).

```bash
./setup.sh              # once: creates .venv, installs dependencies, creates .env (asks for the key)
./run.sh --limit 3      # quick test on the first 3 claims
./run.sh                # all claims  ->  results.csv, audit.jsonl
```

`run.sh` finds the data folder (`claims.csv` + `documents/*.pdf`) automatically in `./Assigment_data`, `../Assigment_data` or `./data`;
otherwise set it explicitly: `DATA_DIR=/path/to/folder ./run.sh`.

| Command | What it does |
|---|---|
| `./run.sh` | process all claims with the AI model |
| `./run.sh --limit N` | only the first N claims |
| `./run.sh --mock` | no AI call, keyword placeholder (for offline use) |
| `./run.sh --model NAME` | use another Gemini model |
| `./run.sh test` | run the unit tests (no API needed) |
| `./run.sh clean` | delete the AI answer cache |
| `./run.sh help` | usage and all CLI options |

Manual equivalent without the scripts:

```bash
python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
cp .env.example .env     # set GEMINI_API_KEY there, or: export GEMINI_API_KEY=...
python -m expense_pipeline --data-dir path/to/Assigment_data
```

The key is read from `GEMINI_API_KEY` (environment or `.env`, which is git-ignored) and is never stored in the repository.
Outputs: `results.csv` (required columns) and `audit.jsonl` (per-claim trace: extracted facts, the AI's own proposed
decision, final decision). More details: [docs/DOCUMENTATION.md](docs/DOCUMENTATION.md).

## AI model and why

**Google Gemini, `gemini-flash-lite-latest`** (free tier, as suggested; ~15 requests/min, ~500/day).
It reads PDFs natively (so scans and unusual layouts work without a separate OCR step), supports structured
JSON output validated against a schema, and 40 documents need only 40 requests. The model name can be
changed with `GEMINI_MODEL`. `temperature=0` is used for repeatable output.

## How the pipeline arrives at its results

```
claims.csv + PDF ──► AI (1 request per document) ──► structured facts (JSON, schema-validated)
                                                          │
            currency → EUR ◄──────────────────────────────┤
            duplicate detection (whole batch) ◄───────────┤
                                                          ▼
                                   policy engine (plain code) ──► decision + reasoning ──► results.csv
```

1. **AI reads and judges the fuzzy parts.** For each PDF the model returns line items with categories, total and
   currency, alcohol amount, whether anything is personal, transport type (public / taxi / other), whether there is
   a business purpose (using both the document and the claim description), client name, number of nights, a
   confidence score and its own preliminary verdict.
2. **Code applies the hard rules.** Thresholds (30 / 80 / 120 / 200 EUR), "largest category total wins",
   amount matching, credit notes and duplicates are deterministic in `policy.py`. A model can misread a number
   but it cannot "forget" a limit, and instructions hidden in a PDF cannot change a threshold.
3. **Safety net.** The AI's own verdict is compared with the rules. If the rules would approve but the AI
   confidently says REJECTED, the claim goes to `MANUAL_REVIEW`. Low model confidence also goes to a human.
   Everything is recorded in `audit.jsonl` so disagreements can be inspected.
4. **Prompt-injection defence.** Document text is declared untrusted in the prompt; a document that tries to
   instruct the reader is flagged and sent to manual review.

### Judgement calls (the policy leaves these open; all are constants in `config.py`)
* Order of precedence: credit note / duplicate / unreadable → `MANUAL_REVIEW`; otherwise any clear violation → `REJECTED`;
  otherwise anything uncertain → `MANUAL_REVIEW`; else `APPROVED`.
* Duplicates: **all** submissions of the same document go to manual review (found by file hash and by vendor + invoice number).
* Amount mismatch between claim and document → `REJECTED`. No business purpose ("misc", "Expenses") → `REJECTED`.
* A document with alcohol is rejected as a whole (no partial reimbursement).
* Client meal over 30 EUR without a client name → `MANUAL_REVIEW` (the name may just be missing); over 80 EUR → `REJECTED`.
* Transport that is neither public transport nor taxi (flights, rental car, parking) and category `other` → `MANUAL_REVIEW`, the policy has no rule for them.
* Non-EUR documents are converted with ECB rates (frankfurter API, approximate fallback table). If the converted amount is
  within 3 % of the claim, the claimed EUR amount is reported.

### Rate limits and errors
* A limiter keeps requests below 12/min (limit ≈ 15).
* HTTP 429/500/502/503/504 and network errors are retried with exponential backoff (honouring the server's retry hint).
  Invalid model output is retried. A document that still fails becomes `MANUAL_REVIEW` with the reason, the batch never crashes.
* Daily quota exhaustion is detected: remaining documents are marked for manual review and the run ends cleanly.
* Every AI answer is cached in `.cache/` (key: PDF + prompt + model + prompt version), so re-running spends no quota
  on documents that were already analysed and a failed run can simply be repeated.

## Tests
`./run.sh test` (or `pytest`) runs 26 tests without network access: every policy rule and boundary (30/80/120/200), category by largest
total, duplicates, credit notes, injection flag, retry/backoff and quota behaviour with a fake client, and an end-to-end
run with the placeholder extractor.

## Protecting against regressions (bonus)
1. **Golden set.** Hand-label the 40 claims once (category, amount, decision) in `tests/golden.csv`.
2. **Layer 1, every commit, free:** the unit tests of the policy engine (deterministic, no model).
3. **Layer 2, on every prompt/model/schema change:** run the pipeline against the golden set and diff it
   (`python -m expense_pipeline.compare golden.csv results.csv`). Block the change if accuracy drops or if any previously correct claim
   flips; show a per-claim diff in the pull request. `PROMPT_VERSION` is part of the cache key, so a prompt change always forces a fresh run.
4. **Pin the model** to a dated version instead of a `-latest` alias, which can change silently; re-run the golden set before upgrading.
5. **Measure flakiness:** run each case 3 times and flag claims whose decision is unstable.
6. **In production:** track the share of MANUAL_REVIEW, AI-vs-rules disagreements and sampled human corrections as drift signals.

## What I would improve with more time
* Partial reimbursement (e.g. approve the non-alcohol part of a meal) and per-person meal limits.
* A second independent AI pass (judge) only for borderline cases, plus a golden-set evaluation in CI.
* Real currency handling at the invoice date for all cases, and checks of document date vs. submission date.
* Human-in-the-loop UI for MANUAL_REVIEW with the PDF next to the AI's extracted fields.
* Structured logging/metrics, async batching within the rate limit, PII redaction before sending documents to an external model.

## Use of AI tools
Claude (Anthropic) was used as a coding assistant for scaffolding, tests and README drafting; design decisions and
policy interpretation were reviewed by me.
