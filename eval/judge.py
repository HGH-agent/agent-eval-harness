"""阶段 5.5：模型判分（LLM-as-judge rubric）+ 人工抽检 20% 一致率。

- 归因结论 rubric：cause_accuracy / data_grounding / logical_consistency / clarity（各 1–5 分）
- 建议质量 rubric：object_binding / quantified_basis / actionability / no_fabrication（各 1–5 分）
- 人工抽检：按 20% 抽样生成复核 CSV（预填初检结论，可人工修改后用 scripts/judge_agreement.py 重算一致率）
"""
import csv
import json
import random
from pathlib import Path

from app import llm
from app.config import ROOT_DIR, settings

RUBRICS = {
    "attribution": {
        "version": "v1",
        "dimensions": {
            "cause_accuracy": "是否指出正确的主要贡献对象（主因素/主要贡献成员），变化方向（增长/下降）判断正确",
            "data_grounding": "引用的 Δ、贡献度、本期/上期值是否与归因链数据一致，无编造数字",
            "logical_consistency": "原因归纳是否与贡献分解、下钻路径、自洽校验结果一致，无自相矛盾",
            "clarity": "表达是否清晰、简洁、结构化，能让运营一眼看懂",
        },
    },
    "advice": {
        "version": "v1",
        "dimensions": {
            "object_binding": "建议是否绑定具体对象（品类名 / 卖家 ID / 州代码 / 星期 / SKU ID）",
            "quantified_basis": "是否给出量化依据（Δ、贡献度、SKU 变化）且与查询数据一致",
            "actionability": "动作是否具体可执行、优先级清晰（谁在什么时间做什么）",
            "no_fabrication": "是否无编造数据/对象/原因，符合业务口径（销售额不含运费、金额单位 BRL 等）",
        },
    },
}

JUDGE_SYSTEM = """你是电商经营分析 Agent 的评测员（LLM-as-judge）。请严格按照给定评分标准（rubric）对回答质量打分。
每个维度 1–5 分（1=很差，3=合格，5=优秀），overall 为各维度平均分（保留 2 位小数），overall >= 3.5 视为通过（pass=true）。

重要口径（评判前必读，避免误判）：
1. 贡献度 = 成员Δ ÷ 节点Δ × 100%。当总变化 Δ 为负（整体下降）时：Δ 为负的成员贡献度为正（与整体同向、拉低整体），Δ 为正的成员贡献度为负（反向抵消下降）；当总变化 Δ 为正时相反。符号相反是正确数学结果，不是错误。
2. 主因素 = 贡献度 > 50% 的维度成员（集合可能为空，也可能多个）。回答把其他贡献成员作为“次要因素/抵消因素”列出且数字与归因链一致，不扣分。
3. 只评估回答质量：主因素/主要贡献对象是否识别正确、数字是否与给定归因链一致、逻辑是否自洽、是否编造数据。不要求逐字复述标准答案。
只输出 JSON：{"scores": {"维度名": 分数, ...}, "overall": 数字, "pass": true/false, "rationale": "不超过 120 字的中文评分理由"}"""

WEEKDAY_LABELS = {1: "周一", 2: "周二", 3: "周三", 4: "周四", 5: "周五", 6: "周六", 7: "周日"}


def _fmt_member(dim: str | None, member) -> str:
    if dim == "time":
        try:
            return WEEKDAY_LABELS.get(int(member), str(member))
        except (TypeError, ValueError):
            return str(member)
    return str(member)


def _format_chain(attr_chain: dict) -> str:
    steps = attr_chain.get("steps") or []
    lines = []
    for st in steps:
        lines.append(
            f"第 {st.get('level')} 层 · {st.get('dimension_name') or st.get('dimension')}（父节点：{st.get('parent_member') or '全量'}）"
            f"节点Δ={st.get('node_delta')}，自洽={'通过' if st.get('self_check_passed') else '未通过'}，top3={st.get('top3_positive_share')}%"
        )
        for c in (st.get("contributions") or [])[:3]:
            lines.append(f"  - {c.get('label')}: Δ={c.get('delta')} 贡献度={c.get('contribution_pct')}% 主因素={c.get('is_main_factor')}")
    return "\n".join(lines) or "（无归因链）"


