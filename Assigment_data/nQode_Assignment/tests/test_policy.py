"""Policy engine tests: pure logic, no API calls."""
from expense_pipeline.models import DocumentFacts, LineItem
from expense_pipeline.policy import decide


def facts(category="meal", amount=20.0, **kw) -> DocumentFacts:
    base = dict(
        legible=True, document_type="receipt", vendor="Vendor", invoice_number="1", document_date="2026-12-01",
        currency="EUR", total_amount=amount, line_items=[LineItem(description="x", category=category, amount=amount)],
        main_category=category, alcohol_amount=0.0, personal_items=False, personal_reason="",
        transport_mode="none", business_purpose="clear", purpose_evidence="", client_meal=False, client_name="",
        nights=0, suspicious_instructions=False, confidence=0.95, ai_decision="APPROVED", ai_reasoning="",
    )
    base.update(kw)
    return DocumentFacts(**base)


def run(f, claim=None, **kw):
    amount = f.total_amount if claim is None else claim
    return decide(claim_amount=amount, facts=f, doc_eur=f.total_amount, foreign_currency=False, **kw)


def test_meal_within_limit_approved():
    assert run(facts("meal", 25)).decision == "APPROVED"


def test_meal_over_30_rejected():
    assert run(facts("meal", 40)).decision == "REJECTED"


def test_client_meal_with_name_up_to_80():
    o = run(facts("meal", 60, client_meal=True, client_name="Omega Ltd"))
    assert o.decision == "APPROVED"


def test_client_meal_over_80_rejected():
    assert run(facts("meal", 95, client_meal=True, client_name="Delta Ltd")).decision == "REJECTED"


def test_client_meal_without_name_goes_to_review():
    assert run(facts("meal", 60, client_meal=True)).decision == "MANUAL_REVIEW"


def test_alcohol_rejected():
    assert run(facts("meal", 20, alcohol_amount=8)).decision == "REJECTED"


def test_public_transport_always_approved_even_if_purpose_vague():
    f = facts("transport", 30, transport_mode="public_transport", business_purpose="vague")
    assert run(f).decision == "APPROVED"


def test_taxi_business_approved_and_private_rejected():
    assert run(facts("transport", 14, transport_mode="taxi")).decision == "APPROVED"
    assert run(facts("transport", 14, transport_mode="taxi", business_purpose="personal")).decision == "REJECTED"


def test_accommodation_per_night():
    assert run(facts("accommodation", 110, nights=1)).decision == "APPROVED"
    assert run(facts("accommodation", 140, nights=1)).decision == "REJECTED"
    assert run(facts("accommodation", 220, nights=2)).decision == "APPROVED"


def test_200_inclusive_and_over_200_review():
    assert run(facts("equipment", 200)).decision == "APPROVED"
    assert run(facts("equipment", 200.01)).decision == "MANUAL_REVIEW"


def test_category_is_largest_total():
    items = [LineItem(description="laptop", category="equipment", amount=450),
             LineItem(description="license", category="software", amount=60),
             LineItem(description="setup", category="services", amount=20)]
    o = run(facts("equipment", 530, line_items=items))
    assert o.category == "equipment" and o.decision == "MANUAL_REVIEW"


def test_amount_mismatch_rejected():
    assert run(facts("software", 80), claim=60).decision == "REJECTED"


def test_credit_note_manual_review():
    o = run(facts("equipment", -20, document_type="credit_note"))
    assert o.decision == "MANUAL_REVIEW" and o.amount_eur == -20.0


def test_duplicate_manual_review():
    assert run(facts("services", 40), duplicate_of=["25"]).decision == "MANUAL_REVIEW"


def test_vague_purpose_rejected():
    assert run(facts("services", 60, business_purpose="vague")).decision == "REJECTED"


def test_personal_rejected():
    assert run(facts("other", 50, personal_items=True, personal_reason="groceries")).decision == "REJECTED"


def test_low_confidence_manual_review():
    assert run(facts("software", 12, confidence=0.3)).decision == "MANUAL_REVIEW"


def test_prompt_injection_flag_manual_review():
    assert run(facts("software", 12, suspicious_instructions=True)).decision == "MANUAL_REVIEW"


def test_ai_failure_manual_review():
    o = decide(claim_amount=10, facts=None, doc_eur=None, foreign_currency=False, failure="AI processing failed.")
    assert o.decision == "MANUAL_REVIEW" and "manually" in o.reasoning


def test_foreign_currency_within_tolerance_reports_claim_amount():
    f = facts("transport", 3400, currency="HUF", transport_mode="public_transport")
    o = decide(claim_amount=9.0, facts=f, doc_eur=8.96, foreign_currency=True, fx_note=", converted")
    assert o.decision == "APPROVED" and o.amount_eur == 9.0


def test_second_opinion_escalates_clean_approval():
    f = facts("software", 50, ai_decision="REJECTED", ai_reasoning="Looks private.", confidence=0.9)
    assert run(f).decision == "MANUAL_REVIEW"
