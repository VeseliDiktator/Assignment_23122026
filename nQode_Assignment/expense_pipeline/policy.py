"""Deterministic policy engine.

The AI reads documents and judges the fuzzy questions (what is this, is it personal,
is there a business purpose). The hard numeric rules are applied here in code, so a
threshold can never be "forgotten" or talked away by the model or by a document.
"""
from dataclasses import dataclass

from . import config as C
from .models import DocumentFacts


@dataclass
class Outcome:
    category: str
    amount_eur: float
    decision: str
    reasoning: str


def _eur(x: float) -> str:
    return f"{x:.2f} EUR"


def normalize_category(value: str) -> str:
    v = (value or "").strip().lower()
    return v if v in C.CATEGORIES else "other"


def derive_category(f: DocumentFacts) -> str:
    """Category with the largest total over the line items (assignment rule)."""
    totals: dict[str, float] = {}
    for item in f.line_items:
        cat = normalize_category(item.category)
        totals[cat] = totals.get(cat, 0.0) + abs(item.amount)
    if totals and max(totals.values()) > 0:
        return max(totals.items(), key=lambda kv: (kv[1], -C.CATEGORIES.index(kv[0])))[0]
    return normalize_category(f.main_category)


def _failure(claim_amount: float, category: str, why: str) -> Outcome:
    return Outcome(category, claim_amount, "MANUAL_REVIEW", why)


