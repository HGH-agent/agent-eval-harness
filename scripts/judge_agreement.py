#!/usr/bin/env python3
"""阶段 5.5：人工复核后重算判分一致率（读取复核表 human_pass 列），并更新报告。

用法：
    uv run --no-sync python scripts/judge_agreement.py --run-id <run_id> --csv reports/judge_human_sample_<run_id>.csv
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.judge import agreement_from_csv, build_judge_summary  # noqa: E402
from eval.reporter import render_run_report  # noqa: E402
from eval.store import DEFAULT_DB, EvalStore  # noqa: E402


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--out-dir", default=str(ROOT / "reports"))
    args = ap.parse_args()
    store = EvalStore(args.db)
    agreement = agreement_from_csv(args.csv)
    summary = build_judge_summary(store, args.run_id, agreement=agreement)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"judge_summary_{args.run_id}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out = render_run_report(store, args.run_id, out_dir=args.out_dir, judge_summary=summary)
    print(f"[agreement] sample={agreement['sample_size']} agree={agreement['agree']} rate={agreement['agreement_rate']:.4f} score_within_1={agreement['score_within_1_rate']:.4f}")
    print(f"[agreement] report -> {out['md']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
