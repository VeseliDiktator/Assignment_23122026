# Documentation

## 1. Project layout

```
nQode_Assignment/
├── setup.sh                 one-time setup (venv, dependencies, .env)
├── run.sh                   run the pipeline / tests / clean cache
├── requirements.txt
├── .env.example             template for the API key (copy to .env)
├── expense_pipeline/
│   ├── __main__.py          CLI entry point (argument parsing, summary)
│   ├── pipeline.py          orchestration, duplicate detection, writing results.csv / audit.jsonl
│   ├── ai_extractor.py      Gemini client: rate limiter, retries, cache, structured output
│   ├── prompt.py            system prompt + policy text sent to the model
│   ├── models.py            schema of what the AI must return (DocumentFacts)
│   ├── policy.py            deterministic policy engine -> category, amount, decision, reasoning
│   ├── fx.py                currency conversion to EUR (ECB rates, static fallback)
│   ├── mock_extractor.py    offline keyword placeholder instead of the model (--mock)
│   ├── compare.py           diff two results.csv files (regression check)
│   └── config.py            all constants: model, limits, policy numbers, judgement calls
├── tests/                   pytest suite (no network needed)
└── docs/DOCUMENTATION.md    this file
```

## 2. Input and output

**Input** (in the data folder): `claims.csv` with columns `id, employee, submitted_date, amount_eur, description, document`,
and `documents/<file>.pdf` for every row.

**Output**
| File | Content |
|---|---|
| `results.csv` | `id, category, amount_eur, decision, reasoning`; category is one of the seven allowed values, decision is `APPROVED` / `REJECTED` / `MANUAL_REVIEW`, amount has two decimals |
| `audit.jsonl` | one JSON line per claim: extracted facts, the AI's own proposed decision, the final decision, `ai_agrees`, duplicates, failure reason |
| `.cache/` | cached AI answers (git-ignored) |

## 3. Processing steps

1. **Load** `claims.csv`; for each claim read the PDF.
2. **AI extraction**: one request per PDF to Gemini with a JSON schema (`models.DocumentFacts`); `temperature=0`.
3. **Currency**: totals not in EUR are converted (`fx.py`).
4. **Duplicates**: documents are compared by file hash and by vendor + invoice number (or vendor + date + total).
5. **Policy engine** (`policy.decide`) produces the decision and a readable reason.
6. **Write** `results.csv` and `audit.jsonl`.

### Decision order
1. AI failed, unreadable document, currency not convertible, suspicious instructions in the PDF → `MANUAL_REVIEW`
2. Credit note / negative amount → `MANUAL_REVIEW`
3. Same document submitted more than once → `MANUAL_REVIEW` (all submissions)
4. Any clear violation (amount mismatch, alcohol, personal, no business purpose, over a meal/accommodation limit, taxi without business) → `REJECTED`
5. Anything uncertain (over 200 EUR for equipment/software/services, low AI confidence, uncovered category) → `MANUAL_REVIEW`
6. Otherwise `APPROVED`
7. Final check: rules say `APPROVED` but the AI confidently says `REJECTED` → `MANUAL_REVIEW`

### Policy numbers (config.py)
| Rule | Value |
|---|---|
| Meal | ≤ 30 EUR |
| Meal with a named client | ≤ 80 EUR |
| Accommodation | ≤ 120 EUR per night |
| Equipment / software / services | ≤ 200 EUR approved (inclusive), above → manual review |
| Claim vs document tolerance | 0.02 EUR (EUR), 3 % (other currencies) |
| AI low-confidence threshold | 0.60 |

## 4. Configuration

| Setting | Where | Default |
|---|---|---|
| `GEMINI_API_KEY` | `.env` or environment | required (unless `--mock`) |
| `GEMINI_MODEL` | `.env` or `--model` | `gemini-flash-lite-latest` |
| `REQUESTS_PER_MINUTE` | `.env` | `12` (free-tier limit is about 15) |
| `DATA_DIR` | environment, used by `run.sh` | auto-detected |
| `MISMATCH_DECISION`, `VAGUE_PURPOSE_DECISION`, `ESCALATE_ON_AI_DISAGREEMENT` | `config.py` | `REJECTED`, `REJECTED`, `True` |
| `PROMPT_VERSION` | `config.py` | `v1`, change it after editing the prompt |

## 5. Changing behaviour: which file to edit

| Problem | Look at | Fix in |
|---|---|---|
| Wrong total, currency, category, missing minus sign | `facts` of that claim in `audit.jsonl` | `prompt.py` (then bump `PROMPT_VERSION` or `./run.sh clean`) |
| Facts correct but wrong decision | `policy.py`, `config.py` | policy logic or constants |
| Many `MANUAL_REVIEW` with "AI processing failed" | console output | API key, quota, model name |

## 6. Rate limits and error handling

* Requests are spaced at least `60 / REQUESTS_PER_MINUTE` seconds apart.
* HTTP 429, 500, 502, 503, 504 and network errors: retried up to 6 times with exponential backoff (server retry hint is honoured).
* Invalid model output is retried. Other errors (e.g. invalid key, 404 model) are not retried and the claim goes to `MANUAL_REVIEW` with the reason.
* Daily quota exhausted (HTTP 429 "per day"): the run continues without further requests, the remaining claims go to manual review; run again after the reset (09:00 in Serbia). Cached answers are reused.

## 7. Tests

`./run.sh test` (or `pytest`) runs 26 tests offline: each policy rule and boundary, category by largest total, duplicates, credit notes, injection flag, retry/backoff and quota behaviour with a fake client, and an end-to-end run with the mock extractor.

## 8. Troubleshooting

| Message | Cause and fix |
|---|---|
| `ModuleNotFoundError: No module named 'google'` | dependencies not installed in the active environment: `./setup.sh` |
| `claims.csv not found` | `DATA_DIR=/path/to/folder ./run.sh` |
| `Set GEMINI_API_KEY ...` | put the key into `.env`, no quotes, no spaces around `=` |
| `API error 404 ... models/... not found` | model alias not available for the API version or key: list models (below) and use `--model` |
| `API error 400 ... API key not valid` | key copied wrongly |
| `API error 429` on the first request | project quota already used: create the key in a new Google Cloud project |
| Results look stale after changing the prompt | `./run.sh clean` |

List models available to your key:
```bash
.venv/bin/python - <<'PY'
import os
from dotenv import load_dotenv; load_dotenv()
from google import genai
from google.genai import types
c = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=types.HttpOptions(api_version="v1beta"))
for m in c.models.list():
    if "generateContent" in (m.supported_actions or []): print(m.name)
PY
```
