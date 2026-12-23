"""All tunable settings and policy constants in one place."""
import os

CATEGORIES = ("meal", "transport", "accommodation", "equipment", "software", "services", "other")
DECISIONS = ("APPROVED", "REJECTED", "MANUAL_REVIEW")

# --- AI service -------------------------------------------------------------
MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest")
# Free tier of Flash-Lite is ~15 requests/minute; stay safely below it.
REQUESTS_PER_MINUTE = int(os.getenv("REQUESTS_PER_MINUTE", "12"))
MAX_RETRIES = 6
RETRYABLE_HTTP = {429, 500, 502, 503, 504}
# Bump when the prompt/schema changes: it is part of the cache key.
PROMPT_VERSION = "v1"

# --- Expense policy (numbers from the assignment) ---------------------------
MEAL_LIMIT = 30.00
CLIENT_MEAL_LIMIT = 80.00
ACCOMMODATION_NIGHT_LIMIT = 120.00
AUTO_APPROVE_LIMIT = 200.00          # equipment / software / services, inclusive

# --- Matching and safety margins -------------------------------------------
AMOUNT_TOLERANCE_EUR = 0.02          # claim vs. document, document in EUR
FX_TOLERANCE_PCT = 0.03              # claim vs. document, document in another currency
LOW_CONFIDENCE = 0.60                # below this the AI is not trusted -> manual review
SECOND_OPINION_CONFIDENCE = 0.80     # AI says REJECTED with this confidence, rules say APPROVED

# --- Judgement calls (documented in README; change here) --------------------
MISMATCH_DECISION = "REJECTED"           # claim amount != document amount
VAGUE_PURPOSE_DECISION = "REJECTED"      # no clear business purpose
ESCALATE_ON_AI_DISAGREEMENT = True       # AI says REJECTED, rules say APPROVED -> MANUAL_REVIEW
SANITY_REVIEW_ABOVE = 1000.00            # any document above this goes to a human