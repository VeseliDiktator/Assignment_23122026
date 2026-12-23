"""Currency conversion to EUR (ECB reference rates via the free frankfurter API, static fallback)."""
import json
import urllib.request

# Rough fallback rates used only if the API is unreachable. Marked in the reasoning.
FALLBACK = {"USD": 0.85, "GBP": 1.15, "CHF": 1.07, "RSD": 0.0085, "CZK": 0.041,
            "HUF": 0.0026, "PLN": 0.235, "SEK": 0.092, "DKK": 0.134, "NOK": 0.085,
            "RON": 0.20, "BAM": 0.5113, "HRK": 0.1328}
_cache: dict[tuple[str, str], tuple[float, str]] = {}


def to_eur(amount: float, currency: str, date: str = "") -> tuple[float | None, str]:
    """Return (amount in EUR or None, note for the reasoning)."""
    cur = (currency or "").strip().upper()
    if cur in ("EUR", "€", ""):
        return amount, ""
    key = (cur, date)
    if key not in _cache:
        rate, source = None, ""
        try:
            day = date if date else "latest"
            url = f"https://api.frankfurter.dev/v1/{day}?base={cur}&symbols=EUR"
            with urllib.request.urlopen(url, timeout=8) as r:
                rate = json.load(r)["rates"]["EUR"]
            source = f"ECB rate {rate:.4f}"
        except Exception:
            if cur in FALLBACK:
                rate, source = FALLBACK[cur], f"approximate fallback rate {FALLBACK[cur]}"
        _cache[key] = (rate, source) if rate else (None, "")
    rate, source = _cache[key]
    if rate is None:
        return None, ""
    return amount * rate, f", {amount:.2f} {cur} converted with {source}"
