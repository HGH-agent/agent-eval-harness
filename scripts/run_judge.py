#!/usr/bin/env python3
"""阶段 5.5：对一次运行做模型判分（归因结论 + 建议质量 rubric），生成人工抽检 20% 复核表并计算一致率。

用法：
    uv run --no-sync python scripts/run_judge.py --run-id <run_id>
    uv run --no-sync python scripts/run_judge.py --run-id <run_id> --ids A01,A06,A11,A16,A21   # 只判部分题
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.judge import build_judge_summary, judge_run, make_human_sample  # noqa: E402
from eval.reporter import render_run_report  # noqa: E402
from eval.store import DEFAULT_DB, EvalStore  # noqa: E402


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--ids", default="")
    ap.add_argument("--out-dir", default=str(ROOT / "reports"))
    ap.add_argument("--no-rerender", action="store_true")
    args = ap.parse_args()

    store = EvalStore(args.db)
    run = store.get_run(args.run_id)
    if run is None:
        print(f"run not found: {args.run_id}")
        return 1
    ids = [x.strip().upper() for x in args.ids.split(",") if x.strip()] or None

    def progress(i, total, tid, res):
        print(
            f"[judge {i}/{total}] {tid} attribution={res['attribution']['overall_score']} "
            f"pass={res['attribution']['passed']} | advice={res['advice']['overall_score']} pass={res['advice']['passed']}"
        )
        sys.stdout.flush()

    print(f"[judge] run_id={args.run_id} label={run['label']}")
    res = judge_run(store, args.run_id, task_ids=ids, progress_cb=progress)
    print(f"[judge] judged_tasks={res['judged_tasks']} failed={len(res['failed'])}")
    for f in res["failed"]:
        print("  failed:", f)

    agreement = make_human_sample(store, args.run_id, out_dir=args.out_dir)
    summary = build_judge_summary(store, args.run_id, agreement=agreement)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / f"judge_summary_{args.run_id}.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[judge] summary -> {summary_path}")
    print(
        f"[judge] total={summary.get('total')} avg_overall={summary.get('avg_overall')} pass_rate={summary.get('pass_rate')} "
        f"agreement={agreement.get('agree')}/{agreement.get('sample_size')} ({agreement.get('agreement_rate')})"
    )
    if agreement:
        print(f"[judge] human sample csv -> {agreement.get('csv_path')}")
    if not args.no_rerender:
        out = render_run_report(store, args.run_id, out_dir=args.out_dir, judge_summary=summary)
        print(f"[judge] report re-rendered -> {out['md']}")
        print(f"[judge] report re-rendered -> {out['html']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
