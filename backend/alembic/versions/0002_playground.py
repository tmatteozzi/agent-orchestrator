"""playground: orchestrators, graph, skills, chats

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-16
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _now() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "orchestrators",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        _now(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", name="uq_orchestrators_user_id"),
    )
    op.create_table(
        "flow_nodes",
        sa.Column("orchestrator_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.String(100), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("area", sa.String(32)),
        sa.Column("title", sa.String(200)),
        sa.Column("position_x", sa.Float(), nullable=False),
        sa.Column("position_y", sa.Float(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("orchestrator_id", "id"),
        sa.ForeignKeyConstraint(["orchestrator_id"], ["orchestrators.id"], ondelete="CASCADE"),
    )
    op.create_table(
        "flow_edges",
        sa.Column("orchestrator_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.String(255), nullable=False),
        sa.Column("source", sa.String(100), nullable=False),
        sa.Column("target", sa.String(100), nullable=False),
        sa.Column("source_handle", sa.String(64)),
        sa.Column("target_handle", sa.String(64)),
        sa.PrimaryKeyConstraint("orchestrator_id", "id"),
        sa.ForeignKeyConstraint(["orchestrator_id"], ["orchestrators.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["orchestrator_id", "source"],
            ["flow_nodes.orchestrator_id", "flow_nodes.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["orchestrator_id", "target"],
            ["flow_nodes.orchestrator_id", "flow_nodes.id"],
            ondelete="CASCADE",
        ),
    )
    op.create_table(
        "skills",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("orchestrator_id", sa.Uuid(), nullable=False),
        sa.Column("node_id", sa.String(100), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        _now(),
        sa.ForeignKeyConstraint(
            ["orchestrator_id", "node_id"],
            ["flow_nodes.orchestrator_id", "flow_nodes.id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_skills_orchestrator_id_node_id", "skills", ["orchestrator_id", "node_id"])
    op.create_table(
        "chats",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        _now(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_chats_user_id", "chats", ["user_id"])
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("chat_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("label", sa.String(200)),
        sa.Column("area", sa.String(32)),
        sa.Column("status", sa.String(20)),
        _now(),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_chat_messages_chat_id", "chat_messages", ["chat_id"])


def downgrade() -> None:
    op.drop_index("ix_chat_messages_chat_id", table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index("ix_chats_user_id", table_name="chats")
    op.drop_table("chats")
    op.drop_index("ix_skills_orchestrator_id_node_id", table_name="skills")
    op.drop_table("skills")
    op.drop_table("flow_edges")
    op.drop_table("flow_nodes")
    op.drop_table("orchestrators")
