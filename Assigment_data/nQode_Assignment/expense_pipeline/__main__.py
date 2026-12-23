"""CLI:  python -m expense_pipeline --data-dir <dir> [--mock] [--limit N]"""
import argparse
import os
import sys
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from . import config as C
from .pipeline import run


def main() -> int:
    ap = argparse.ArgumentParser(description="AI pipeline for expense claims")
    ap.add_argument("--data-dir", default="data", help="folder with claims.csv and documents/ (default: data)")
    ap.add_argument("--output", default="results.csv")
    ap.add_argument("--audit", default="audit.jsonl", help="detailed per-claim trace (AI proposal vs final)")
    ap.add_argument("--model", default=C.MODEL)
    ap.add_argument("--limit", type=int, help="only process the first N claims (for a quick test)")
    ap.add_argument("--mock", action="store_true", help="no AI call: keyword placeholder instead of the model")
    args = ap.parse_args()

    load_dotenv()
    if args.mock:
        from .mock_extractor import MockExtractor
        extractor = MockExtractor()
        print("MOCK MODE: no AI model is used, results are only heuristic.")
    else:
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not key:
            print("Set GEMINI_API_KEY (environment or .env file), or use --mock.", file=sys.stderr)
            return 1
        from .ai_extractor import GeminiExtractor
        extractor = GeminiExtractor(key, model=args.model)
        print(f"Model: {args.model}, max {C.REQUESTS_PER_MINUTE} requests/min")

    results = run(Path(args.data_dir), Path(args.output), extractor, Path(args.audit), args.limit)
    print(f"\nWrote {len(results)} rows to {args.output}")
    print("Decisions:", dict(Counter(o.decision for _, o in results)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
