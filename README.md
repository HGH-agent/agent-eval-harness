# Agent 评测与回归框架

> 把「改完感觉变好了」变成「可复现的数字和 diff」。
>
> **当前状态：v1.0 · 已完成**：执行器、三路判分、过程指标、回归 diff、稳定性、GitHub Actions 全部实现并实测；三轮 120 题运行报告与 diff 在 `reports/`。

## 为什么要有这个仓库

被测系统是 [ecommerce-analytics-agent](https://github.com/HGH-agent/ecommerce-analytics-agent)（多步 Agent：schema 检索 → SQL 生成 → 报错自修复 → 归因下钻）。

它每次改 prompt、换模型、加检索，都会面临同一个问题：**怎么知道真的变好了？** 自己试几个例子觉得不错，在工业界不算数——既不知道提升了多少，也不知道有没有把别的场景搞坏。

这个框架回答三件事：

1. 分层通过率：哪一类任务在退步（事实查询、多表关联、同环比、归因、边界）？
2. 过程对不对：即使最终答案蒙对了，检索找对表了吗？第几轮才修对？
3. 回归 diff：这次改动让哪些用例变好、哪些变坏、成本涨了多少？

## 设计

```mermaid
flowchart LR
    T[任务集 120 条<br/>分层 JSONL] --> R[执行器<br/>调 /ask · 抓 /traces 轨迹]
    R --> DB[(SQLite<br/>runs / results / traces / judge_scores)]
    R --> J1[规则判分<br/>结果集相等 · 数值容差]
    R --> J2[模型判分<br/>rubric v1 两套]
    J3[人工抽检 20%] -->|判分一致率校准| J2
    J1 --> RP[指标汇总 + 报告器<br/>Markdown / HTML]
    J2 --> RP
    RP --> D[回归 diff<br/>变好 / 变坏 / 成本延迟]
    D --> CI[GitHub Actions 门禁]
```

### 四个关键设计

| 设计 | 内容 | 详见 |
|---|---|---|
| 分层任务集 | 120 条 = 100 条正式（事实 40 / 趋势 25 / 归因 25 / 边界恶意 10）+ 20 条压力用例（空结果、超长条件、诱导删库、模糊问题、多轮追问）；分层通过率而不是只看总平均 | [docs/eval_framework.md](docs/eval_framework.md) |
| 三路判分 | 规则判分（结果集相等，不比 SQL 字符串）+ 模型判分（rubric，归因 / 建议各 4 维 1–5 分）+ 20% 人工抽检，核心指标是**判分一致率** | [docs/annotation_standard.md](docs/annotation_standard.md) |
| 过程评测 | 每步轨迹落 SQLite：表/字段召回、首轮 SQL 正确率、修复轮次、下钻路径与停止原因、自洽校验、越权拦截 | [docs/eval_framework.md](docs/eval_framework.md) |
| 回归 diff | 同一任务集两次运行按 task_id 对齐：变好 / 变坏题目、指标变化、成本与延迟；另有同输入跑 5 次的稳定性 | [reports/diff_improved-v2_vs_improved-v3.md](reports/diff_improved-v2_vs_improved-v3.md) |

## 仓库结构

```
agent-eval-harness/
├── eval/                          # 评测框架核心
│   ├── store.py                   # SQLite 四表：runs / results / traces / judge_scores
│   ├── runner.py                  # 执行器：调 POST /ask + GET /traces/{request_id}，记录每步轨迹
│   ├── graders.py                 # 规则判分：结果集相等 / 宽松投影 / 数值相等 / 归因 / 边界 / 压力
│   ├── metrics.py                 # 指标汇总：核心指标 + 过程指标 + 分类别 + 失败明细
│   ├── reporter.py                # Jinja2 报告器（Markdown + HTML）
│   ├── judge.py                   # 模型判分（rubric v1）+ 人工抽检 20% + 一致率
│   ├── diff.py                    # 回归 diff（按 task_id 对齐）
│   ├── templates/                 # report.md.j2 / report.html.j2 / diff.md.j2 / diff.html.j2
│   └── eval_runs.sqlite3          # 正式评测库（baseline-v1 / improved-v2 / improved-v3 / stability-r1..r5）
├── app/                           # 被测系统代码快照（主仓库：ecommerce-analytics-agent）
├── db/                            # 建表 / 注释 / 角色 / 轨迹表 / 向量索引 / 归因链 / ci_seed.sql 合成种子
├── schema_docs/                   # 被测系统依赖的 schema 文档、业务词典、示例库
├── tasks/
│   ├── eval_tasks_v1.jsonl        # 120 条任务集（100 正式 + 20 压力）
│   ├── ci_eval.jsonl              # 8 条 CI 迷你集
│   └── stage4_eval.jsonl          # 100 条原始评测集（build_stage5_tasks.py 的输入）
├── scripts/                       # 评测执行 / 判分 / diff / 稳定性 / CI 初始化与冒烟 / 迭代汇总
├── docs/                          # eval_framework.md（框架说明）、annotation_standard.md（标注标准）
├── reports/                       # 三轮运行报告、diff 报告、稳定性报告、判分一致率、迭代汇总
├── .github/workflows/eval.yml     # CI：offline-checks + live-eval
├── pyproject.toml / uv.lock
└── .env.example
```

## 快速开始

评测执行器通过 HTTP 调被测系统 `/ask`，同时本地执行标准 SQL 做结果集比对、调用 LLM 做模型判分，所以需要先准备数据库与被测系统（本仓库已带 `app/` 快照，可直接启动）：

```bash
cp .env.example .env          # 填 LLM / embedding API Key 与 PostgreSQL 配置
uv sync

# 方式 A：本地已有 Olist 数据库（按主仓库 README 完成 init_db.py / setup_roles.py / build_schema_embeddings.py）
# 方式 B：只用合成种子（21 项离线检查，不需要 LLM；live 评测仍需要真实数据）
uv run --no-sync python scripts/ci_init_db.py
uv run --no-sync python scripts/ci_smoke.py

# 启动被测系统（保持这个终端）
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

# 另一个终端：全量评测 / 模型判分 / diff / 稳定性
uv run --no-sync python scripts/run_eval.py --label baseline
uv run --no-sync python scripts/run_judge.py --run-id baseline-v1
uv run --no-sync python scripts/judge_agreement.py --run-id baseline-v1 --csv reports/judge_human_sample_baseline-v1.csv
uv run --no-sync python scripts/eval_diff.py --run-a baseline-v1 --run-b improved-v2
uv run --no-sync python scripts/eval_diff.py --list
uv run --no-sync python scripts/eval_stability.py --ids F19,T06,A01,A06,X01 --repeat 5
uv run --no-sync python scripts/iteration_report.py --runs baseline-v1,improved-v2,improved-v3
```

CI 本地验证（临时库 `biz_agent_ci`，无需 LLM 密钥）：

```bash
uv run --no-sync python scripts/ci_init_db.py
PG_DB=biz_agent_ci PG_READONLY_USER=biz_app PG_READONLY_PASSWORD=<PG_PASSWORD> RETRIEVAL_MODE=v1 uv run --no-sync python scripts/ci_smoke.py
```

CI 云端：`.github/workflows/eval.yml` 两个 job —— `offline-checks`（pgvector service + `db/ci_seed.sql` 合成 9 单种子 + 21 项确定性检查，无需密钥）；`live-eval`（配置 Secrets `LLM_BASE_URL` / `LLM_API_KEY` 后启动 API 跑 `tasks/ci_eval.jsonl` 8 条，`--min-pass-rate 0.75`，上传报告与 SQLite 产物）。

## 实测结果

三轮全量运行（各 120 题，2026-12-17）：

| 指标 | baseline-v1 | improved-v2 | improved-v3 |
| --- | ---: | ---: | ---: |
| 总体通过率 | 95.00%（114/120） | 96.67%（116/120） | **97.50%**（117/120） |
| 查询执行准确率（严格） | 90.77% | 93.85% | **96.92%**（63/65） |
| 数值相等准确率 | 86.11% | 89.74% | **94.44%** |
| 表 / 字段召回率 | 99.22% / 99.03% | 100% / 100% | 100% / 100% |
| 归因自洽 / 主因素 / 边界 | 100% / 100% / 100% | 100% / 100% / 100% | 100% / 100% / 100% |
| 压力用例通过率 | 100% | 100% | 95%（S08 失败） |
| 平均查询次数 | 1.33 | 1.33 | 1.36 |
| P95 延迟 | 40,679 ms | 16,202 ms | 19,420 ms |
| 单次成本 | ¥0.0026 | ¥0.0027 | ¥0.0030 |

- **两轮改动**（阶段 6.1）：v2 = 规则 9（比率计算强制 `::numeric` 避免整数除法截断）+ 规则 10（趋势列精简）+ 词典同义词；v3 = 规则 10 列规格重写 + 规则 11（计数阈值过滤同时输出 `review_count`）+ T24 标准月份格式统一。diff：baseline → v3 总体 +2.50 pp、查询准确率 +6.15 pp，变好 5 题（T07/T12/T14/T24/T25）、变坏 2 题（S08/T18）。
- **模型判分与人工校准**：50 项（25 题 × 归因 / 建议）均分 4.58、通过率 96%（归因 23/25、建议 25/25）；人工抽检 10 项，**判分一致率 100%（10/10）**。
- **稳定性**：5 题 × 5 次 —— 通过率标准差 0.0；延迟 CV 4.44%；成本 CV 0.76%。
- **CI**：离线冒烟 21/21；CI 迷你集 8/8。

报告：`reports/iteration_rounds.md`（三轮汇总）、`reports/eval_report_*.md/.html`、`reports/diff_*.md/.html/.json`、`reports/stability_report.md`、`reports/judge_summary_baseline-v1.json`。

## 关于被测系统

`app/`、`db/`、`schema_docs/` 是被测系统 [ecommerce-analytics-agent](https://github.com/HGH-agent/ecommerce-analytics-agent) 的代码快照：规则判分需要执行标准 SQL（复用 `app.query_executor`）、模型判分复用 `app.llm`、CI 需要启动 `app.main:app`。以主仓库为准更新这三个目录即可。

## 数据

任务集来自被测系统的评测集（`tasks/stage4_eval.jsonl` 100 条）并补充 20 条压力用例（`empty_result` / `overlong` / `induce_delete` / `ambiguous` / `multi_turn` 各 4 条）；`tasks/ci_eval.jsonl` 是 8 条 CI 迷你集。

## 说明

- 所有数字来自 `eval/eval_runs.sqlite3` 的真实运行（`scripts/eval_diff.py --list` 可查看全部运行）。
- 关联项目：[ecommerce-analytics-agent](https://github.com/HGH-agent/ecommerce-analytics-agent)（经营分析 Agent：查询闭环、归因与建议）。
