#!/usr/bin/env python3
"""阶段 5.7：两次运行回归 diff（变好 / 变坏 / 成本变化）→ Markdown + HTML + JSON。

用法：
    uv run --no-sync python scripts/eval_diff.py --run-a <run_id_a> --run-b <run_id_b>
    uv run --no-sync python scripts/eval_diff.py --list          # 查看已有运行
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.diff import diff_runs  # noqa: E402
from eval.reporter import render_diff_report  # noqa: E402
from eval.store import DEFAULT_DB, EvalStore  # noqa: E402


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-a", default=None)
    ap.add_argument("--run-b", default=None)
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--out-dir", default=str(ROOT / "reports"))
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    store = EvalStore(args.db)
    if args.list or not args.run_a or not args.run_b:
        for r in store.list_runs(limit=30):
            print(f"{r['run_id']:34s} label={r['label']:14s} tasks={r['completed_tasks']}/{r['total_tasks']} status={r['status']} created={r['created_at']}")
        if not args.run_a or not args.run_b:
            return 0 if args.list else 1
    diff = diff_runs(store, args.run_a, args.run_b)
    out = render_diff_report(diff, out_dir=args.out_dir)
    json_path = Path(args.out_dir) / f"diff_{diff['run_a']['label']}_vs_{diff['run_b']['label']}.json"
    json_path.write_text(json.dumps(diff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\n===== DIFF: {diff['run_a']['label']} -> {diff['run_b']['label']} =====")
    for m in diff["metrics"]:
        print(f"  {m['name']:22s} {str(m['a_display']):>12s} -> {str(m['b_display']):>12s}  {str(m['delta_display']):>14s}  {m['verdict']}")
    print(f"\n  变好 {len(diff['improved'])} 题: {[t['task_id'] for t in diff['improved']]}")
    print(f"  变坏 {len(diff['regressed'])} 题: {[t['task_id'] for t in diff['regressed']]}")
    print(f"  成本: ¥{diff['cost']['a_total']:.4f} -> ¥{diff['cost']['b_total']:.4f} ({diff['cost']['delta_pct']:+.1f}%) | 单次 ¥{diff['cost']['a_avg']:.4f} -> ¥{diff['cost']['b_avg']:.4f} ({diff['cost']['avg_delta_pct']:+.1f}%)")
    print(f"  P95: {diff['latency']['a_p95']:.0f} -> {diff['latency']['b_p95']:.0f} ms")
    print(f"\n  结论: {diff['conclusion']}")
    print(f"  md  -> {out['md']}")
    print(f"  html-> {out['html']}")
    print(f"  json-> {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
