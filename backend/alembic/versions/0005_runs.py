"""runs: evaluation record of every orchestrator run

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("orchestrator_id", sa.Uuid(), nullable=False),
        sa.Column("chat_id", sa.Uuid(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("bank_task_id", sa.String(32), nullable=True),
        sa.Column("repetition", sa.Integer(), nullable=True),
        sa.Column("persist_context", sa.Boolean(), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("model_reported", sa.String(100), nullable=True),
        sa.Column("graph_hash", sa.String(64), nullable=False),
        sa.Column("context_hash", sa.String(64), nullable=False),
        sa.Column("plan_source", sa.String(16), nullable=True),
        sa.Column("plan_reason", sa.Text(), nullable=True),
        sa.Column("plan_raw", sa.Text(), nullable=True),
        sa.Column("reply", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("intervention", sa.Boolean(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("planned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["orchestrator_id"], ["orchestrators.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], ondelete="SET NULL"),
        sa.CheckConstraint("status IN ('running','completed','error')", name="ck_runs_status"),
        sa.CheckConstraint(
            "plan_source IS NULL OR plan_source IN ('model','reply','fallback','explicit','mock')",
            name="ck_runs_plan_source",
        ),
    )
    op.create_index(
        "ix_runs_orchestrator_id_started_at", "runs", ["orchestrator_id", "started_at"]
    )
    op.create_index("ix_runs_chat_id", "runs", ["chat_id"])
    op.create_table(
        "run_nodes",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("node_id", sa.String(100), nullable=False),
        sa.Column("area", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("parent_id", sa.String(100), nullable=False),
        sa.Column("task", sa.Text(), nullable=True),
        sa.Column("output", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("run_id", "position"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], ondelete="CASCADE"),
    )


def downgrade() -> None:
    op.drop_table("run_nodes")
    op.drop_index("ix_runs_chat_id", table_name="runs")
    op.drop_index("ix_runs_orchestrator_id_started_at", table_name="runs")
    op.drop_table("runs")
