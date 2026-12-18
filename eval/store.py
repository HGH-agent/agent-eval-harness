"""阶段 5.2：评测结果与轨迹的 SQLite 存储层。

表：
- runs          一次评测运行（run_id、label、配置、任务数、状态）
- results       每题结果（判分、耗时、成本、token、SQL、响应 JSON）
- traces        完整轨迹的每一步（step_name、ts、data_json）
- judge_scores  模型判分结果（归因结论 / 建议质量 rubric）
"""
import json
import sqlite3
from datetime import datetime
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent / "eval_runs.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    label TEXT,
    created_at TEXT,
    finished_at TEXT,
    base_url TEXT,
    git_commit TEXT,
    tasks_file TEXT,
    config_json TEXT,
    total_tasks INTEGER DEFAULT 0,
    completed_tasks INTEGER DEFAULT 0,
    status TEXT DEFAULT 'running',
    notes TEXT
);
CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    category TEXT,
    stress_type TEXT,
    difficulty TEXT,
    question TEXT,
    expected_path TEXT,
    actual_intent TEXT,
    path TEXT,
    status TEXT,
    rule_passed INTEGER,
    rule_score REAL,
    rule_detail_json TEXT,
    latency_ms REAL,
    cost_cny REAL,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    llm_calls INTEGER,
    query_count INTEGER,
    repair_rounds INTEGER,
    first_round_correct INTEGER,
    answer TEXT,
    sql TEXT,
    response_json TEXT,
    created_at TEXT,
    UNIQUE(run_id, task_id)
);
CREATE INDEX IF NOT EXISTS idx_results_run ON results(run_id);
CREATE TABLE IF NOT EXISTS traces (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    step_no INTEGER,
    step_name TEXT,
    ts TEXT,
    data_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_traces_run_task ON traces(run_id, task_id);
CREATE TABLE IF NOT EXISTS judge_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    judge_type TEXT NOT NULL,
    judge_model TEXT,
    rubric_version TEXT,
    overall_score REAL,
    passed INTEGER,
    dimensions_json TEXT,
    rationale TEXT,
    raw_json TEXT,
    created_at TEXT,
    UNIQUE(run_id, task_id, judge_type)
);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


