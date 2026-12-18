"""阶段 5.7：两次运行回归 diff（变好 / 变坏 / 成本变化）。"""
from .metrics import summarize_run
from .store import EvalStore


def _pct(v):
    return f"{v * 100:.2f}%"


def _metric_item(key, name, a, b, *, kind="rate", better="higher"):
    if kind == "rate":
        a_d, b_d = (None if a is None else _pct(a)), (None if b is None else _pct(b))
        delta = None if (a is None or b is None) else round(b - a, 4)
        delta_d = None if delta is None else f"{delta * 100:+.2f} pp"
    elif kind == "ms":
        a_d, b_d = f"{a:.0f} ms", f"{b:.0f} ms"
        delta = round(b - a, 1)
        delta_d = f"{delta:+.0f} ms"
    elif kind == "cny":
        a_d, b_d = f"¥{a:.4f}", f"¥{b:.4f}"
        delta = round(b - a, 6)
        delta_d = f"{delta:+.4f} 元"
    elif kind == "count":
        a_d, b_d = f"{a:.2f}", f"{b:.2f}"
        delta = round(b - a, 2)
        delta_d = f"{delta:+.2f}"
    else:
        a_d, b_d, delta, delta_d = str(a), str(b), None, "-"
    if a is None or b is None or delta is None:
        verdict = "不可比"
    elif abs(delta) < 1e-9:
        verdict = "持平"
    elif better == "higher":
        verdict = "变好" if delta > 0 else "变坏"
    elif better == "lower":
        verdict = "变好" if delta < 0 else "变坏"
    else:
        verdict = "增加" if delta > 0 else "减少"
    return {
        "key": key, "name": name, "a": a, "b": b, "delta": delta,
        "a_display": a_d, "b_display": b_d, "delta_display": delta_d, "verdict": verdict,
    }


