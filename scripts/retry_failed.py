#!/usr/bin/env python3
"""重跑一次运行中因上游 LLM 网络抖动（LLMError / URLError / HTTP error）失败的题目，覆盖同一 run_id 的结果与轨迹。

用法：
    uv run --no-sync python scripts/retry_failed.py --run-id baseline-v1
    uv run --no-sync python scripts/retry_failed.py --run-id baseline-v1 --ids T07,T10
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import ROOT_DIR  # noqa: E402
from eval.reporter import render_run_report  # noqa: E402
from eval.runner import ApiClient, run_one_task  # noqa: E402
from eval.store import DEFAULT_DB, EvalStore  # noqa: E402


def is_transient_failure(row: dict) -> bool:
    if row["rule_passed"]:
        return False
    resp = row.get("response") or {}
    err = f"{resp.get('error_message') or ''} {(row.get('rule_detail') or {}).get('reason') or ''}"
    if resp.get("error_type") in ("llm_error", "repair_failed"):
        return True
    if row.get("status") in ("exception", "http_error"):
        return True
    return any(k in err for k in ("LLMError", "URLError", "生成查询语句时出错", "timed out", "SSL"))


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--ids", default="", help="可选：只重跑指定 ID（逗号分隔）；默认自动找瞬时失败题")
    ap.add_argument("--max-passes", type=int, default=2)
    ap.add_argument("--sleep", type=float, default=0.5)
    ap.add_argument("--out-dir", default=str(ROOT_DIR / "reports"))
    ap.add_argument("--no-report", action="store_true")
    args = ap.parse_args()

    store = EvalStore(args.db)
    run = store.get_run(args.run_id)
    if run is None:
        print(f"run not found: {args.run_id}")
        return 1
    tasks_file = ROOT_DIR / "tasks" / Path(run["tasks_file"]).name
    tasks = {t["id"]: t for t in (json.loads(line) for line in tasks_file.read_text(encoding="utf-8").splitlines() if line.strip())}
    client = ApiClient(run["base_url"])
    st, health = client.health()
    if st != 200:
        print(f"service unhealthy: {st} {health}")
        return 1

    wanted = {x.strip().upper() for x in args.ids.split(",") if x.strip()} if args.ids else None
    total_retried = 0
    for p in range(1, args.max_passes + 1):
        rows = store.get_results(args.run_id)
        targets = []
        for r in rows:
            if wanted is not None:
                if r["task_id"].upper() in wanted:
                    targets.append(r["task_id"])
            elif is_transient_failure(r):
                targets.append(r["task_id"])
        if not targets:
            break
        print(f"[retry] pass {p}: {len(targets)} tasks -> {targets}")
        for tid in targets:
            task = tasks.get(tid)
            if not task:
                continue
            rec = run_one_task(client, store, args.run_id, task)
            total_retried += 1
            print(f"  [retry] {tid} passed={rec['passed']} status={rec['status']} lat={rec['latency_ms']:.0f}ms cost=¥{rec['cost_cny']:.4f} reason={str(rec.get('reason'))[:80]}")
            sys.stdout.flush()
            time.sleep(args.sleep)
        wanted = None  # 只按指定 ID 跑一轮
    store.update_run_progress(args.run_id, len(store.get_results(args.run_id)))
    print(f"[retry] total retried={total_retried}")
    if not args.no_report:
        out = render_run_report(store, args.run_id, out_dir=args.out_dir)
        print(f"[retry] report -> {out['md']}")
        print(f"[retry] overall_pass_rate={out['summary']['overall_pass_rate']:.4f} query_acc={out['summary']['query_execution_accuracy']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
