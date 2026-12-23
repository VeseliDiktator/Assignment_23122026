"""Placeholder for the AI model (offline fallback, --mock).

Uses simple text heuristics instead of a model. It exists so the rest of the pipeline can be
run and tested without API access; results are only as good as these keyword rules.
"""
import io
import re

from pypdf import PdfReader

from .models import DocumentFacts, LineItem

_ALC = re.compile(r"\b(beer|wine|vodka|whisk(?:e)?y|rakija|cocktail|prosecco|gin)\b", re.I)


class MockExtractor:
    name = "mock"

    def extract(self, pdf: bytes, claim: dict) -> DocumentFacts:
        text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(pdf)).pages)
        low = text.lower()
        m = re.search(r"total[^\d-]*(-?\d+(?:[.,]\d{1,2})?)\s*([A-Z]{3})?", text, re.I)
        total = float(m.group(1).replace(",", ".")) if m else 0.0
        currency = (m.group(2) if m and m.group(2) else "EUR").upper()
        if any(w in low for w in ("taxi", "uber", "bolt")):
            cat, mode = "transport", "taxi"
        elif any(w in low for w in ("bus", "train", "metro", "tram", "ticket")):
            cat, mode = "transport", "public_transport"
        elif any(w in low for w in ("hotel", "night", "room")):
            cat, mode = "accommodation", "none"
        elif any(w in low for w in ("lunch", "dinner", "breakfast", "restaurant", "meal")):
            cat, mode = "meal", "none"
        elif any(w in low for w in ("license", "licence", "subscription", "plan", "software")):
            cat, mode = "software", "none"
        elif any(w in low for w in ("laptop", "monitor", "keyboard", "mouse", "headset")):
            cat, mode = "equipment", "none"
        else:
            cat, mode = "services", "none"
        nights = int(re.search(r"(\d+)\s*night", low).group(1)) if re.search(r"(\d+)\s*night", low) else (1 if cat == "accommodation" else 0)
        desc = claim["description"].lower()
        vague = desc.strip() in ("", "misc", "expenses")
        cm = re.search(r"client,?\s+([A-Z][\w ]+)", claim["description"])
        return DocumentFacts(
            legible=bool(text.strip()), document_type="credit_note" if total < 0 else "invoice",
            vendor=text.strip().splitlines()[0] if text.strip() else "",
            invoice_number=(re.search(r"No\.?\s*([\w/\-]+)", text).group(1) if re.search(r"No\.?\s*([\w/\-]+)", text) else ""),
            document_date="", currency=currency, total_amount=total,
            line_items=[LineItem(description="document total", category=cat, amount=total)],
            main_category=cat, alcohol_amount=total if _ALC.search(text) else 0.0,
            personal_items=False, personal_reason="", transport_mode=mode,
            business_purpose="vague" if vague else "clear", purpose_evidence="claim description (mock)",
            client_meal="client" in desc, client_name=cm.group(1).strip() if cm else "",
            nights=nights, suspicious_instructions=False, confidence=0.7,
            ai_decision="", ai_reasoning="mock extractor, no AI opinion",
        )
