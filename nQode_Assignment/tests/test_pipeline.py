"""End-to-end and resilience tests with fake AI clients (no network)."""
import csv
from pathlib import Path

import pytest
from google.genai import errors

from expense_pipeline import ai_extractor as ax
from expense_pipeline.mock_extractor import MockExtractor
from expense_pipeline.pipeline import run

SAMPLE = Path(__file__).parent / "data"


def test_end_to_end_with_mock(tmp_path):
    out = tmp_path / "results.csv"
    run(SAMPLE, out, MockExtractor(), tmp_path / "audit.jsonl")
    rows = {r["id"]: r for r in csv.DictReader(open(out, encoding="utf-8"))}
    assert list(rows[next(iter(rows))].keys()) == ["id", "category", "amount_eur", "decision", "reasoning"]
    assert rows["38"]["decision"] == "APPROVED" and rows["38"]["amount_eur"] == "12.00"
    assert rows["99"]["decision"] == "MANUAL_REVIEW"          # PDF missing -> no crash, human review


def test_duplicates_detected_by_file_content(tmp_path):
    data = tmp_path / "d"
    (data / "documents").mkdir(parents=True)
    pdf = (SAMPLE / "documents" / "document_156.pdf").read_bytes()
    (data / "documents" / "a.pdf").write_bytes(pdf)
    (data / "documents" / "b.pdf").write_bytes(pdf)
    (data / "claims.csv").write_text(
        "id,employee,submitted_date,amount_eur,description,document\n"
        "1,A,2026-12-04,12.00,License,a.pdf\n2,A,2026-12-05,12.00,License,b.pdf\n")
    run(data, tmp_path / "r.csv", MockExtractor())
    rows = list(csv.DictReader(open(tmp_path / "r.csv")))
    assert [r["decision"] for r in rows] == ["MANUAL_REVIEW", "MANUAL_REVIEW"]


class FakeModels:
    def __init__(self, failures):
        self.failures, self.calls = list(failures), 0

    def generate_content(self, **kw):
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        raise AssertionError("success path is not part of this test")


def _extractor(tmp_path, failures, monkeypatch):
    monkeypatch.setattr(ax.time, "sleep", lambda s: None)
    ex = ax.GeminiExtractor.__new__(ax.GeminiExtractor)
    ex.model, ex.limiter = "m", ax.RateLimiter(10_000)
    ex.cache_dir = tmp_path
    ex.client = type("C", (), {"models": FakeModels(failures)})()
    return ex


CLAIM = {"id": "1", "employee": "A", "submitted_date": "d", "amount_eur": "1", "description": "x"}


def test_retries_temporary_errors_then_gives_up(tmp_path, monkeypatch):
    errs = [errors.APIError(503, {"error": {"message": "busy", "status": "UNAVAILABLE"}})] * 10
    ex = _extractor(tmp_path, errs, monkeypatch)
    with pytest.raises(ax.ExtractionError):
        ex.extract(b"%PDF", CLAIM)
    assert ex.client.models.calls == ax.C.MAX_RETRIES


def test_daily_quota_is_not_retried(tmp_path, monkeypatch):
    err = errors.APIError(429, {"error": {"message": "Quota exceeded for metric ... PerDay", "status": "RESOURCE_EXHAUSTED"}})
    ex = _extractor(tmp_path, [err], monkeypatch)
    with pytest.raises(ax.QuotaExhausted):
        ex.extract(b"%PDF", CLAIM)
    assert ex.client.models.calls == 1


def test_bad_request_is_not_retried(tmp_path, monkeypatch):
    err = errors.APIError(400, {"error": {"message": "API key not valid", "status": "INVALID_ARGUMENT"}})
    ex = _extractor(tmp_path, [err], monkeypatch)
    with pytest.raises(ax.ExtractionError):
        ex.extract(b"%PDF", CLAIM)
    assert ex.client.models.calls == 1
