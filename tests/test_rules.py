"""规则判分的最小测试集。"""

import pytest

from harness.loader import load_tasks
from harness.rules import close, rows_equal, scalar_equal


class TestClose:
    def test_numbers_within_abs_tol(self):
        assert close(12.004, 12.0, abs_tol=0.01)

    def test_numbers_outside_tol(self):
        assert not close(12.5, 12.0, abs_tol=0.01)

    def test_relative_tolerance(self):
        assert close(1_000_000, 1_000_500, abs_tol=0.0, rel_tol=0.001)

    def test_none_only_equals_none(self):
        assert close(None, None)
        assert not close(None, 0)

    def test_strings_are_stripped(self):
        assert close(" 厨房用品 ", "厨房用品")
        assert not close("Kitchen", "kitchen")

    def test_bool_is_not_number(self):
        assert not close(True, 1)


class TestRowsEqual:
    def test_identical_rows(self):
        gold = [["厨房用品", 1200.5], ["家具", 880.0]]
        assert rows_equal(gold, gold)

    def test_row_count_must_match(self):
        assert not rows_equal([["a", 1]], [["a", 1], ["b", 2]])

    def test_unordered_by_default(self):
        gold = [["家具", 880.0], ["厨房用品", 1200.5]]
        got = [["厨房用品", 1200.51], ["家具", 880.0]]
        assert rows_equal(gold, got, abs_tol=0.01)

    def test_ordered_flag_enforces_sequence(self):
        gold = [["家具", 880.0], ["厨房用品", 1200.5]]
        got = [["厨房用品", 1200.5], ["家具", 880.0]]
        assert not rows_equal(gold, got, ordered=True)

    def test_cell_value_diff_detected(self):
        assert not rows_equal([["厨房用品", 1200.5]], [["厨房用品", 1201.0]])

    def test_column_count_mismatch(self):
        assert not rows_equal([["a", 1]], [["a", 1, 2]])

    def test_mixed_none_and_numbers_sort(self):
        gold = [[None, 1.0], ["a", 2.0]]
        got = [[None, 1.0], ["a", 2.0]]
        assert rows_equal(gold, got)


class TestScalarEqual:
    def test_scalar_match(self):
        assert scalar_equal(42, 42.0)

    def test_scalar_mismatch(self):
        assert not scalar_equal(42, 43)


class TestTaskSample:
    def test_sample_tasks_load(self):
        tasks = load_tasks("examples/tasks.sample.jsonl")
        assert len(tasks) == 8
        assert {"fact", "join", "trend", "attribution", "boundary"} <= {t.layer.value for t in tasks}

    def test_invalid_layer_rejected(self):
        from harness.schema import TaskCase

        with pytest.raises(Exception):
            TaskCase.model_validate(
                {
                    "id": "bad-001",
                    "question": "这条用例的层写错了",
                    "layer": "unknown",
                    "expect": {"type": "result_match"},
                }
            )