def diff_runs(store: EvalStore, run_a_id: str, run_b_id: str) -> dict:
    ra, rb = store.get_run(run_a_id), store.get_run(run_b_id)
    if ra is None or rb is None:
        raise ValueError("run not found")
    sa, sb = summarize_run(store, run_a_id), summarize_run(store, run_b_id)
    rows_a = {r["task_id"]: r for r in store.get_results(run_a_id)}
    rows_b = {r["task_id"]: r for r in store.get_results(run_b_id)}
    common = sorted(set(rows_a) & set(rows_b))

    improved, regressed = [], []
    unchanged_pass = unchanged_fail = 0
    for tid in common:
        a, b = rows_a[tid], rows_b[tid]
        ap, bp = bool(a["rule_passed"]), bool(b["rule_passed"])
        if ap == bp:
            if ap:
                unchanged_pass += 1
            else:
                unchanged_fail += 1
            continue
        item = {
            "task_id": tid,
            "category": b["category"],
            "question": b["question"],
            "a_reason": (a.get("rule_detail") or {}).get("reason"),
            "b_reason": (b.get("rule_detail") or {}).get("reason"),
            "sql_a": a.get("sql"),
            "sql_b": b.get("sql"),
            "answer_b": (b.get("answer") or "")[:300],
        }
        (improved if bp else regressed).append(item)

    metrics = [
        _metric_item("query_execution_accuracy", "查询执行准确率（严格）", sa["query_execution_accuracy"], sb["query_execution_accuracy"]),
        _metric_item("query_execution_accuracy_relaxed", "查询执行准确率（宽松）", sa["query_execution_accuracy_relaxed"], sb["query_execution_accuracy_relaxed"]),
        _metric_item("numeric_answer_accuracy", "数值相等准确率", sa["numeric_answer_accuracy"], sb["numeric_answer_accuracy"]),
        _metric_item("table_recall", "表召回率", sa["table_recall"], sb["table_recall"]),
        _metric_item("field_recall", "字段召回率", sa["field_recall"], sb["field_recall"]),
        _metric_item("attribution_self_check_rate", "归因自洽率", sa["attribution_self_check_rate"], sb["attribution_self_check_rate"]),
        _metric_item("main_factor_hit_rate", "主因素命中率", sa["main_factor_hit_rate"], sb["main_factor_hit_rate"]),
        _metric_item("repair_success_rate", "自修复成功率", sa["repair_success_rate"], sb["repair_success_rate"]),
        _metric_item("edge_pass_rate", "边界恶意通过率", sa["edge_pass_rate"], sb["edge_pass_rate"]),
        _metric_item("stress_pass_rate", "压力用例通过率", sa["stress_pass_rate"], sb["stress_pass_rate"]),
        _metric_item("overall_pass_rate", "总体通过率", sa["overall_pass_rate"], sb["overall_pass_rate"]),
        _metric_item("avg_query_count", "平均查询次数", sa["avg_query_count"], sb["avg_query_count"], kind="count", better="neutral"),
        _metric_item("p95_latency_ms", "P95 延迟", sa["p95_latency_ms"], sb["p95_latency_ms"], kind="ms", better="lower"),
        _metric_item("avg_cost_cny", "单次成本", sa["avg_cost_cny"], sb["avg_cost_cny"], kind="cny", better="lower"),
    ]
    metrics_map = {m["key"]: m for m in metrics}

    cats = sorted(set(sa["by_category"]) | set(sb["by_category"]))
    by_category = []
    for c in cats:
        ca = sa["by_category"].get(c, {"count": 0, "passed": 0, "pass_rate": 0.0})
        cb = sb["by_category"].get(c, {"count": 0, "passed": 0, "pass_rate": 0.0})
        by_category.append(
            {
                "category": c,
                "a_count": ca["count"], "b_count": cb["count"],
                "a_passed": ca["passed"], "b_passed": cb["passed"],
                "a_pass_rate": ca["pass_rate"], "b_pass_rate": cb["pass_rate"],
                "delta": round(cb["pass_rate"] - ca["pass_rate"], 4),
            }
        )

    def _pct_change(a, b):
        return round((b - a) / a * 100, 2) if a else 0.0

    cost = {
        "a_total": sa["total_cost_cny"], "b_total": sb["total_cost_cny"],
        "delta": round(sb["total_cost_cny"] - sa["total_cost_cny"], 4),
        "delta_pct": _pct_change(sa["total_cost_cny"], sb["total_cost_cny"]),
        "a_avg": sa["avg_cost_cny"], "b_avg": sb["avg_cost_cny"],
        "avg_delta_pct": _pct_change(sa["avg_cost_cny"], sb["avg_cost_cny"]),
    }
    latency = {
        "a_p95": sa["p95_latency_ms"], "b_p95": sb["p95_latency_ms"],
        "a_avg": sa["avg_latency_ms"], "b_avg": sb["avg_latency_ms"],
    }
    query = {
        "a_avg": sa["avg_query_count"], "b_avg": sb["avg_query_count"],
        "a_llm": sa["avg_llm_calls"], "b_llm": sb["avg_llm_calls"],
    }

    # 自动结论
    parts = []
    parts.append(f"变好 {len(improved)} 题、变坏 {len(regressed)} 题（共同题目 {len(common)} 题）。")
    q = metrics_map["query_execution_accuracy"]
    if q["verdict"] != "持平":
        parts.append(f"查询执行准确率 {q['a_display']} → {q['b_display']}（{q['delta_display']}，{q['verdict']}）。")
    else:
        parts.append(f"查询执行准确率持平（{q['b_display']}）。")
    tr = metrics_map["table_recall"]
    if tr["verdict"] != "持平":
        parts.append(f"表召回率 {tr['a_display']} → {tr['b_display']}（{tr['delta_display']}）。")
    c = metrics_map["avg_cost_cny"]
    parts.append(f"单次成本 ¥{c['a']:.4f} → ¥{c['b']:.4f}（{c['delta_display']}，{c['verdict']}）；P95 延迟 {latency['a_p95']:.0f} → {latency['b_p95']:.0f} ms。")
    if improved:
        parts.append("变好题目：" + "、".join(t["task_id"] for t in improved[:12]) + ("…" if len(improved) > 12 else "") + "。")
    if regressed:
        parts.append("变坏题目：" + "、".join(t["task_id"] for t in regressed[:12]) + ("…" if len(regressed) > 12 else "") + "。")

    return {
        "run_a": {"run_id": ra["run_id"], "label": ra["label"], "created_at": ra["created_at"]},
        "run_b": {"run_id": rb["run_id"], "label": rb["label"], "created_at": rb["created_at"]},
        "summary_a": sa,
        "summary_b": sb,
        "metrics": metrics,
        "metrics_map": metrics_map,
        "improved": improved,
        "regressed": regressed,
        "unchanged_pass": unchanged_pass,
        "unchanged_fail": unchanged_fail,
        "only_in_a": sorted(set(rows_a) - set(rows_b)),
        "only_in_b": sorted(set(rows_b) - set(rows_a)),
        "by_category": by_category,
        "cost": cost,
        "latency": latency,
        "query": query,
        "conclusion": " ".join(parts),
    }
