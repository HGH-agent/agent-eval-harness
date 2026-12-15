"""规则判分：结果集比对与数值容差。

只有客观题用规则判分；主观题（归因质量、建议质量）走模型判分 + 人工抽检。
"""

from __future__ import annotations

from numbers import Real
from typing import Any, Sequence


def _is_number(v: Any) -> bool:
    return isinstance(v, Real) and not isinstance(v, bool)


def _key(v: Any) -> tuple[int, Any]:
    """排序用的稳定键，避免 None 与数值/字符串混排时抛 TypeError。"""
    if v is None:
        return (0, 0)
    if _is_number(v):
        return (1, float(v))
    return (2, str(v).strip())


def close(a: Any, b: Any, abs_tol: float = 0.01, rel_tol: float = 0.0) -> bool:
    """两个标量是否相等：数值容差比较，字符串去首尾空白，None 只等于 None。"""
    if isinstance(a, bool) or isinstance(b, bool):
        # bool 是 int 的子类，必须先拦掉，否则 True == 1 会误判为相等
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if _is_number(a) and _is_number(b):
        return abs(float(a) - float(b)) <= max(abs_tol, rel_tol * max(abs(a), abs(b)))
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, str) and isinstance(b, str):
        return a.strip() == b.strip()
    return a == b


def _as_rows(data: Sequence[Any]) -> list[list[Any]]:
    """把「行列表」或「标量列表」统一成 rows。"""
    rows: list[list[Any]] = []
    for item in data:
        if isinstance(item, (list, tuple)):
            rows.append(list(item))
        else:
            rows.append([item])
    return rows


def rows_equal(
    gold: Sequence[Any],
    got: Sequence[Any],
    *,
    abs_tol: float = 0.01,
    rel_tol: float = 0.0,
    ordered: bool = False,
) -> bool:
    """比对两份结果集。

    - 默认集合语义（无排序要求），``ordered=True`` 时按行序比对；
    - 单元格逐列比较，数值按容差，字符串去空白；
    - 先比行数，行数不同直接不通过。
    """
    g_rows, r_rows = _as_rows(gold), _as_rows(got)
    if len(g_rows) != len(r_rows):
        return False

    def same_row(a: list[Any], b: list[Any]) -> bool:
        return len(a) == len(b) and all(
            close(x, y, abs_tol=abs_tol, rel_tol=rel_tol) for x, y in zip(a, b)
        )

    if ordered:
        return all(same_row(a, b) for a, b in zip(g_rows, r_rows))

    g_sorted = sorted(g_rows, key=lambda r: tuple(_key(v) for v in r))
    r_sorted = sorted(r_rows, key=lambda r: tuple(_key(v) for v in r))
    return all(same_row(a, b) for a, b in zip(g_sorted, r_sorted))


def scalar_equal(gold: Any, got: Any, *, abs_tol: float = 0.01, rel_tol: float = 0.0) -> bool:
    """标量答案比对（如「上周订单量」）。"""
    return close(gold, got, abs_tol=abs_tol, rel_tol=rel_tol)
