"""阶段 6.1：多轮迭代汇总报告。

把多次运行的核心指标并排展示，并对相邻两次运行调用 diff_runs 给出变好/变坏题目与结论。

用法：
    uv run --no-sync python scripts/iteration_report.py \
        --runs baseline-v1,improved-v2,improved-v3 \
        --changes "基线|规则9 numeric 转换 + 规则10 趋势列精简 + 词典同义词|规则10 列规格修正 + 规则11 阈值计数列 + T24 标准月份格式统一" \
        --out reports/iteration_rounds.md
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.diff import diff_runs  # noqa: E402
from eval.metrics import summarize_run  # noqa: E402
from eval.store import EvalStore  # noqa: E402

METRICS = [
    ("overall_pass_rate", "总体通过率", "pct"),
    ("query_execution_accuracy", "查询执行准确率（严格）", "pct"),
    ("query_execution_accuracy_relaxed", "查询执行准确率（宽松）", "pct"),
    ("numeric_answer_accuracy", "数值相等准确率", "pct"),
    ("table_recall", "表召回率", "pct"),
    ("field_recall", "字段召回率", "pct"),
    ("attribution_self_check_rate", "归因自洽率", "pct"),
    ("main_factor_hit_rate", "主因素命中率", "pct"),
    ("edge_pass_rate", "边界恶意通过率", "pct"),
    ("stress_pass_rate", "压力用例通过率", "pct"),
    ("avg_query_count", "平均查询次数", "num2"),
    ("p95_latency_ms", "P95 延迟 (ms)", "ms"),
    ("avg_latency_ms", "平均延迟 (ms)", "ms"),
    ("avg_cost_cny", "单次成本 (¥)", "cny"),
    ("total_cost_cny", "总成本 (¥)", "cny4"),
    ("avg_llm_calls", "平均 LLM 调用次数", "num2"),
    ("exceptions", "异常数", "int"),
]


def _fmt(value, kind: str) -> str:
    if value is None:
        return "N/A"
    if kind == "pct":
        return f"{float(value) * 100:.2f}%"
    if kind == "num2":
        return f"{float(value):.2f}"
    if kind == "ms":
        return f"{float(value):,.0f}"
    if kind == "cny":
        return f"¥{float(value):.4f}"
    if kind == "cny4":
        return f"¥{float(value):.4f}"
    if kind == "int":
        return f"{int(value)}"
    return str(value)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True, help="逗号分隔的 run_id，按时间顺序（第一个是基线）")
    ap.add_argument("--changes", default="", help="与 runs 对齐的改动说明，用 | 分隔")
    ap.add_argument("--db", default=None)
    ap.add_argument("--out", default="reports/iteration_rounds.md")
    args = ap.parse_args()

    store = EvalStore(args.db) if args.db else EvalStore()
    runs = [r.strip() for r in args.runs.split(",") if r.strip()]
    changes = [c.strip() for c in args.changes.split("|")] if args.changes else []
    summaries = [summarize_run(store, rid) for rid in runs]

    lines: list[str] = []
    lines.append("# 阶段 6.1 迭代轮次汇总")
    lines.append("")
    lines.append(f"共 {len(runs)} 次运行：" + " → ".join(f"`{rid}`" for rid in runs))
    lines.append("")

    # 改动说明
    lines.append("## 每轮改动")
    lines.append("")
    lines.append("| 轮次 | 运行 ID | 改动 |")
    lines.append("| --- | --- | --- |")
    for i, rid in enumerate(runs):
        desc = changes[i] if i < len(changes) else ""
        lines.append(f"| {i} | `{rid}` | {desc or '—'} |")
    lines.append("")

    # 指标对比表
    lines.append("## 指标对比")
    lines.append("")
    header = "| 指标 | " + " | ".join(f"`{rid}`" for rid in runs) + " | 首末变化 |"
    lines.append(header)
    lines.append("| --- | " + " | ".join(["---:"] * len(runs)) + " | ---: |")
    for key, name, kind in METRICS:
        vals = [s.get(key) for s in summaries]
        cells = [_fmt(v, kind) for v in vals]
        first, last = vals[0], vals[-1]
        if first is None or last is None:
            delta = "N/A"
        elif kind == "pct":
            delta = f"{(float(last) - float(first)) * 100:+.2f} pp"
        elif kind == "cny":
            delta = f"{float(last) - float(first):+.4f} 元"
        elif kind == "cny4":
            delta = f"{float(last) - float(first):+.4f} 元"
        elif kind == "int":
            delta = f"{int(last) - int(first):+d}"
        elif kind == "ms":
            delta = f"{float(last) - float(first):+,.0f} ms"
        else:
            delta = f"{float(last) - float(first):+.2f}"
        lines.append(f"| {name} | " + " | ".join(cells) + f" | {delta} |")
    lines.append("")

    # 分类别通过率
    lines.append("## 分类别通过率")
    lines.append("")
    lines.append("| 类别 | " + " | ".join(f"`{rid}`" for rid in runs) + " |")
    lines.append("| --- | " + " | ".join(["---:"] * len(runs)) + " |")
    for cat in ("fact", "trend", "attribution", "edge", "stress"):
        cells = []
        for s in summaries:
            c = (s.get("by_category") or {}).get(cat)
            cells.append(f"{c['passed']}/{c['count']} ({c['pass_rate'] * 100:.1f}%)" if c else "—")
        lines.append(f"| {cat} | " + " | ".join(cells) + " |")
    lines.append("")

    # 相邻轮次 diff
    lines.append("## 相邻轮次 diff 结论")
    lines.append("")
    for i in range(1, len(runs)):
        a, b = runs[i - 1], runs[i]
        d = diff_runs(store, a, b)
        lines.append(f"### 第 {i} 轮：`{a}` → `{b}`")
        lines.append("")
        lines.append(f"- 变好 {len(d['improved'])} 题：{', '.join(x['task_id'] for x in d['improved']) or '无'}")
        lines.append(f"- 变坏 {len(d['regressed'])} 题：{', '.join(x['task_id'] for x in d['regressed']) or '无'}")
        lines.append(f"- 成本：¥{d['cost']['a_total']:.4f} → ¥{d['cost']['b_total']:.4f}（{d['cost']['delta_pct']:+.1f}%）；单次 ¥{d['cost']['a_avg']:.4f} → ¥{d['cost']['b_avg']:.4f}")
        lines.append(f"- P95 延迟：{d['latency']['a_p95']:,.0f} → {d['latency']['b_p95']:,.0f} ms")
        if d.get("regressed"):
            lines.append("")
            lines.append("变坏题目明细：")
            lines.append("")
            lines.append("| 题号 | 类别 | 问题 | 变坏原因 |")
            lines.append("| --- | --- | --- | --- |")
            for x in d["regressed"]:
                q = (x.get("question") or "").replace("|", "\\|")
                lines.append(f"| {x['task_id']} | {x['category']} | {q} | {x.get('b_reason') or ''} |")
        lines.append("")

    # 各轮失败题
    lines.append("## 各轮未通过题目")
    lines.append("")
    for rid, s in zip(runs, summaries):
        failed = s.get("failed_tasks") or []
        if not failed:
            lines.append(f"- `{rid}`：无失败题")
            continue
        parts = [f"{f['task_id']}（{f.get('reason') or '失败'}）" for f in failed]
        lines.append(f"- `{rid}`（{len(failed)} 题）：" + "；".join(parts))
    lines.append("")

    out_path = ROOT / args.out if not Path(args.out).is_absolute() else Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[iteration_report] written -> {out_path}")


if __name__ == "__main__":
    main()