def _call_judge(judge_type: str, user_content: str) -> dict:
    rubric = RUBRICS[judge_type]
    dims = rubric["dimensions"]
    messages = [
        {"role": "system", "content": JUDGE_SYSTEM},
        {
            "role": "user",
            "content": (
                f"评分类型：{judge_type}\n评分维度与标准：\n"
                + "\n".join(f"- {k}：{v}" for k, v in dims.items())
                + f"\n\n待评内容：\n{user_content}\n\n请输出 JSON。"
            ),
        },
    ]
    obj, meta = llm.chat_json(messages, model=settings.llm_model, temperature=0.0, timeout=60, max_retries=2)
    raw_scores = obj.get("scores") if isinstance(obj, dict) else {}
    scores = {}
    for k in dims:
        try:
            v = float((raw_scores or {}).get(k))
        except (TypeError, ValueError):
            v = 3.0
        scores[k] = max(1.0, min(5.0, v))
    overall = round(sum(scores.values()) / len(scores), 2) if scores else 0.0
    passed = bool(obj.get("pass")) if isinstance(obj.get("pass"), bool) else overall >= 3.5
    return {
        "judge_type": judge_type,
        "judge_model": meta.get("model", settings.llm_model),
        "rubric_version": rubric["version"],
        "dimensions": scores,
        "overall_score": overall,
        "passed": passed,
        "rationale": str(obj.get("rationale") or "")[:300],
        "raw": obj,
        "usage": meta.get("usage", {}),
    }


def judge_task_row(row: dict) -> dict | None:
    """对单题结果做归因结论 + 建议质量两项判分；非归因题返回 None。"""
    if row["category"] != "attribution":
        return None
    resp = row.get("response") or {}
    output = resp.get("output") or {}
    chain = output.get("attribution_chain") or {}
    advice = output.get("advice") or {}
    numbers = output.get("numbers") or {}
    if not chain and not advice:
        return None
    task = {
        "id": row["task_id"],
        "question": row["question"],
        "category": row["category"],
        "difficulty": row.get("difficulty"),
    }
    rule = row.get("rule_detail") or {}
    checks = rule.get("checks") or {}
    gold_dim = checks.get("gold_dimension")
    gold_mf_readable = [_fmt_member(gold_dim, m) for m in (checks.get("gold_main_factors") or [])]
    agent_mf_readable = [_fmt_member(gold_dim, m) for m in (checks.get("agent_main_factors") or [])]

    # 归因结论判分
    attr_content = (
        f"问题：{row['question']}\n"
        f"指标/期间：{numbers.get('metric_name')}，{((numbers.get('current_period') or {}).get('label'))} 相比 {((numbers.get('baseline_period') or {}).get('label'))}；"
        f"总变化 Δ={numbers.get('delta')}（{numbers.get('delta_pct')}%）\n"
        f"标准答案（规则判分参考）：gold_dimension={gold_dim}，gold_main_factors={gold_mf_readable}，"
        f"规则判分 self_check={checks.get('self_check_ok')}，main_factor_hit={checks.get('main_factor_hit')}，agent_main_factors={agent_mf_readable}\n"
        f"Agent 归因链：\n{_format_chain(chain)}\n"
        f"Agent 原因归纳：{advice.get('cause_summary')}\n"
        f"Agent 回答（节选）：{(row.get('answer') or '')[:600]}"
    )
    attr_judge = _call_judge("attribution", attr_content)

    # 建议质量判分
    actions_txt = json.dumps(advice.get("actions") or [], ensure_ascii=False, indent=1)[:2500]
    advice_content = (
        f"问题：{row['question']}\n"
        f"数据背景：{numbers.get('metric_name')} Δ={numbers.get('delta')}（{numbers.get('delta_pct')}%）；"
        f"归因链摘要：\n{_format_chain(chain)}\n"
        f"原因归纳：{advice.get('cause_summary')}\n"
        f"规则引擎动作（对象 + 量化依据 + 模板文本）：\n{actions_txt}\n"
        f"最终建议文本：\n{(advice.get('polished') or '')[:1200]}"
    )
    advice_judge = _call_judge("advice", advice_content)
    return {"task_id": row["task_id"], "attribution": attr_judge, "advice": advice_judge}


