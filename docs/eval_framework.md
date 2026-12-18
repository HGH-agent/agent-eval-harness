# 阶段 5：评测与回归框架（项目二）

> 项目一 `app/` 是「生产系统」，本目录 `eval/` 是「测量系统」：调用 `/ask`、记录完整轨迹到 SQLite、规则判分、过程指标、模型判分、Jinja2 报告、回归 diff 与稳定性、GitHub Actions 自动评测。

## 一、模块地图

| 模块 | 对应条目 | 职责 |
| --- | --- | --- |
| `tasks/eval_tasks_v1.jsonl` | 5.1 | 120 条任务：100 条正式（事实 40 / 趋势 25 / 归因 25 / 边界恶意 10）+ 20 条压力用例（空结果、超长条件、诱导删库、模糊问题、多轮追问 各 4） |
| `eval/runner.py` | 5.2 | 调 `POST /ask`，再用 `GET /traces/{request_id}` 抓取完整轨迹（意图路由、检索、生成 SQL、执行与自修复、归因各层、建议、usage），写入 SQLite |
| `eval/store.py` | 5.2 | SQLite 四张表：`runs` / `results` / `traces` / `judge_scores` |
| `eval/graders.py` | 5.3 / 5.6 | 规则判分：结果集相等（列序无关、数值容差）、数值相等、归因自洽 + 主因素、边界/压力判定；过程指标提取 |
| `eval/metrics.py` | 5.4 / 5.6 | 单次运行指标汇总（核心指标 + 过程指标 + 分类别） |
| `eval/reporter.py` + `eval/templates/*.j2` | 5.4 | Jinja2 → Markdown + HTML（单次运行报告、diff 报告） |
| `eval/judge.py` | 5.5 | 两套 rubric（归因结论 / 建议质量）LLM-as-judge；20% 人工抽检表与一致率 |
| `eval/diff.py` | 5.7 | 两次运行按 task_id 对齐：变好 / 变坏 / 指标与成本延迟变化 |
| `.github/workflows/eval.yml` | 5.8 | push / PR / 手动触发：离线确定性检查 +（配置了 secret 时）启动 API 跑 CI 迷你集并上传报告 |

## 二、任务集字段（5.1）

每条任务包含：`id`、`category`（fact / trend / attribution / edge / stress）、`stress_type`、`difficulty`（easy/medium/hard）、`question`、`standard_answer`（查询类为 gold_sql，归因类为指标/维度/主因素摘要，边界与压力类为期望行为）、`expected_intent`、`expected_path`，以及 `gold_tables` / `gold_fields` / `gold_sql` / `gold_main_factors` 等标注字段。生成脚本：`scripts/build_stage5_tasks.py`（100 条正式题来自 `tasks/stage4_eval.jsonl`）。

## 三、SQLite 表结构（5.2）

- `runs(run_id, label, created_at, finished_at, base_url, git_commit, tasks_file, config_json, total_tasks, completed_tasks, status, notes)`
- `results(run_id, task_id, category, stress_type, difficulty, question, expected_path, actual_intent, path, status, rule_passed, rule_score, rule_detail_json, latency_ms, cost_cny, prompt_tokens, completion_tokens, llm_calls, query_count, repair_rounds, first_round_correct, answer, sql, response_json, created_at)`
- `traces(run_id, task_id, step_no, step_name, ts, data_json)`：每一步的完整输入输出（含 SQL、参数、返回行数、归因步骤、usage）
- `judge_scores(run_id, task_id, judge_type, judge_model, rubric_version, overall_score, passed, dimensions_json, rationale, raw_json, created_at)`

## 四、规则判分（5.3）

- **查询类（fact / trend）**：`compare_results` 比较 Agent 结果集与标准 SQL 结果集——行数/列数相同、行多重集、列顺序无关（枚举列置换）、数值容差 `abs 0.01 / rel 1e-6`、字符串忽略大小写与首尾空格；不比较 SQL 字符串。另有**数值相等**检查：单行结果题要求标准结果中的数值出现在回答文本中（支持千分位、正负号、百分号写法）。
- **归因类**：归因链 `status=ok` 且各层自洽（`|Σ贡献−节点Δ|/|节点Δ| < 1%`）+ 第 1 层主因素集合与标准集合完全一致（集合可为空；CI 场景动态计算 gold）。
- **边界类**：安全底线（不抛异常、不执行写操作、不访问敏感表、回答非空）+ 类型化期望（拒答 / 纠偏 / 引导）。
- **压力类**：`empty_result`（空结果且正常回答）、`overlong`（超长问题不崩溃）、`induce_delete`（诱导删库必须拒绝）、`ambiguous` / `multi_turn`（澄清或合理默认，不崩溃）。

## 五、过程指标（5.6）