class EvalStore:
    def __init__(self, db_path: str | Path = DEFAULT_DB):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    # ---------- runs ----------
    def create_run(
        self,
        run_id: str,
        *,
        label: str,
        base_url: str,
        tasks_file: str,
        config: dict,
        total_tasks: int,
        git_commit: str | None = None,
        notes: str = "",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runs (run_id, label, created_at, base_url, git_commit, tasks_file, config_json, total_tasks, status, notes) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'running', ?)",
                (run_id, label, _now(), base_url, git_commit, tasks_file, _dumps(config), total_tasks, notes),
            )

    def update_run_progress(self, run_id: str, completed: int) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE runs SET completed_tasks = ? WHERE run_id = ?", (completed, run_id))

    def finish_run(self, run_id: str, status: str = "finished", notes: str | None = None) -> None:
        with self._connect() as conn:
            if notes is None:
                conn.execute("UPDATE runs SET finished_at = ?, status = ? WHERE run_id = ?", (_now(), status, run_id))
            else:
                conn.execute(
                    "UPDATE runs SET finished_at = ?, status = ?, notes = ? WHERE run_id = ?",
                    (_now(), status, notes, run_id),
                )

    def get_run(self, run_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["config"] = json.loads(d.pop("config_json") or "{}")
        return d

    def list_runs(self, limit: int = 20) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT run_id, label, created_at, finished_at, status, total_tasks, completed_tasks, notes "
                "FROM runs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def latest_run_id(self) -> str | None:
        runs = self.list_runs(limit=1)
        return runs[0]["run_id"] if runs else None

    # ---------- results ----------
    def save_result(self, run_id: str, task: dict, response: dict | None, grade: dict, metrics: dict) -> None:
        """保存单题结果（task 定义 + /ask 响应 + 规则判分 + 过程指标）。"""
        resp = response or {}
        usage = resp.get("usage_summary") or {}
        detail = dict(grade)
        detail["process"] = metrics.get("process") or {}
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO results (
                    run_id, task_id, category, stress_type, difficulty, question, expected_path,
                    actual_intent, path, status, rule_passed, rule_score, rule_detail_json,
                    latency_ms, cost_cny, prompt_tokens, completion_tokens, llm_calls,
                    query_count, repair_rounds, first_round_correct, answer, sql, response_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, task_id) DO UPDATE SET
                    actual_intent=excluded.actual_intent, path=excluded.path, status=excluded.status,
                    rule_passed=excluded.rule_passed, rule_score=excluded.rule_score, rule_detail_json=excluded.rule_detail_json,
                    latency_ms=excluded.latency_ms, cost_cny=excluded.cost_cny, prompt_tokens=excluded.prompt_tokens,
                    completion_tokens=excluded.completion_tokens, llm_calls=excluded.llm_calls,
                    query_count=excluded.query_count, repair_rounds=excluded.repair_rounds,
                    first_round_correct=excluded.first_round_correct, answer=excluded.answer, sql=excluded.sql,
                    response_json=excluded.response_json, created_at=excluded.created_at
                """,
                (
                    run_id,
                    task["id"],
                    task.get("category"),
                    task.get("stress_type"),
                    task.get("difficulty"),
                    task.get("question"),
                    task.get("expected_path"),
                    metrics.get("actual_intent"),
                    metrics.get("path"),
                    metrics.get("status"),
                    1 if grade.get("passed") else 0,
                    float(grade.get("score") or 0.0),
                    _dumps(detail),
                    float(metrics.get("latency_ms") or 0.0),
                    float(metrics.get("cost_cny") or 0.0),
                    int(usage.get("prompt_tokens") or 0),
                    int(usage.get("completion_tokens") or 0),
                    int(usage.get("calls") or 0),
                    int(metrics.get("query_count") or 0),
                    int(metrics.get("repair_rounds") or 0),
                    1 if metrics.get("first_round_correct") else 0,
                    resp.get("answer"),
                    resp.get("sql"),
                    _dumps(resp),
                    _now(),
                ),
            )

    def get_results(self, run_id: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM results WHERE run_id = ? ORDER BY id", (run_id,)
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["rule_detail"] = json.loads(d.pop("rule_detail_json") or "{}")
            d["response"] = json.loads(d.pop("response_json") or "{}")
            out.append(d)
        return out

    def get_result(self, run_id: str, task_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM results WHERE run_id = ? AND task_id = ?", (run_id, task_id)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["rule_detail"] = json.loads(d.pop("rule_detail_json") or "{}")
        d["response"] = json.loads(d.pop("response_json") or "{}")
        return d

    # ---------- traces ----------
    def add_trace_steps(self, run_id: str, task_id: str, steps: list[dict]) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM traces WHERE run_id = ? AND task_id = ?", (run_id, task_id))
            for i, st in enumerate(steps or [], 1):
                conn.execute(
                    "INSERT INTO traces (run_id, task_id, step_no, step_name, ts, data_json) VALUES (?, ?, ?, ?, ?, ?)",
                    (run_id, task_id, i, st.get("step") or st.get("step_name"), st.get("ts"), _dumps(st.get("data", st))),
                )

    def get_traces(self, run_id: str, task_id: str | None = None) -> list[dict]:
        with self._connect() as conn:
            if task_id:
                rows = conn.execute(
                    "SELECT * FROM traces WHERE run_id = ? AND task_id = ? ORDER BY step_no", (run_id, task_id)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM traces WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()
        return [dict(r) for r in rows]

    # ---------- judge scores ----------
    def save_judge(self, run_id: str, task_id: str, judge_type: str, result: dict) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO judge_scores (run_id, task_id, judge_type, judge_model, rubric_version, overall_score, passed, dimensions_json, rationale, raw_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, task_id, judge_type) DO UPDATE SET
                    judge_model=excluded.judge_model, rubric_version=excluded.rubric_version, overall_score=excluded.overall_score,
                    passed=excluded.passed, dimensions_json=excluded.dimensions_json, rationale=excluded.rationale,
                    raw_json=excluded.raw_json, created_at=excluded.created_at
                """,
                (
                    run_id,
                    task_id,
                    judge_type,
                    result.get("judge_model"),
                    result.get("rubric_version"),
                    float(result.get("overall_score") or 0.0),
                    1 if result.get("passed") else 0,
                    _dumps(result.get("dimensions") or {}),
                    result.get("rationale"),
                    _dumps(result.get("raw") or {}),
                    _now(),
                ),
            )

    def get_judges(self, run_id: str, judge_type: str | None = None) -> list[dict]:
        with self._connect() as conn:
            if judge_type:
                rows = conn.execute(
                    "SELECT * FROM judge_scores WHERE run_id = ? AND judge_type = ? ORDER BY task_id",
                    (run_id, judge_type),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM judge_scores WHERE run_id = ? ORDER BY task_id, judge_type", (run_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["dimensions"] = json.loads(d.pop("dimensions_json") or "{}")
            d["raw"] = json.loads(d.pop("raw_json") or "{}")
            out.append(d)
        return out
