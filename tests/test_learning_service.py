"""Validation and deterministic scoring tests for fused learning services."""

import pytest
from pydantic import ValidationError

from open_notebook.learning_service import (
    LearningMapPayload,
    score_objective,
)


def test_learning_map_rejects_unknown_edge_endpoint() -> None:
    with pytest.raises(ValidationError, match="known nodes"):
        LearningMapPayload.model_validate(
            {
                "summary": "Map",
                "nodes": [
                    {"id": f"n{i}", "title": f"N{i}", "summary": "S", "level": i % 4}
                    for i in range(4)
                ],
                "edges": [
                    {"source": "n0", "target": "missing", "relationship": "related"}
                ],
                "strategies": ["one", "two", "three"],
            }
        )


def test_multiple_choice_scoring_ignores_order_and_whitespace() -> None:
    result = score_objective(
        "multiple_choice", ["Alpha", "Beta"], [" beta ", "ALPHA"], 10
    )

    assert result["is_correct"] is True
    assert result["score"] == 10


def test_fill_blank_scoring_accepts_equivalent_answer() -> None:
    result = score_objective(
        "fill_blank", {"accepted": ["向量空间", "线性空间"]}, " 线性 空间 ", 5
    )

    assert result["is_correct"] is True


def test_true_false_scoring_understands_chinese_false() -> None:
    result = score_objective("true_false", False, "错误", 2)

    assert result["is_correct"] is True

