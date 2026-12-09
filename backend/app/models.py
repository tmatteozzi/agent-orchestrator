import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Orchestrator(Base):
    __tablename__ = "orchestrators"
    __table_args__ = (UniqueConstraint("user_id", name="uq_orchestrators_user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FlowNode(Base):
    __tablename__ = "flow_nodes"
    __table_args__ = (
        CheckConstraint(
            "color IS NULL OR color IN ('red','orange','yellow','green','teal','blue','purple','pink')",
            name="ck_flow_nodes_color",
        ),
    )

    orchestrator_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("orchestrators.id", ondelete="CASCADE"), primary_key=True
    )
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    area: Mapped[str | None] = mapped_column(String(32))
    title: Mapped[str | None] = mapped_column(String(200))
    position_x: Mapped[float] = mapped_column(Float, nullable=False)
    position_y: Mapped[float] = mapped_column(Float, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    color: Mapped[str | None] = mapped_column(String(16))


class FlowEdge(Base):
    __tablename__ = "flow_edges"
    __table_args__ = (
        ForeignKeyConstraint(
            ["orchestrator_id", "source"],
            ["flow_nodes.orchestrator_id", "flow_nodes.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["orchestrator_id", "target"],
            ["flow_nodes.orchestrator_id", "flow_nodes.id"],
            ondelete="CASCADE",
        ),
    )

    orchestrator_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("orchestrators.id", ondelete="CASCADE"), primary_key=True
    )
    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    target: Mapped[str] = mapped_column(String(100), nullable=False)
    source_handle: Mapped[str | None] = mapped_column(String(64))
    target_handle: Mapped[str | None] = mapped_column(String(64))


class Skill(Base):
    __tablename__ = "skills"
    __table_args__ = (
        ForeignKeyConstraint(
            ["orchestrator_id", "node_id"],
            ["flow_nodes.orchestrator_id", "flow_nodes.id"],
            ondelete="CASCADE",
        ),
        Index("ix_skills_orchestrator_id_node_id", "orchestrator_id", "node_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    orchestrator_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    node_id: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class OrgContext(Base):
    """Shared organization memory: one Markdown document per section.

    `key` is "org" (general profile) or an area id (bm, marketing, ...). Runs read
    every section into the node prompts and write back what each node decided.
    """

    __tablename__ = "org_context"
    __table_args__ = (
        CheckConstraint("source IN ('manual','ai')", name="ck_org_context_source"),
    )

    orchestrator_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("orchestrators.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    # Chat whose run last wrote this section (None = edited by hand / chat deleted).
    chat_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("chats.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Chat(Base):
    __tablename__ = "chats"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    chat_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("chats.id", ondelete="CASCADE"), index=True, nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str | None] = mapped_column(String(200))
    area: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Run(Base):
    """One orchestrator run: the evaluation record (thesis C1–C3).

    Holds what the orchestrator planned (and whether the keyword fallback was used),
    timings, final status and the model, so metrics never depend on chat text.
    """

    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("status IN ('running','completed','error')", name="ck_runs_status"),
        CheckConstraint(
            "plan_source IS NULL OR plan_source IN ('model','reply','fallback','explicit','mock')",
            name="ck_runs_plan_source",
        ),
        Index("ix_runs_orchestrator_id_started_at", "orchestrator_id", "started_at"),
        Index("ix_runs_chat_id", "chat_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    orchestrator_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("orchestrators.id", ondelete="CASCADE"), nullable=False
    )
    chat_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("chats.id", ondelete="SET NULL")
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # Task bank id and repetition (None for ordinary runs).
    bank_task_id: Mapped[str | None] = mapped_column(String(32))
    repetition: Mapped[int | None] = mapped_column(Integer)
    # False = evaluation mode: the shared memory is not curated after the run.
    persist_context: Mapped[bool] = mapped_column(Boolean, nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)  # configured
    model_reported: Mapped[str | None] = mapped_column(String(100))  # as the API reported it
    # Fingerprints of the control variables: same hash = same team / same memory.
    graph_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # model: valid plan from the model; reply: the model answered without assigning;
    # fallback: unusable model output, keyword routing; explicit: node_ids given; mock.
    plan_source: Mapped[str | None] = mapped_column(String(16))
    plan_reason: Mapped[str | None] = mapped_column(Text)
    plan_raw: Mapped[str | None] = mapped_column(Text)
    reply: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    error: Mapped[str | None] = mapped_column(Text)
    # Human intervention after the task was submitted (follow-up, reformulation...).
    intervention: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    planned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RunNode(Base):
    """A node the orchestrator assigned in a run, in execution order."""

    __tablename__ = "run_nodes"

    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    node_id: Mapped[str] = mapped_column(String(100), nullable=False)
    area: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # Node it hangs from ("orchestrator" = area lead).
    parent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    task: Mapped[str | None] = mapped_column(Text)
    output: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
