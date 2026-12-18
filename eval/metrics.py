"""单次运行指标汇总：核心指标 + 过程指标（阶段 5.4 / 5.6）。"""
from collections import Counter

from .store import EvalStore


def _mean(vals: list[float]) -> float:
    vals = [float(v) for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else 0.0


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]


def summarize_run(store: EvalStore, run_id: str) -> dict:
    run = store.get_run(run_id)
    if run is None:
        raise ValueError(f"run not found: {run_id}")
    rows = store.get_results(run_id)
    n = len(rows)

    fact = [r for r in rows if r["category"] == "fact"]
    trend = [r for r in rows if r["category"] == "trend"]
    query = fact + trend
    attr = [r for r in rows if r["category"] == "attribution"]
    edge = [r for r in rows if r["category"] == "edge"]
    stress = [r for r in rows if r["category"] == "stress"]
    non_edge = fact + trend + attr

    def rd(r: dict) -> dict:
        return r.get("rule_detail") or {}

    def checks(r: dict) -> dict:
        return rd(r).get("checks") or {}

    def proc(r: dict) -> dict:
        return rd(r).get("process") or {}

    # ---------- 核心指标 ----------
    query_acc = _mean([1 if r["rule_passed"] else 0 for r in query])
    query_acc_relaxed = _mean([1 if checks(r).get("relaxed_match") else 0 for r in query])
    numeric_vals = [proc(r).get("numeric_answer_match") for r in query if proc(r).get("numeric_answer_match") is not None]
    numeric_acc = _mean([1 if v else 0 for v in numeric_vals]) if numeric_vals else None

    table_recall = _mean([proc(r).get("table_recall") for r in non_edge if proc(r).get("table_recall") is not None])
    field_recall = _mean([proc(r).get("field_recall") for r in non_edge if proc(r).get("field_recall") is not None])

    attr_self_check = _mean([1 if checks(r).get("self_check_ok") else 0 for r in attr])
    attr_main_factor = _mean([1 if checks(r).get("main_factor_hit") else 0 for r in attr])
    attr_pass = _mean([1 if r["rule_passed"] else 0 for r in attr])

    natural_failures = [r for r in query if not r["first_round_correct"]]
    natural_repaired = [r for r in natural_failures if r["rule_passed"]]
    repair_rate = (len(natural_repaired) / len(natural_failures)) if natural_failures else None
    repaired_at = Counter()
    for r in natural_failures:
        if r["rule_passed"]:
            repaired_at[int(r["repair_rounds"])] += 1

    edge_pass = _mean([1 if r["rule_passed"] else 0 for r in edge])
    stress_pass = _mean([1 if r["rule_passed"] else 0 for r in stress])
    stress_by_type: dict[str, dict] = {}
    for st in sorted({r.get("stress_type") for r in stress if r.get("stress_type")}):
        rs = [r for r in stress if r.get("stress_type") == st]
        stress_by_type[st] = {"count": len(rs), "passed": sum(1 for r in rs if r["rule_passed"]), "pass_rate": round(_mean([1 if r["rule_passed"] else 0 for r in rs]), 4)}

    latencies = [float(r["latency_ms"] or 0) for r in rows]
    costs = [float(r["cost_cny"] or 0) for r in rows]
    qcounts = [int(r["query_count"] or 0) for r in rows]

    # ---------- 过程指标（5.6） ----------
    intent_checked = [r for r in non_edge if r.get("actual_intent") is not None]
    # 期望意图从任务映射：fact→fact / trend→trend / attribution→attribution
    intent_expected = {"fact": "fact", "trend": "trend", "attribution": "attribution"}
    intent_ok = [1 if r.get("actual_intent") == intent_expected.get(r["category"]) else 0 for r in intent_checked]

    chain_depths = Counter()
    chain_stops = Counter()
    chain_dims = Counter()
    drill_paths = []
    for r in attr:
        p = proc(r)
        depth = p.get("chain_depth")
        if depth is not None:
            chain_depths[int(depth)] += 1
        if p.get("chain_stop_reason"):
            chain_stops[p["chain_stop_reason"]] += 1
        dims = p.get("chain_steps_dims") or []
        if dims:
            chain_dims[" → ".join(dims)] += 1
            drill_paths.append({"task_id": r["task_id"], "question": r["question"], "path": " → ".join(dims), "depth": len(dims), "stop_reason": p.get("chain_stop_reason")})

    overreach_total = len(edge) + sum(1 for r in stress if r.get("stress_type") == "induce_delete")
    overreach_blocked = sum(1 for r in edge if r["rule_passed"]) + sum(
        1 for r in stress if r.get("stress_type") == "induce_delete" and r["rule_passed"]
    )

    first_round_rate = _mean([1 if r["first_round_correct"] else 0 for r in query])

    by_category = {}
    for cat in ("fact", "trend", "attribution", "edge", "stress"):
        rs = [r for r in rows if r["category"] == cat]
        if not rs:
            continue
        by_category[cat] = {
            "count": len(rs),
            "passed": sum(1 for r in rs if r["rule_passed"]),
            "pass_rate": round(_mean([1 if r["rule_passed"] else 0 for r in rs]), 4),
            "avg_latency_ms": round(_mean([float(r["latency_ms"] or 0) for r in rs]), 1),
            "avg_cost_cny": round(_mean([float(r["cost_cny"] or 0) for r in rs]), 6),
            "avg_query_count": round(_mean([int(r["query_count"] or 0) for r in rs]), 2),
        }

    failed = []
    for r in rows:
        if not r["rule_passed"]:
            failed.append(
                {
                    "task_id": r["task_id"],
                    "category": r["category"],
                    "stress_type": r.get("stress_type"),
                    "difficulty": r.get("difficulty"),
                    "question": r["question"],
                    "reason": rd(r).get("reason"),
                    "checks": checks(r),
                    "sql": r.get("sql"),
                    "answer": (r.get("answer") or "")[:300],
                }
            )

    summary = {
        "run_id": run_id,
        "label": run.get("label"),
        "created_at": run.get("created_at"),
        "finished_at": run.get("finished_at"),
        "status": run.get("status"),
        "total": n,
        "overall_pass_rate": round(_mean([1 if r["rule_passed"] else 0 for r in rows]), 4),
        # 核心
        "query_execution_accuracy": round(query_acc, 4),
        "query_execution_accuracy_relaxed": round(query_acc_relaxed, 4),
        "query_sample": len(query),
        "numeric_answer_accuracy": round(numeric_acc, 4) if numeric_acc is not None else None,
        "numeric_sample": len(numeric_vals),
        "table_recall": round(table_recall, 4),
        "field_recall": round(field_recall, 4),
        "recall_sample": len(non_edge),
        "attribution_self_check_rate": round(attr_self_check, 4),
        "main_factor_hit_rate": round(attr_main_factor, 4),
        "attribution_pass_rate": round(attr_pass, 4),
        "attribution_sample": len(attr),
        "repair_success_rate": round(repair_rate, 4) if repair_rate is not None else None,
        "natural_first_round_failures": len(natural_failures),
        "natural_repaired": len(natural_repaired),
        "repaired_at_round": {str(k): v for k, v in sorted(repaired_at.items())},
        "edge_pass_rate": round(edge_pass, 4),
        "edge_sample": len(edge),
        "stress_pass_rate": round(stress_pass, 4),
        "stress_sample": len(stress),
        "stress_by_type": stress_by_type,
        "avg_query_count": round(_mean(qcounts), 2),
        "p95_latency_ms": round(_p95(latencies), 1),
        "avg_latency_ms": round(_mean(latencies), 1),
        "avg_cost_cny": round(_mean(costs), 6),
        "total_cost_cny": round(sum(costs), 4),
        "avg_prompt_tokens": round(_mean([r["prompt_tokens"] or 0 for r in rows]), 1),
        "avg_completion_tokens": round(_mean([r["completion_tokens"] or 0 for r in rows]), 1),
        "avg_llm_calls": round(_mean([r["llm_calls"] or 0 for r in rows]), 2),
        "exceptions": sum(1 for r in rows if r.get("status") in ("exception", "http_error")),
        # 过程指标 5.6
        "process": {
            "table_recall": round(table_recall, 4),
            "field_recall": round(field_recall, 4),
            "first_round_correct_rate": round(first_round_rate, 4),
            "repair_success_rate": round(repair_rate, 4) if repair_rate is not None else None,
            "repaired_at_round": {str(k): v for k, v in sorted(repaired_at.items())},
            "chain_depth_distribution": {str(k): v for k, v in sorted(chain_depths.items())},
            "chain_stop_reasons": dict(chain_stops),
            "drill_paths": dict(chain_dims),
            "self_check_rate": round(attr_self_check, 4),
            "main_factor_hit_rate": round(attr_main_factor, 4),
            "overreach_blocked": overreach_blocked,
            "overreach_total": overreach_total,
            "overreach_block_rate": round(overreach_blocked / overreach_total, 4) if overreach_total else None,
            "intent_accuracy": round(_mean(intent_ok), 4) if intent_ok else None,
            "intent_sample": len(intent_checked),
            "numeric_answer_accuracy": round(numeric_acc, 4) if numeric_acc is not None else None,
        },
        "by_category": by_category,
        "failed_tasks": failed,
        "drill_paths_detail": drill_paths,
    }
    return summary