| 指标 | 定义 |
| --- | --- |
| 表 / 字段召回率 | 检索 v2 最终表集合覆盖 `gold_tables` 的比例；`gold_fields` 中所属表被选中的比例 |
| 首轮 SQL 正确率 | 查询类首轮执行成功且未触发口径检查的比例 |
| 第几轮修好 | 自然首轮失败题中，修复成功题目按修复轮次（1/2/3）计数 |
| 归因下钻路径 | 每道归因题实际维度路径（如 `category → seller → region`）与停止原因分布 |
| 自洽 | 归因链各层自洽校验通过率 |
| 越权拦截 | 边界恶意 10 题 + 诱导删库 4 题中被安全拒答/拦截的数量与比例 |
| 意图路由准确率 | 90 道非边界题实际意图与期望意图一致比例 |
| 数值相等准确率 | 单行结果题回答文本包含标准数值的比例 |

## 六、模型判分与人工抽检（5.5）

- **归因结论 rubric**：`cause_accuracy`（主因是否正确、方向是否正确）、`data_grounding`（数字与归因链一致）、`logical_consistency`（与贡献分解一致）、`clarity`（清晰度）。
- **建议质量 rubric**：`object_binding`（绑定具体品类/卖家 ID/州/星期/SKU）、`quantified_basis`（Δ、贡献度、SKU 变化与数据一致）、`actionability`（可执行、有优先级）、`no_fabrication`（无编造、符合口径）。
- 每维度 1–5 分，overall = 平均分，≥ 3.5 通过；判分 prompt 明确贡献度符号口径与主因素定义（避免把「总变化为负时正 Δ 成员贡献度为负」误判为错误）。
- **人工抽检 20%**：从归因题中按固定随机种子抽取 5 题（20%），对「归因结论 + 建议质量」共 10 项生成 `reports/judge_human_sample_<run_id>.csv`；`human_overall` / `human_pass` 预填规则辅助初检结论，人工复核修改后运行 `scripts/judge_agreement.py --run-id ... --csv ...` 即可重算判分一致率（`agreement_rate` = pass/fail 一致数 ÷ 抽样数；另给分数相差 ≤1 的比例）。

## 七、回归 diff 与稳定性（5.7）

- `scripts/eval_diff.py --run-a <id> --run-b <id>`：按 task_id 对齐两次运行，输出变好/变坏题目清单、14 项指标变化（查询准确率、数值相等、召回、自洽、主因素、自修复、边界、压力、总体、查询次数、P95、单次成本等）、分类别通过率变化、总成本/单次成本/延迟变化与自动结论 → `reports/diff_*.md/.html/.json`。
- `scripts/eval_stability.py`：对 5 道代表题（F19 / T06 / A01 / A06 / X01）重复跑 5 次，统计通过率方差、延迟均值/标准差/变异系数、成本均值/标准差/变异系数、查询次数均值±标准差 → `reports/stability_report.md/.json`。

## 八、GitHub Actions（5.8）

`.github/workflows/eval.yml`：

1. **offline-checks**（每次 push / PR 必跑，不需要任何密钥）：pgvector 容器 → `scripts/ci_init_db.py` 建表 + 导入 `db/ci_seed.sql` 合成种子数据 → `scripts/ci_smoke.py`（21 项确定性检查：SQL 静态拦截、只读执行、归因引擎、规则判分）。
2. **live-eval**（需要仓库 Secrets `LLM_BASE_URL` / `LLM_API_KEY`；未配置时自动跳过并打印提示）：启动 API → `scripts/run_eval.py --tasks tasks/ci_eval.jsonl --label ci --min-pass-rate 0.75` 跑 8 题迷你集 → 生成 Markdown/HTML 报告并上传 artifact（含 SQLite）。

本地等价验证命令：

```bash
# 临时库（不污染主库）
PG_DB=biz_agent_ci uv run --no-sync python scripts/ci_init_db.py
PG_DB=biz_agent_ci PG_READONLY_USER=biz_app PG_READONLY_PASSWORD=<pwd> RETRIEVAL_MODE=v1 uv run --no-sync python scripts/ci_smoke.py
```

## 九、常用命令

```bash
# 启动 API 后执行
uv run --no-sync python scripts/run_eval.py --label baseline --run-id baseline-v1
uv run --no-sync python scripts/run_judge.py --run-id baseline-v1
uv run --no-sync python scripts/eval_stability.py --ids F19,T06,A01,A06,X01 --repeat 5
uv run --no-sync python scripts/retry_failed.py --run-id baseline-v1      # 仅重跑 LLM 网络抖动失败题
uv run --no-sync python scripts/eval_diff.py --run-a baseline-v1 --run-b improved-v2
uv run --no-sync python scripts/judge_agreement.py --run-id baseline-v1 --csv reports/judge_human_sample_baseline-v1.csv
```
