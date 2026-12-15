# Agent 评测与回归框架

> 把「改完感觉变好了」变成「可复现的数字和 diff」。
>
> **当前状态：v0.1 · 骨架**。判分规则与数据结构可运行、有测试；执行器 / 报告器实现中。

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
    T[任务集<br/>分层 JSONL] --> R[执行器<br/>跑被测系统 · 记录轨迹]
    R --> J1[规则判分<br/>结果集 / 数值容差]
    R --> J2[模型判分<br/>rubric 打分]
    R --> J3[人工抽检<br/>20% 校准]
    J1 --> RP[报告器<br/>指标汇总 + 回归 diff]
    J2 --> RP
    J3 -->|一致率校准| J2
    RP --> DB[(PostgreSQL<br/>用例 · 轨迹 · 判分)]
```

### 四个关键设计

| 设计 | 内容 | 详见 |
|---|---|---|
| 分层任务集 | 五层：fact / join / trend / attribution / boundary；分层通过率而不是只看总平均 | [docs/design.md](docs/design.md) |
| 三路判分 | 规则判分 + 模型判分（rubric）+ 20% 人工校准，核心指标是**判分一致率** | [docs/adr/0001-three-way-grading.md](docs/adr/0001-three-way-grading.md) |
| 过程评测 | 采集中间轨迹：schema 召回、首轮 SQL 正确率、修复轮数、自洽校验是否通过 | [docs/adr/0002-process-metrics.md](docs/adr/0002-process-metrics.md) |
| 回归 diff | 同一用例集两次运行逐条比对，output 变好/变坏/成本变化，接入 CI 门禁 | [docs/design.md](docs/design.md) |

指标定义见 [docs/metrics.md](docs/metrics.md)。

## 仓库结构

```
agent-eval-harness/
├── README.md
├── pyproject.toml
├── harness/
│   ├── __init__.py
│   ├── schema.py        # TaskCase / TraceStep / RunResult / Score（Pydantic v2）
│   ├── loader.py        # 读取 JSONL 任务集
│   └── rules.py         # 规则判分：结果集比对、数值容差
├── tests/
│   └── test_rules.py
├── docs/
│   ├── design.md
│   ├── metrics.md
│   └── adr/
│       ├── 0001-three-way-grading.md
│       └── 0002-process-metrics.md
└── examples/
    └── tasks.sample.jsonl
```

## 快速开始

```bash
pip install -e ".[dev]"
pytest -q
```

## 路线图

| 阶段 | 交付物 | 状态 |
|---|---|---|
| v0.1 | 数据结构、规则判分、样例任务集、设计文档 | ✅ |
| v0.2 | 执行器：调被测系统、落库轨迹、记录 token 与延迟 | 🚧 |
| v0.3 | 模型判分（rubric）+ 人工抽检校准与一致率统计 | ⬜ |
| v0.4 | 回归 diff 报告（Markdown / Streamlit 看板） | ⬜ |
| v0.5 | CI 门禁：prompt / 模型变更自动跑全量并对比 | ⬜ |

## 数据

任务集直接复用被测系统的评测集（120 条 + 12 条边界用例），`examples/tasks.sample.jsonl` 是 8 条样例，用于联调 schema。

## 说明

- 仓库中的指标尚未实测，不写数字。
- 判分一致率、稳定性（同一输入跑 5 次的方差）两个指标定义已写死在 `docs/metrics.md`，实现后按定义回填。
