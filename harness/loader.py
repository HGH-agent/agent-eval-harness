"""读取 JSONL 任务集。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from .schema import TaskCase


def iter_jsonl(path: str | Path) -> Iterator[dict]:
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as e:  # noqa: PERF203
                raise ValueError(f"{path}:{lineno} 不是合法 JSON: {e}") from e


def load_tasks(path: str | Path) -> list[TaskCase]:
    """加载并校验任务集，任一用例不合法即抛错（早失败优于跑一半才发现）。"""
    return [TaskCase.model_validate(item) for item in iter_jsonl(path)]