def decide(
    *,
    claim_amount: float,
    facts: DocumentFacts | None,
    doc_eur: float | None,
    foreign_currency: bool,
    fx_note: str = "",
    duplicate_of: list[str] | None = None,
    failure: str = "",
) -> Outcome:
    # --- cannot analyse at all -------------------------------------------------
    if facts is None:
        return _failure(claim_amount, "other",
                        f"{failure or 'Document could not be processed automatically.'} "
                        "Reviewer should open the PDF and process the claim manually.")
    category = derive_category(facts)
    if not facts.legible:
        return _failure(claim_amount, category,
                        "The document is unreadable or is not an invoice/receipt. "
                        "Reviewer should check the attachment and ask the employee for a valid document.")
    if doc_eur is None:
        return _failure(claim_amount, category,
                        f"Could not convert {facts.total_amount:.2f} {facts.currency} to EUR. "
                        "Reviewer should convert the amount and compare it with the claim.")

    # --- special handling rules first (9, 10) ----------------------------------
    if facts.suspicious_instructions:
        return _failure(claim_amount, category,
                        "The document contains text that tries to instruct the reviewer/AI. "
                        "Reviewer should inspect the document for tampering.")
    if doc_eur < 0 or facts.document_type == "credit_note":
        return Outcome(category, round(doc_eur, 2), "MANUAL_REVIEW",
                       f"Credit note / refund of {_eur(abs(doc_eur))}. Reviewer should check the original "
                       "expense and that the refund is booked against it.")
    if duplicate_of:
        ids = ", ".join(duplicate_of)
        return Outcome(category, round(doc_eur, 2), "MANUAL_REVIEW",
                       f"The same document was submitted more than once (also claim {ids}). "
                       "Reviewer should decide which submission, if any, is legitimate.")
    if abs(doc_eur) > C.SANITY_REVIEW_ABOVE:
        return Outcome(category, round(doc_eur, 2), "MANUAL_REVIEW",
                       f"Unusually high amount ({_eur(doc_eur)}). Reviewer should verify the document and the business need.")

    # --- amount used in results.csv --------------------------------------------
    tol = max(0.50, C.FX_TOLERANCE_PCT * abs(claim_amount)) if foreign_currency else C.AMOUNT_TOLERANCE_EUR
    matches = abs(doc_eur - claim_amount) <= tol
    amount = round(claim_amount if (foreign_currency and matches) else doc_eur, 2)

    reject: list[str] = []
    review: list[str] = []
    ok: list[str] = []

    # rule 8: amount must match
    if not matches:
        msg = f"Claimed {_eur(claim_amount)} but the document shows {_eur(doc_eur)}."
        (reject if C.MISMATCH_DECISION == "REJECTED" else review).append(
            msg + ("" if C.MISMATCH_DECISION == "REJECTED" else " Reviewer should clarify the difference."))
    else:
        ok.append(f"Amount matches the document ({_eur(amount)}{fx_note}).")

    # rule 5: alcohol
    if facts.alcohol_amount and facts.alcohol_amount > 0:
        reject.append(f"The document contains alcohol ({facts.alcohol_amount:.2f} {facts.currency}), "
                      "which is not reimbursed.")

    # rule 6: personal
    if facts.personal_items or facts.business_purpose == "personal":
        reject.append("Personal expense" + (f" ({facts.personal_reason})" if facts.personal_reason else "")
                      + ", which is not reimbursed.")

    # rule 7: business purpose (public transport is always approved, rule 2)
    public_transport = category == "transport" and facts.transport_mode == "public_transport"
    if facts.business_purpose == "vague" and not public_transport:
        msg = "No clear business purpose can be established from the description or the document."
        if C.VAGUE_PURPOSE_DECISION == "REJECTED":
            reject.append(msg)
        else:
            review.append(msg + " Reviewer should ask the employee for the purpose.")

    # category rules (1-4)
    if category == "meal":
        name = facts.client_name.strip()
        if facts.client_meal and name:
            if doc_eur <= C.CLIENT_MEAL_LIMIT:
                ok.append(f"Client meal with {name} is within the {C.CLIENT_MEAL_LIMIT:.0f} EUR limit.")
            else:
                reject.append(f"Client meal of {_eur(doc_eur)} exceeds the {C.CLIENT_MEAL_LIMIT:.0f} EUR limit.")
        elif doc_eur <= C.MEAL_LIMIT:
            ok.append(f"Meal is within the {C.MEAL_LIMIT:.0f} EUR limit.")
        elif facts.client_meal and doc_eur <= C.CLIENT_MEAL_LIMIT:
            review.append(f"Client meal of {_eur(doc_eur)} but the client's name is not stated. "
                          "Reviewer should obtain the client's name from the employee.")
        elif facts.client_meal:
            reject.append(f"Client meal of {_eur(doc_eur)} exceeds the {C.CLIENT_MEAL_LIMIT:.0f} EUR limit.")
        else:
            reject.append(f"Meal of {_eur(doc_eur)} exceeds the {C.MEAL_LIMIT:.0f} EUR limit.")

    elif category == "transport":
        if facts.transport_mode == "public_transport":
            ok.append("Public transport is always approved.")
        elif facts.transport_mode == "taxi":
            if facts.business_purpose == "clear":
                ok.append("Taxi with a business purpose is approved.")
            else:
                reject.append("Taxi without a clear business purpose is not reimbursed.")
        else:
            review.append("Transport of a type the policy does not cover (e.g. flight, rental car, parking). "
                          "Reviewer should decide whether it is reimbursable.")

    elif category == "accommodation":
        if facts.nights <= 0:
            review.append("Accommodation but the number of nights cannot be determined. "
                          "Reviewer should check the nightly rate against the 120 EUR limit.")
        else:
            per_night = doc_eur / facts.nights
            if per_night <= C.ACCOMMODATION_NIGHT_LIMIT + 0.005:
                ok.append(f"Accommodation of {per_night:.2f} EUR/night is within the "
                          f"{C.ACCOMMODATION_NIGHT_LIMIT:.0f} EUR limit.")
            else:
                reject.append(f"Accommodation costs {per_night:.2f} EUR/night, above the "
                              f"{C.ACCOMMODATION_NIGHT_LIMIT:.0f} EUR limit.")

    elif category in ("equipment", "software", "services"):
        if doc_eur <= C.AUTO_APPROVE_LIMIT:
            ok.append(f"{category.capitalize()} of {_eur(doc_eur)} is within the "
                      f"{C.AUTO_APPROVE_LIMIT:.0f} EUR auto-approval limit.")
        else:
            review.append(f"{category.capitalize()} of {_eur(doc_eur)} is over the "
                          f"{C.AUTO_APPROVE_LIMIT:.0f} EUR limit. Reviewer should confirm the need and approve.")

    else:  # other
        review.append("Category 'other' has no policy rule. Reviewer should decide whether it is reimbursable.")

    # AI itself is unsure
    if facts.confidence < C.LOW_CONFIDENCE:
        review.append(f"The AI was not confident in its reading (confidence {facts.confidence:.2f}). "
                      "Reviewer should verify the extracted amount and category against the PDF.")

    # decision: a clear violation wins, otherwise anything uncertain goes to a human
    if reject:
        decision, text = "REJECTED", " ".join(reject)
    elif review:
        decision, text = "MANUAL_REVIEW", " ".join(review)
    else:
        decision, text = "APPROVED", " ".join(ok)

    # second opinion: AI disagrees with a clean approval -> let a human look
    if (decision == "APPROVED" and C.ESCALATE_ON_AI_DISAGREEMENT
            and facts.ai_decision.strip().upper() == "REJECTED"
            and facts.confidence >= C.SECOND_OPINION_CONFIDENCE):
        decision = "MANUAL_REVIEW"
        text = (f"Rules would approve, but the AI's own assessment disagrees: {facts.ai_reasoning.strip()} "
                "Reviewer should check this point.")

    return Outcome(category, amount, decision, text)
