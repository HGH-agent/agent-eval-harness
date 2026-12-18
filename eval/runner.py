"""阶段 5.2：评测执行器 —— 调 /ask、抓取 /traces/{request_id} 完整轨迹、规则判分 → SQLite。"""
import json
import time
import urllib.error
import urllib.request
from datetime import datetime

from .graders import grade_and_metrics
from .store import EvalStore


class ApiClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8000", timeout: int = 180):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _call(self, method: str, path: str, payload: dict | None = None, timeout: int | None = None):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            self.base_url + path, data=data, method=method, headers={"Content-Type": "application/json"}
        )
        try:
            with self.opener.open(req, timeout=timeout or self.timeout) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:500]
            try:
                parsed = json.loads(body)
            except Exception:  # noqa: BLE001
                parsed = {"detail": body}
            return exc.code, parsed

    def health(self) -> tuple[int, dict]:
        return self._call("GET", "/health", timeout=10)

    def ask(self, question: str) -> tuple[int, dict]:
        return self._call("POST", "/ask", {"question": question})

    def get_trace(self, request_id: str) -> dict | None:
        try:
            status, body = self._call("GET", f"/traces/{request_id}", timeout=15)
            return body if status == 200 else None
        except Exception:  # noqa: BLE001
            return None


def run_one_task(client: ApiClient, store: EvalStore, run_id: str, task: dict) -> dict:
    t0 = time.perf_counter()
    http_status, response = client.ask(task["question"])
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    if http_status != 200 or not isinstance(response, dict):
        response = {
            "status": "http_error",
            "answer": f"HTTP {http_status}: {str(response)[:300]}",
            "error_message": f"HTTP {http_status}",
            "result": None,
            "attempts": [],
            "intent": {},
            "retrieval": {},
            "usage_summary": {},
            "cost_cny": 0.0,
        }
    grade, metrics = grade_and_metrics(task, response)
    metrics["latency_ms"] = latency_ms
    metrics["cost_cny"] = float(response.get("cost_cny") or 0.0)
    metrics["prompt_tokens"] = int((response.get("usage_summary") or {}).get("prompt_tokens") or 0)
    metrics["completion_tokens"] = int((response.get("usage_summary") or {}).get("completion_tokens") or 0)
    metrics["llm_calls"] = int((response.get("usage_summary") or {}).get("calls") or 0)
    store.save_result(run_id, task, response, grade, metrics)

    # 完整轨迹：优先从 /traces/{request_id} 取（含每步输入输出、SQL、工具调用、耗时、usage），失败则用响应内信息兜底
    steps: list[dict] = []
    request_id = response.get("request_id")
    if request_id:
        trace = client.get_trace(request_id)
        if trace and trace.get("steps"):
            steps = trace["steps"]
    if not steps:
        steps = [
            {"step": "receive", "data": {"question": task["question"]}},
            {"step": "response_summary", "data": {"status": response.get("status"), "sql": response.get("sql"), "answer": (response.get("answer") or "")[:300]}},
        ]
    if not any((s.get("step") == "usage") for s in steps):
        steps.append({"step": "usage", "data": {"usage_summary": response.get("usage_summary"), "cost_cny": response.get("cost_cny")}})
    store.add_trace_steps(run_id, task["id"], steps)

    return {
        "task_id": task["id"],
        "category": task.get("category"),
        "passed": grade["passed"],
        "score": grade["score"],
        "reason": grade.get("reason"),
        "latency_ms": latency_ms,
        "cost_cny": metrics["cost_cny"],
        "query_count": metrics.get("query_count", 0),
        "status": response.get("status"),
        "answer_preview": (response.get("answer") or "")[:120],
    }


def run_eval(
    tasks: list[dict],
    *,
    store: EvalStore,
    run_id: str,
    label: str,
    base_url: str = "http://127.0.0.1:8000",
    tasks_file: str = "",
    config: dict | None = None,
    sleep: float = 0.2,
    resume: bool = False,
    progress_cb=None,
) -> dict:
    """执行任务集，结果逐题写入 SQLite。返回 {run_id, total, done, skipped}。"""
    client = ApiClient(base_url)
    existing = {r["task_id"] for r in store.get_results(run_id)} if resume else set()
    if not resume or store.get_run(run_id) is None:
        store.create_run(
            run_id,
            label=label,
            base_url=base_url,
            tasks_file=tasks_file,
            config=config or {},
            total_tasks=len(tasks),
        )
    done = 0
    skipped = 0
    t_start = time.perf_counter()
    for i, task in enumerate(tasks, 1):
        if task["id"] in existing:
            skipped += 1
            continue
        rec = run_one_task(client, store, run_id, task)
        done += 1
        store.update_run_progress(run_id, skipped + done)
        if progress_cb:
            progress_cb(i, len(tasks), rec)
        if sleep > 0 and i < len(tasks):
            time.sleep(sleep)
    store.finish_run(run_id, status="finished")
    return {"run_id": run_id, "total": len(tasks), "done": done, "skipped": skipped, "elapsed_s": round(time.perf_counter() - t_start, 1)}


def make_run_id(label: str = "run") -> str:
    return f"{label}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
