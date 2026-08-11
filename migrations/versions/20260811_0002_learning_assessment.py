"""Add learning plans, assessments, mistakes, and reinforcement.

Revision ID: 20260811_0002
Revises: 20260811_0001
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision: str = "20260811_0002"
down_revision: Union[str, None] = "20260811_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def long_text() -> sa.TypeEngine:
    return sa.Text().with_variant(mysql.LONGTEXT(), "mysql")


def upgrade() -> None:
    op.create_table(
        "learning_topics",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("knowledge_base_id", sa.String(36), sa.ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("summary", long_text(), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("mastery_score", sa.Integer(), nullable=False),
        sa.Column("source_titles_json", long_text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("status IN ('not_started', 'learning', 'needs_review', 'mastered')", name="ck_learning_topics_status"),
        sa.CheckConstraint("mastery_score >= 0 AND mastery_score <= 100", name="ck_learning_topics_mastery"),
        sa.UniqueConstraint("knowledge_base_id", "order_index", name="uq_learning_topics_order"),
    )
    op.create_index("ix_learning_topics_knowledge_base_id", "learning_topics", ["knowledge_base_id"])
    op.create_table(
        "exams",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("knowledge_base_id", sa.String(36), sa.ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("config_json", long_text(), nullable=False),
        sa.Column("total_points", sa.Float(), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("status IN ('in_progress', 'submitted')", name="ck_exams_status"),
    )
    op.create_index("ix_exams_knowledge_base_id", "exams", ["knowledge_base_id"])
    op.create_index("ix_exams_kb_created", "exams", ["knowledge_base_id", "created_at"])
    op.create_table(
        "questions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("topic_id", sa.String(36), sa.ForeignKey("learning_topics.id", ondelete="SET NULL"), nullable=True),
        sa.Column("topic_title", sa.String(160), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("question_type", sa.String(30), nullable=False),
        sa.Column("difficulty", sa.String(20), nullable=False),
        sa.Column("prompt", long_text(), nullable=False),
        sa.Column("options_json", long_text(), nullable=False),
        sa.Column("answer_json", long_text(), nullable=False),
        sa.Column("rubric_json", long_text(), nullable=False),
        sa.Column("explanation", long_text(), nullable=False),
        sa.Column("source_title", sa.String(180), nullable=False),
        sa.Column("points", sa.Float(), nullable=False),
        sa.CheckConstraint("question_type IN ('single_choice', 'multiple_choice', 'true_false', 'fill_blank', 'short_answer', 'essay')", name="ck_questions_type"),
        sa.CheckConstraint("difficulty IN ('easy', 'medium', 'hard')", name="ck_questions_difficulty"),
        sa.UniqueConstraint("exam_id", "order_index", name="uq_questions_exam_order"),
    )
    op.create_index("ix_questions_exam_id", "questions", ["exam_id"])
    op.create_index("ix_questions_topic_id", "questions", ["topic_id"])
    op.create_table(
        "exam_answers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("exam_id", sa.String(36), sa.ForeignKey("exams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("response_json", long_text(), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("feedback", long_text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("graded_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("exam_id", "question_id", name="uq_exam_answers_question"),
    )
    op.create_index("ix_exam_answers_exam_id", "exam_answers", ["exam_id"])
    op.create_index("ix_exam_answers_question_id", "exam_answers", ["question_id"])
    op.create_table(
        "mistakes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("knowledge_base_id", sa.String(36), sa.ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question_id", sa.String(36), sa.ForeignKey("questions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("topic_title", sa.String(160), nullable=False),
        sa.Column("prompt", long_text(), nullable=False),
        sa.Column("user_answer_json", long_text(), nullable=False),
        sa.Column("correct_answer_json", long_text(), nullable=False),
        sa.Column("analysis", long_text(), nullable=False),
        sa.Column("solution_one", long_text(), nullable=False),
        sa.Column("solution_two", long_text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("reinforcement_attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("mastered_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("status IN ('needs_review', 'mastered')", name="ck_mistakes_status"),
        sa.CheckConstraint("reinforcement_attempts >= 0 AND reinforcement_attempts <= 3", name="ck_mistakes_attempts"),
    )
    op.create_index("ix_mistakes_knowledge_base_id", "mistakes", ["knowledge_base_id"])
    op.create_index("ix_mistakes_question_id", "mistakes", ["question_id"], unique=True)
    op.create_index("ix_mistakes_kb_status", "mistakes", ["knowledge_base_id", "status"])
    op.create_table(
        "reinforcement_questions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("mistake_id", sa.String(36), sa.ForeignKey("mistakes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("question_type", sa.String(30), nullable=False),
        sa.Column("prompt", long_text(), nullable=False),
        sa.Column("options_json", long_text(), nullable=False),
        sa.Column("answer_json", long_text(), nullable=False),
        sa.Column("rubric_json", long_text(), nullable=False),
        sa.Column("difficulty", sa.String(20), nullable=False),
        sa.Column("points", sa.Float(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("user_answer_json", long_text(), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("feedback", long_text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("answered_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("question_type IN ('single_choice', 'multiple_choice', 'true_false', 'fill_blank', 'short_answer', 'essay')", name="ck_reinforcement_type"),
        sa.CheckConstraint("difficulty IN ('medium', 'hard')", name="ck_reinforcement_difficulty"),
        sa.CheckConstraint("status IN ('pending', 'correct', 'incorrect')", name="ck_reinforcement_status"),
        sa.UniqueConstraint("mistake_id", "attempt_number", name="uq_reinforcement_attempt"),
    )
    op.create_index("ix_reinforcement_questions_mistake_id", "reinforcement_questions", ["mistake_id"])


def downgrade() -> None:
    op.drop_table("reinforcement_questions")
    op.drop_table("mistakes")
    op.drop_table("exam_answers")
    op.drop_table("questions")
    op.drop_table("exams")
    op.drop_table("learning_topics")
