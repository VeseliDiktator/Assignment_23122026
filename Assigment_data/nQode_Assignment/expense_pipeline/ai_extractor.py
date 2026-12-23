"""Gemini client: rate limiting, retries, caching, structured output."""
import hashlib
import json
import random
import re
import time
from pathlib import Path

from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from . import config as C
from .models import DocumentFacts
from .prompt import SYSTEM_PROMPT, build_user_prompt


class ExtractionError(Exception):
    """The AI could not process this document (after retries)."""


class QuotaExhausted(ExtractionError):
    """Daily quota is used up; retrying today is pointless."""


class RateLimiter:
    """Keeps at least 60/rpm seconds between requests."""

    def __init__(self, rpm: int):
        self.interval = 60.0 / max(rpm, 1)
        self._last = 0.0

    def wait(self) -> None:
        gap = time.monotonic() - self._last
        if gap < self.interval:
            time.sleep(self.interval - gap)
        self._last = time.monotonic()


class GeminiExtractor:
    name = "gemini"

    def __init__(self, api_key: str, model: str = C.MODEL, rpm: int = C.REQUESTS_PER_MINUTE,
                 cache_dir: str | Path = ".cache"):
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta"))
        self.model = model
        self.limiter = RateLimiter(rpm)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)

    # -- cache: re-running never spends quota on documents that were already analysed
    def _cache_path(self, pdf: bytes, claim: dict) -> Path:
        h = hashlib.sha256()
        for part in (pdf, SYSTEM_PROMPT.encode(), build_user_prompt(claim).encode(),
                     self.model.encode(), C.PROMPT_VERSION.encode()):
            h.update(hashlib.sha256(part).digest())
        return self.cache_dir / f"{h.hexdigest()[:32]}.json"

    def extract(self, pdf: bytes, claim: dict) -> DocumentFacts:
        path = self._cache_path(pdf, claim)
        if path.exists():
            try:
                return DocumentFacts.model_validate_json(path.read_text(encoding="utf-8"))
            except ValidationError:
                path.unlink(missing_ok=True)

        contents = [types.Part.from_bytes(data=pdf, mime_type="application/pdf"), build_user_prompt(claim)]
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=DocumentFacts,
            temperature=0,
        )
        last = "unknown error"
        for attempt in range(1, C.MAX_RETRIES + 1):
            self.limiter.wait()
            delay = min(60.0, 5.0 * 2 ** (attempt - 1)) + random.uniform(0, 1.5)
            try:
                resp = self.client.models.generate_content(model=self.model, contents=contents, config=config)
                facts = resp.parsed if isinstance(resp.parsed, DocumentFacts) \
                    else DocumentFacts.model_validate_json(resp.text or "")
                path.write_text(facts.model_dump_json(indent=1), encoding="utf-8")
                return facts
            except errors.APIError as e:
                last = f"API error {e.code}: {e.message}"
                if e.code not in C.RETRYABLE_HTTP:
                    raise ExtractionError(last) from e          # bad key, bad request...: not temporary
                if e.code == 429 and re.search(r"per\s*day", str(e), re.I):
                    raise QuotaExhausted(last) from e
                m = re.search(r"retry\w*\D{0,12}(\d+(?:\.\d+)?)s", str(e), re.I)
                if m:
                    delay = max(delay, float(m.group(1)) + 1)
            except (ValidationError, ValueError) as e:
                last = f"invalid model output: {e}"
                delay = 2.0
            except Exception as e:  # connection reset, timeout, DNS... (HTTP library differs between SDK versions)
                last = f"network error: {type(e).__name__}: {e}"
            print(f"    retry {attempt}/{C.MAX_RETRIES} in {delay:.0f}s ({last[:120]})", flush=True)
            time.sleep(delay)
        raise ExtractionError(f"gave up after {C.MAX_RETRIES} attempts: {last}")
