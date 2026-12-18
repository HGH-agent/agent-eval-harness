#!/usr/bin/env python3
"""阶段 5.7：稳定性评测 —— 同一批输入重复跑 N 次（默认 5 次），计算通过率 / 延迟 / 成本 / 查询次数的方差与变异系数。

用法（先启动 API 服务）：
    uv run --no-sync python scripts/eval_stability.py
    uv run --no-sync python scripts/eval_stability.py --ids F19,T06,A01,A06,X01 --repeat 5
"""
import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import ROOT_DIR  # noqa: E402
from eval.runner import ApiClient, make_run_id, run_eval  # noqa: E402
from eval.store import DEFAULT_DB, EvalStore  # noqa: E402


def _mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def _stdev(xs):
    return statistics.stdev(xs) if len(xs) > 1 else 0.0


def _cv(mean_v, std_v):
    return round(std_v / mean_v * 100, 2) if mean_v else 0.0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default=str(ROOT_DIR / "tasks" / "eval_tasks_v1.jsonl"))
    ap.add_argument("--ids", default="F19,T06,A01,A06,X01")
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--out-dir", default=str(ROOT_DIR / "reports"))
    ap.add_argument("--sleep", type=float, default=0.3)
    args = ap.parse_args()

    all_tasks = [json.loads(line) for line in Path(args.tasks).read_text(encoding="utf-8").splitlines() if line.strip()]
    wanted = {x.strip().upper() for x in args.ids.split(",") if x.strip()}
    tasks = [t for t in all_tasks if t["id"].upper() in wanted]
    if not tasks:
        print("no tasks matched --ids")
        return 1
    client = ApiClient(args.base_url)
    try:
        st, health = client.health()
    except Exception as exc:  # noqa: BLE001
        print(f"服务不可用：{type(exc).__name__}: {exc}")
        return 1
    if st != 200:
        print(f"/health 异常：{st} {health}")
        return 1

    store = EvalStore(args.db)
    run_ids = []
    for r in range(1, args.repeat + 1):
        run_id = make_run_id(f"stability-r{r}")
        run_ids.append(run_id)
        print(f"\n[stability] repeat {r}/{args.repeat} run_id={run_id} tasks={[t['id'] for t in tasks]}")
        res = run_eval(
            tasks,
            store=store,
            run_id=run_id,
            label=f"stability-r{r}",
            base_url=args.base_url,
            tasks_file=Path(args.tasks).name,
            config={"repeat": r, "ids": [t["id"] for t in tasks]},
            sleep=args.sleep,
            progress_cb=lambda i, total, rec: print(f"  [{i}/{total}] {rec['task_id']} {'OK' if rec['passed'] else 'ERR'} lat={rec['latency_ms']:.0f}ms cost=¥{rec['cost_cny']:.4f} q={rec['query_count']}"),
        )
        print(f"  elapsed={res['elapsed_s']}s")

    # 汇总每个 repeat 与每个 task 的统计
    per_repeat = []
    per_task: dict[str, dict] = {t["id"]: {"task_id": t["id"], "question": t["question"], "category": t["category"], "passes": [], "latencies": [], "costs": [], "queries": []} for t in tasks}
    for run_id in run_ids:
        rows = store.get_results(run_id)
        lat = [float(r["latency_ms"] or 0) for r in rows]
        cost = [float(r["cost_cny"] or 0) for r in rows]
        passed = [1 if r["rule_passed"] else 0 for r in rows]
        per_repeat.append({"run_id": run_id, "pass_rate": round(_mean(passed), 4), "avg_latency_ms": round(_mean(lat), 1), "avg_cost_cny": round(_mean(cost), 6), "total_cost_cny": round(sum(cost), 4)})
        for r in rows:
            pt = per_task[r["task_id"]]
            pt["passes"].append(1 if r["rule_passed"] else 0)
            pt["latencies"].append(float(r["latency_ms"] or 0))
            pt["costs"].append(float(r["cost_cny"] or 0))
            pt["queries"].append(int(r["query_count"] or 0))

    task_stats = []
    for tid, d in per_task.items():
        lat_m, lat_s = _mean(d["latencies"]), _stdev(d["latencies"])
        cost_m, cost_s = _mean(d["costs"]), _stdev(d["costs"])
        task_stats.append(
            {
                "task_id": tid,
                "category": d["category"],
                "question": d["question"],
                "pass_rate": round(_mean(d["passes"]), 4),
                "pass_variance": round(_stdev(d["passes"]), 4),
                "latency_mean_ms": round(lat_m, 1),
                "latency_std_ms": round(lat_s, 1),
                "latency_cv_pct": _cv(lat_m, lat_s),
                "cost_mean_cny": round(cost_m, 6),
                "cost_std_cny": round(cost_s, 6),
                "cost_cv_pct": _cv(cost_m, cost_s),
                "query_mean": round(_mean(d["queries"]), 2),
                "query_std": round(_stdev(d["queries"]), 2),
            }
        )
    lat_means = [x["avg_latency_ms"] for x in per_repeat]
    cost_means = [x["avg_cost_cny"] for x in per_repeat]
    pass_rates = [x["pass_rate"] for x in per_repeat]
    summary = {
        "label": "stability",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "repeat": args.repeat,
        "task_ids": [t["id"] for t in tasks],
        "run_ids": run_ids,
        "pass_rate_mean": round(_mean(pass_rates), 4),
        "pass_rate_std": round(_stdev(pass_rates), 4),
        "avg_latency_mean_ms": round(_mean(lat_means), 1),
        "avg_latency_std_ms": round(_stdev(lat_means), 1),
        "avg_latency_cv_pct": _cv(_mean(lat_means), _stdev(lat_means)),
        "avg_cost_mean_cny": round(_mean(cost_means), 6),
        "avg_cost_std_cny": round(_stdev(cost_means), 6),
        "avg_cost_cv_pct": _cv(_mean(cost_means), _stdev(cost_means)),
        "per_repeat": per_repeat,
        "per_task": task_stats,
    }
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "stability_report.json"
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Markdown 报告
    L = []
    L.append("# 稳定性评测报告（同输入重复 {} 次）".format(args.repeat))
    L.append("")
    L.append(f"> 生成时间：{summary['generated_at']} · 任务：{', '.join(summary['task_ids'])} · 运行：{', '.join(run_ids)}")
    L.append("")
    L.append("## 一、整体稳定性")
    L.append("")
    L.append("| 指标 | 均值 | 标准差 | 变异系数 CV |")
    L.append("| --- | ---: | ---: | ---: |")
    L.append(f"| 通过率 | {summary['pass_rate_mean'] * 100:.2f}% | {summary['pass_rate_std'] * 100:.2f} pp | - |")
    L.append(f"| 单次平均延迟（ms） | {summary['avg_latency_mean_ms']:.1f} | {summary['avg_latency_std_ms']:.1f} | {summary['avg_latency_cv_pct']:.2f}% |")
    L.append(f"| 单次平均成本（元） | ¥{summary['avg_cost_mean_cny']:.4f} | ¥{summary['avg_cost_std_cny']:.4f} | {summary['avg_cost_cv_pct']:.2f}% |")
    L.append("")
    L.append("## 二、每次运行")
    L.append("")
    L.append("| 轮次 | run_id | 通过率 | 平均延迟(ms) | 平均成本(元) | 总成本(元) |")
    L.append("| ---: | --- | ---: | ---: | ---: | ---: |")
    for i, r in enumerate(per_repeat, 1):
        L.append(f"| {i} | `{r['run_id']}` | {r['pass_rate'] * 100:.2f}% | {r['avg_latency_ms']:.0f} | ¥{r['avg_cost_cny']:.4f} | ¥{r['total_cost_cny']:.4f} |")
    L.append("")
    L.append("## 三、逐题稳定性")
    L.append("")
    L.append("| ID | 类别 | 问题 | 通过率 | 延迟均值(ms) | 延迟标准差 | 延迟CV | 成本均值(元) | 成本标准差 | 成本CV | 查询次数(均值±标准差) |")
    L.append("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
    for t in task_stats:
        L.append(
            f"| {t['task_id']} | {t['category']} | {t['question'][:34]} | {t['pass_rate'] * 100:.0f}% | {t['latency_mean_ms']:.0f} | {t['latency_std_ms']:.0f} | "
            f"{t['latency_cv_pct']:.1f}% | {t['cost_mean_cny']:.4f} | {t['cost_std_cny']:.4f} | {t['cost_cv_pct']:.1f}% | {t['query_mean']:.2f} ± {t['query_std']:.2f} |"
        )
    L.append("")
    L.append("> 说明：稳定性评测对同一批代表性输入重复调用 `/ask` N 次，统计通过率方差、延迟与成本的均值/标准差/变异系数（CV = 标准差 ÷ 均值）。")
    L.append("")
    md_path = out_dir / "stability_report.md"
    md_path.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"\n===== STABILITY ({args.repeat} repeats, {len(tasks)} tasks) =====")
    print(f"  pass_rate mean={summary['pass_rate_mean']} std={summary['pass_rate_std']}")
    print(f"  latency mean={summary['avg_latency_mean_ms']}ms std={summary['avg_latency_std_ms']}ms CV={summary['avg_latency_cv_pct']}%")
    print(f"  cost mean=¥{summary['avg_cost_mean_cny']} std=¥{summary['avg_cost_std_cny']} CV={summary['avg_cost_cv_pct']}%")
    print(f"  report -> {md_path}")
    print(f"  json   -> {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