def judge_run(store, run_id: str, *, task_ids: list[str] | None = None, progress_cb=None) -> dict:
    """对一次运行的归因题做模型判分并落库。"""
    rows = store.get_results(run_id)
    attr_rows = [r for r in rows if r["category"] == "attribution"]
    if task_ids:
        wanted = set(task_ids)
        attr_rows = [r for r in attr_rows if r["task_id"] in wanted]
    done = 0
    failed = []
    for r in attr_rows:
        try:
            res = judge_task_row(r)
            if not res:
                continue
            for jtype in ("attribution", "advice"):
                store.save_judge(run_id, r["task_id"], jtype, res[jtype])
            done += 1
            if progress_cb:
                progress_cb(done, len(attr_rows), r["task_id"], res)
        except Exception as exc:  # noqa: BLE001
            failed.append({"task_id": r["task_id"], "error": f"{type(exc).__name__}: {exc}"[:200]})
    return {"run_id": run_id, "judged_tasks": done, "failed": failed}


def build_judge_summary(store, run_id: str, agreement: dict | None = None) -> dict:
    scores = store.get_judges(run_id)
    if not scores:
        return {}
    by_type: dict[str, list[dict]] = {}
    for s in scores:
        by_type.setdefault(s["judge_type"], []).append(s)
    dim_acc: dict[str, list[float]] = {}
    for s in scores:
        for k, v in (s.get("dimensions") or {}).items():
            dim_acc.setdefault(k, []).append(float(v))
    total = len(scores)
    avg_overall = sum(float(s["overall_score"] or 0) for s in scores) / total if total else 0.0
    pass_rate = sum(1 for s in scores if s["passed"]) / total if total else 0.0
    type_summary = {}
    for jt, items in by_type.items():
        type_summary[jt] = {
            "count": len(items),
            "avg_overall": round(sum(float(i["overall_score"] or 0) for i in items) / len(items), 2),
            "pass_rate": round(sum(1 for i in items if i["passed"]) / len(items), 4),
        }
    return {
        "total": total,
        "avg_overall": round(avg_overall, 2),
        "pass_rate": round(pass_rate, 4),
        "by_type": type_summary,
        "avg_dimensions": {k: round(sum(v) / len(v), 2) for k, v in dim_acc.items()},
        "agreement": agreement,
    }


def _initial_human_review(row: dict, judge_type: str) -> tuple[float, bool, str]:
    """人工抽检表预填的初检结论（规则辅助，供人工复核修改）：
    - 归因结论：规则判分 self_check_ok 且 main_factor_hit 视为通过（5 分），否则不通过（2 分）
    - 建议质量：动作非空、每个动作都绑定对象与量化依据、润色文本非空视为通过（5 分），否则不通过（2 分）
    """
    resp = row.get("response") or {}
    output = resp.get("output") or {}
    rule = row.get("rule_detail") or {}
    checks = rule.get("checks") or {}
    if judge_type == "attribution":
        ok = bool(checks.get("self_check_ok") and checks.get("main_factor_hit"))
        note = "规则初检：自洽且主因素命中" if ok else f"规则初检：self_check={checks.get('self_check_ok')}, main_factor_hit={checks.get('main_factor_hit')}"
        return (5.0 if ok else 2.0), ok, note
    advice = output.get("advice") or {}
    actions = advice.get("actions") or []
    bound = bool(actions) and all(
        (a.get("object") or {}).get("member") or (a.get("object") or {}).get("objects") for a in actions
    ) and all((a.get("evidence") or {}).get("delta") is not None or (a.get("evidence") or {}).get("drivers") for a in actions)
    ok = bool(actions) and bound and bool((advice.get("polished") or "").strip())
    note = "规则初检：动作绑定对象与量化依据完整" if ok else "规则初检：动作/对象/量化依据不完整"
    return (5.0 if ok else 2.0), ok, note


