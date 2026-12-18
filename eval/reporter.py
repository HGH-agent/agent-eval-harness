"""阶段 5.4：Jinja2 报告器 —— 单次运行报告（Markdown + HTML）与回归 diff 报告。"""
from collections import Counter
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .metrics import summarize_run
from .store import EvalStore

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
ENV = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=select_autoescape(["html", "xml"]), trim_blocks=True, lstrip_blocks=True)


def _result_rows(store: EvalStore, run_id: str) -> list[dict]:
    rows = []
    for r in store.get_results(run_id):
        rd = r.get("rule_detail") or {}
        rows.append(
            {
                "task_id": r["task_id"],
                "category": r["category"],
                "stress_type": r.get("stress_type"),
                "difficulty": r.get("difficulty"),
                "question": r["question"],
                "passed": bool(r["rule_passed"]),
                "score": r["rule_score"],
                "reason": rd.get("reason"),
                "actual_intent": r.get("actual_intent"),
                "latency_ms": r["latency_ms"],
                "cost_cny": r["cost_cny"],
                "query_count": r["query_count"],
                "repair_rounds": r["repair_rounds"],
                "first_round_correct": bool(r["first_round_correct"]),
                "sql": (r.get("sql") or "").replace("\n", " ")[:160],
                "answer": (r.get("answer") or "")[:200],
            }
        )
    return rows


def _trace_stats(store: EvalStore, run_id: str) -> dict:
    traces = store.get_traces(run_id)
    step_counter = Counter(t["step_name"] for t in traces)
    tasks = {t["task_id"] for t in traces}
    total_steps = len(traces)
    return {
        "total_steps": total_steps,
        "tasks_with_trace": len(tasks),
        "avg_steps_per_task": round(total_steps / len(tasks), 2) if tasks else 0.0,
        "step_counts": dict(step_counter.most_common()),
    }


def render_run_report(
    store: EvalStore,
    run_id: str,
    *,
    out_dir: str | Path = "reports",
    diff: dict | None = None,
    judge_summary: dict | None = None,
) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    run = store.get_run(run_id)
    summary = summarize_run(store, run_id)
    results = _result_rows(store, run_id)
    trace_stats = _trace_stats(store, run_id)
    context = {
        "run": run,
        "summary": summary,
        "results": results,
        "trace_stats": trace_stats,
        "diff": diff,
        "judge": judge_summary,
    }
    md = ENV.get_template("report.md.j2").render(**context)
    html = ENV.get_template("report.html.j2").render(**context)
    safe_label = (run.get("label") or "run").replace(" ", "_")
    md_path = out / f"eval_report_{safe_label}.md"
    html_path = out / f"eval_report_{safe_label}.html"
    md_path.write_text(md, encoding="utf-8")
    html_path.write_text(html, encoding="utf-8")
    # 最新报告副本
    (out / "eval_report_latest.md").write_text(md, encoding="utf-8")
    (out / "eval_report_latest.html").write_text(html, encoding="utf-8")
    return {"md": str(md_path), "html": str(html_path), "summary": summary, "run": run}


def render_diff_report(diff: dict, *, out_dir: str | Path = "reports") -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    md = ENV.get_template("diff.md.j2").render(diff=diff)
    html = ENV.get_template("diff.html.j2").render(diff=diff)
    safe = f"{diff['run_a']['label']}_vs_{diff['run_b']['label']}".replace(" ", "_")
    md_path = out / f"diff_{safe}.md"
    html_path = out / f"diff_{safe}.html"
    md_path.write_text(md, encoding="utf-8")
    html_path.write_text(html, encoding="utf-8")
    (out / "diff_latest.md").write_text(md, encoding="utf-8")
    (out / "diff_latest.html").write_text(html, encoding="utf-8")
    return {"md": str(md_path), "html": str(html_path)}
