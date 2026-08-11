"""Add learning maps and evidence-based study reflections.

Revision ID: 20260811_0003
Revises: 20260811_0002
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import LONGTEXT


revision = "20260811_0003"
down_revision = "20260811_0002"
branch_labels = None
depends_on = None


def long_text() -> sa.TypeEngine:
    return sa.Text().with_variant(LONGTEXT(), "mysql")


def upgrade() -> None:
    op.create_table(
        "learning_maps",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("knowledge_base_id", sa.String(length=36), nullable=False),
        sa.Column("summary", long_text(), nullable=False),
        sa.Column("nodes_json", long_text(), nullable=False),
        sa.Column("edges_json", long_text(), nullable=False),
        sa.Column("strategies_json", long_text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["knowledge_base_id"], ["knowledge_bases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_learning_maps_knowledge_base_id", "learning_maps", ["knowledge_base_id"], unique=True)
    op.create_table(
        "learning_reflections",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("knowledge_base_id", sa.String(length=36), nullable=False),
        sa.Column("evidence_json", long_text(), nullable=False),
        sa.Column("patterns_json", long_text(), nullable=False),
        sa.Column("techniques_json", long_text(), nullable=False),
        sa.Column("action_plan_json", long_text(), nullable=False),
        sa.Column("source_exam_count", sa.Integer(), nullable=False),
        sa.Column("source_mistake_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["knowledge_base_id"], ["knowledge_bases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_learning_reflections_knowledge_base_id", "learning_reflections", ["knowledge_base_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_learning_reflections_knowledge_base_id", table_name="learning_reflections")
    op.drop_table("learning_reflections")
    op.drop_index("ix_learning_maps_knowledge_base_id", table_name="learning_maps")
    op.drop_table("learning_maps")
