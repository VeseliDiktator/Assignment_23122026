"""Orchestration: load claims -> AI extraction -> duplicate detection -> policy -> results.csv."""
import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from . import fx
from .ai_extractor import ExtractionError, QuotaExhausted
from .models import DocumentFacts
from .policy import Outcome, decide


@dataclass
class Item:
    claim: dict
    sha: str = ""
    facts: DocumentFacts | None = None
    failure: str = ""
    doc_eur: float | None = None
    fx_note: str = ""
    foreign: bool = False


def load_claims(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["amount_eur_num"] = float(r["amount_eur"])
    return rows


def _dup_keys(it: Item) -> set[tuple]:
    keys: set[tuple] = set()
    if it.sha:
        keys.add(("sha", it.sha))
    f = it.facts
    if f and f.legible:
        vendor = f.vendor.strip().lower()
        if vendor and f.invoice_number.strip():
            keys.add(("inv", vendor, f.invoice_number.strip().lower()))
        elif vendor and f.document_date:
            keys.add(("vdt", vendor, f.document_date, round(f.total_amount, 2)))
    return keys


def find_duplicates(items: list[Item]) -> dict[str, list[str]]:
    """claim id -> ids of other claims that submitted the same document."""
    by_key: dict[tuple, list[str]] = {}
    for it in items:
        for k in _dup_keys(it):
            by_key.setdefault(k, []).append(it.claim["id"])
    out: dict[str, list[str]] = {}
    for it in items:
        others = {i for k in _dup_keys(it) for i in by_key[k] if i != it.claim["id"]}
        if others:
            out[it.claim["id"]] = sorted(others, key=int)
    return out


def run(data_dir: Path, output: Path, extractor, audit_path: Path | None = None, limit: int | None = None) -> list[tuple[dict, Outcome]]:
    claims = load_claims(data_dir / "claims.csv")
    if limit:
        claims = claims[:limit]
    docs_dir = data_dir / "documents"
    items: list[Item] = []
    quota_out = False

    # 1) AI reads every document
    for n, claim in enumerate(claims, 1):
        it = Item(claim)
        items.append(it)
        pdf_path = docs_dir / claim["document"]
        print(f"[{n}/{len(claims)}] claim {claim['id']} <- {claim['document']}", flush=True)
        if not pdf_path.exists():
            it.failure = f"Document {claim['document']} was not found."
            continue
        pdf = pdf_path.read_bytes()
        it.sha = hashlib.sha256(pdf).hexdigest()
        if quota_out:
            it.failure = "AI service daily quota exhausted; document not analysed."
            continue
        try:
            it.facts = extractor.extract(pdf, claim)
        except QuotaExhausted as e:
            quota_out = True
            it.failure = f"AI service daily quota exhausted ({e})."
            print("  !! daily quota exhausted - remaining documents go to manual review; re-run after the reset")
        except ExtractionError as e:
            it.failure = f"AI processing failed ({e})."
            print(f"  !! {e}")
        except Exception as e:  # never crash the whole batch because of one document
            it.failure = f"Unexpected error while processing ({type(e).__name__}: {e})."
            print(f"  !! {it.failure}")

    # 2) currency conversion
    for it in items:
        f = it.facts
        if f and f.legible:
            it.doc_eur, it.fx_note = fx.to_eur(f.total_amount, f.currency, f.document_date)
            it.foreign = f.currency.strip().upper() not in ("EUR", "")

    # 3) duplicates need the whole batch, then the policy decides
    dups = find_duplicates(items)
    results: list[tuple[dict, Outcome]] = []
    for it in items:
        outcome = decide(
            claim_amount=it.claim["amount_eur_num"], facts=it.facts, doc_eur=it.doc_eur,
            foreign_currency=it.foreign, fx_note=it.fx_note,
            duplicate_of=dups.get(it.claim["id"]), failure=it.failure,
        )
        results.append((it.claim, outcome))

    write_results(output, results)
    if audit_path:
        write_audit(audit_path, items, results, dups)
    return results


def write_results(path: Path, results: list[tuple[dict, Outcome]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "category", "amount_eur", "decision", "reasoning"])
        for claim, o in results:
            w.writerow([claim["id"], o.category, f"{o.amount_eur:.2f}", o.decision, o.reasoning])


def write_audit(path: Path, items: list[Item], results, dups) -> None:
    """Full trace per claim: what the AI saw, what it proposed, what the rules decided."""
    with open(path, "w", encoding="utf-8") as f:
        for it, (_, o) in zip(items, results):
            ai = it.facts.ai_decision if it.facts else None
            f.write(json.dumps({
                "id": it.claim["id"], "document": it.claim["document"], "failure": it.failure or None,
                "facts": it.facts.model_dump() if it.facts else None,
                "duplicate_of": dups.get(it.claim["id"]), "ai_proposed": ai,
                "final": o.decision, "ai_agrees": (ai == o.decision) if ai else None,
            }, ensure_ascii=False) + "\n")
