"""Contract tests for the notebook-scoped learning domain."""

from pathlib import Path

import pytest

from open_notebook.database.async_migrate import AsyncMigrationManager
from open_notebook.domain.learning import LearningQuestion, LearningTopic


def test_learning_migration_is_registered_and_reversible() -> None:
    manager = AsyncMigrationManager()

    assert len(manager.up_migrations) == len(manager.down_migrations)
    assert "DEFINE TABLE IF NOT EXISTS learning_topic" in manager.up_migrations[23].sql
    assert "DEFINE TABLE IF NOT EXISTS learning_exam" in manager.up_migrations[23].sql
    assert "REMOVE TABLE IF EXISTS learning_topic" in manager.down_migrations[23].sql


def test_learning_migration_carries_owner_scope_and_notebook_cleanup() -> None:
    sql = Path("open_notebook/database/migrations/24.surrealql").read_text()

    assert "owner ON TABLE notebook" in sql
    assert "owner ON TABLE learning_topic" in sql
    assert "notebook_learning_delete" in sql
    assert "idx_learning_answer_exam_question" in sql


def test_learning_topic_rejects_empty_text() -> None:
    with pytest.raises(ValueError, match="cannot be empty"):
        LearningTopic(
            notebook="notebook:test",
            title=" ",
            summary="Useful summary",
            position=0,
        )


def test_learning_question_rejects_invalid_points() -> None:
    with pytest.raises(ValueError, match="between 0 and 100"):
        LearningQuestion(
            notebook="notebook:test",
            exam="learning_exam:test",
            position=0,
            question_type="single_choice",
            topic="Vectors",
            prompt="Choose one",
            options=["A", "B"],
            answer="A",
            points=0,
        )