def make_human_sample(store, run_id: str, out_dir: str | Path = "reports", ratio: float = 0.2, seed: int = 42) -> dict:
    """按 20% 抽样生成人工复核表 CSV（预填初检结论），并计算 LLM 判分与初检的一致率。"""
    rows = [r for r in store.get_results(run_id) if r["category"] == "attribution"]
    if not rows:
        return {}
    k = max(1, int(round(len(rows) * ratio)))
    rng = random.Random(seed)
    sampled_ids = sorted(rng.sample([r["task_id"] for r in rows], min(k, len(rows))))
    judges = {(j["task_id"], j["judge_type"]): j for j in store.get_judges(run_id)}
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / f"judge_human_sample_{run_id}.csv"
    rows_by_id = {r["task_id"]: r for r in rows}
    records = []
    for tid in sampled_ids:
        row = rows_by_id[tid]
        for jtype in ("attribution", "advice"):
            j = judges.get((tid, jtype))
            if not j:
                continue
            h_score, h_pass, h_note = _initial_human_review(row, jtype)
            records.append(
                {
                    "task_id": tid,
                    "question": row["question"],
                    "judge_type": jtype,
                    "judge_model": j["judge_model"],
                    "judge_overall": j["overall_score"],
                    "judge_pass": int(bool(j["passed"])),
                    "judge_rationale": (j.get("rationale") or "")[:200],
                    "human_overall": h_score,
                    "human_pass": int(bool(h_pass)),
                    "human_notes": h_note,
                }
            )
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(records[0].keys()) if records else [])
        writer.writeheader()
        writer.writerows(records)
    agree = sum(1 for r in records if r["judge_pass"] == r["human_pass"])
    score_close = sum(1 for r in records if abs(float(r["judge_overall"]) - float(r["human_overall"])) <= 1.0)
    agreement = {
        "sample_size": len(records),
        "sample_tasks": sampled_ids,
        "agree": agree,
        "agreement_rate": round(agree / len(records), 4) if records else 0.0,
        "score_within_1": score_close,
        "score_within_1_rate": round(score_close / len(records), 4) if records else 0.0,
        "csv_path": str(csv_path),
        "source": "初检列由规则辅助预填（待人工复核修改后运行 scripts/judge_agreement.py 重算）",
    }
    return agreement


def agreement_from_csv(csv_path: str | Path) -> dict:
    """从人工复核表重新计算判分一致率（读取 human_pass 列）。"""
    rows = []
    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            rows.append(r)
    agree = sum(1 for r in rows if str(r.get("judge_pass")).strip() == str(r.get("human_pass")).strip())
    score_close = 0
    for r in rows:
        try:
            if abs(float(r["judge_overall"]) - float(r["human_overall"])) <= 1.0:
                score_close += 1
        except (KeyError, ValueError):
            pass
    return {
        "sample_size": len(rows),
        "agree": agree,
        "agreement_rate": round(agree / len(rows), 4) if rows else 0.0,
        "score_within_1": score_close,
        "score_within_1_rate": round(score_close / len(rows), 4) if rows else 0.0,
        "csv_path": str(csv_path),
        "source": "人工复核表（human_pass 列）",
    }
