"""Regression helper: python -m expense_pipeline.compare expected.csv new.csv

Prints every claim whose category or decision differs and a summary accuracy.
"""
import csv
import sys


def _load(p):
    with open(p, newline="", encoding="utf-8-sig") as f:
        return {r["id"]: r for r in csv.DictReader(f)}


def main(a: str, b: str) -> int:
    exp, new = _load(a), _load(b)
    diffs = 0
    for i, e in exp.items():
        n = new.get(i)
        if not n:
            print(f"claim {i}: missing in {b}")
            diffs += 1
            continue
        for col in ("category", "decision", "amount_eur"):
            if e[col] != n[col]:
                print(f"claim {i}: {col}: {e[col]} -> {n[col]}")
                diffs += 1
    print(f"{diffs} difference(s) over {len(exp)} claims")
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
