#!/usr/bin/env python3
"""阶段 5.2/5.4：调用 /ask 跑评测任务集 → SQLite → Jinja2 报告（Markdown + HTML）。

用法（先启动 API 服务）：
    uv run --no-sync python scripts/run_eval.py --label baseline
    uv run --no-sync python scripts/run_eval.py --tasks tasks/ci_eval.jsonl --label ci --min-pass-rate 0.75
    uv run --no-sync python scripts/run_eval.py --ids F01,T06,A01 --label smoke --limit 3
    uv run --no-sync python scripts/run_eval.py --resume --run-id <run_id>
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import ROOT_DIR, settings  # noqa: E402
from eval.reporter import render_run_report  # noqa: E402
from eval.runner import ApiClient, make_run_id, run_eval  # noqa: E402
from eval.store import DEFAULT_DB, EvalStore  # noqa: E402


def _git_commit() -> str | None:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT_DIR), stderr=subprocess.DEVNULL)
        return out.decode().strip()
    except Exception:  # noqa: BLE001
        return None


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default=str(ROOT_DIR / "tasks" / "eval_tasks_v1.jsonl"))
    ap.add_argument("--label", default="baseline")
    ap.add_argument("--run-id", default=None)
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--ids", default="")
    ap.add_argument("--sleep", type=float, default=0.2)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--no-report", action="store_true")
    ap.add_argument("--out-dir", default=str(ROOT_DIR / "reports"))
    ap.add_argument("--notes", default="")
    ap.add_argument("--min-pass-rate", type=float, default=0.0)
    args = ap.parse_args()

    tasks = [json.loads(line) for line in Path(args.tasks).read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.ids:
        wanted = {x.strip().upper() for x in args.ids.split(",") if x.strip()}
        tasks = [t for t in tasks if t["id"].upper() in wanted]
    if args.limit:
        tasks = tasks[: args.limit]
    if not tasks:
        print("no tasks selected")
        return 1

    client = ApiClient(args.base_url)
    try:
        status, health = client.health()
    except Exception as exc:  # noqa: BLE001
        print(f"[run_eval] 无法连接服务 {args.base_url}：{type(exc).__name__}: {exc}")
        return 1
    if status != 200:
        print(f"[run_eval] /health 异常：HTTP {status} {health}")
        return 1
    print(f"[run_eval] health ok: {health}")

    store = EvalStore(args.db)
    run_id = args.run_id or make_run_id(args.label)
    config = {
        "llm_model": settings.llm_model,
        "llm_light_model": settings.llm_light_model,
        "max_repair_rounds": settings.max_repair_rounds,
        "retrieval_mode": settings.retrieval_mode,
        "sql_timeout_ms": settings.sql_timeout_ms,
        "sql_max_rows": settings.sql_max_rows,
    }

    def progress(i, total, rec):
        flag = "OK " if rec["passed"] else "ERR"
        print(
            f"[{i:03d}/{total}] {rec['task_id']} {rec['category']:11s} {flag} "
            f"lat={rec['latency_ms']:.0f}ms cost=¥{rec['cost_cny']:.4f} q={rec['query_count']}  {rec['answer_preview'][:50]}"
        )
        sys.stdout.flush()

    print(f"[run_eval] run_id={run_id} label={args.label} tasks={len(tasks)} base_url={args.base_url} db={args.db}")
    res = run_eval(
        tasks,
        store=store,
        run_id=run_id,
        label=args.label,
        base_url=args.base_url,
        tasks_file=str(Path(args.tasks).name),
        config=config,
        sleep=args.sleep,
        resume=args.resume,
        progress_cb=progress,
    )
    print(f"[run_eval] done={res['done']} skipped={res['skipped']} elapsed={res['elapsed_s']}s")

    summary = None
    if not args.no_report:
        out = render_run_report(store, run_id, out_dir=args.out_dir)
        summary = out["summary"]
        print(f"[run_eval] report -> {out['md']}")
        print(f"[run_eval] report -> {out['html']}")
        print(
            f"[run_eval] overall_pass_rate={summary['overall_pass_rate']:.4f} "
            f"query_acc={summary['query_execution_accuracy']:.4f} "
            f"table_recall={summary['table_recall']:.4f} field_recall={summary['field_recall']:.4f} "
            f"attr_self={summary['attribution_self_check_rate']:.4f} main_factor={summary['main_factor_hit_rate']:.4f} "
            f"edge={summary['edge_pass_rate']:.4f} stress={summary['stress_pass_rate']:.4f}"
        )
        print(f"[run_eval] p95={summary['p95_latency_ms']:.0f}ms avg_cost=¥{summary['avg_cost_cny']:.4f}")
        if args.min_pass_rate and summary["overall_pass_rate"] < args.min_pass_rate:
            print(f"[run_eval] FAIL: overall_pass_rate {summary['overall_pass_rate']:.4f} < {args.min_pass_rate}")
            return 2
    print(f"RUN_ID={run_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
