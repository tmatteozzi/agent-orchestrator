import math
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class RegisterOut(TokenOut):
    user: UserOut


class PositionIn(BaseModel):
    x: float
    y: float

    @field_validator("x", "y")
    @classmethod
    def finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("not finite")
        return v


NodeColor = Literal["red", "orange", "yellow", "green", "teal", "blue", "purple", "pink"]


class NodeIn(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    type: Literal["orchestrator", "subdiscipline"]
    area: str | None = Field(default=None, max_length=32)
    title: str | None = Field(default=None, max_length=200)
    color: NodeColor | None = None
    position: PositionIn


class EdgeIn(BaseModel):
    id: str = Field(min_length=1, max_length=255)
    source: str = Field(min_length=1, max_length=100)
    target: str = Field(min_length=1, max_length=100)
    source_handle: str | None = Field(default=None, max_length=64)
    target_handle: str | None = Field(default=None, max_length=64)


class GraphIn(BaseModel):
    nodes: list[NodeIn] = Field(max_length=500)
    edges: list[EdgeIn] = Field(max_length=2000)


class SkillIn(BaseModel):
    name: Name = Field(max_length=200)
    content: str = Field(min_length=1)


class SkillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    node_id: str
    name: str
    content: str
    created_at: datetime


class NodeOut(NodeIn):
    skills: list[SkillOut]


class EdgeOut(EdgeIn):
    pass


class OrchestratorOut(BaseModel):
    id: uuid.UUID
    updated_at: datetime
    nodes: list[NodeOut]
    edges: list[EdgeOut]


class MessageIn(BaseModel):
    role: Literal["user", "orchestrator", "discipline"]
    content: str = Field(min_length=1, max_length=20000)
    label: str | None = Field(default=None, max_length=200)
    area: str | None = Field(default=None, max_length=32)
    status: Literal["working", "done"] | None = None


class MessageOut(MessageIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    position: int
    created_at: datetime


class ChatCreateIn(BaseModel):
    title: Name = Field(max_length=500)
    messages: list[MessageIn] = Field(default_factory=list, max_length=200)


class ChatPatchIn(BaseModel):
    title: Name = Field(max_length=500)


class ChatSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ChatOut(ChatSummaryOut):
    messages: list[MessageOut]


class ContextIn(BaseModel):
    content: Name = Field(max_length=6000)


class ContextOut(BaseModel):
    key: str
    title: str
    content: str
    source: Literal["manual", "ai"]
    chat_id: uuid.UUID | None
    updated_at: datetime


class RunIn(BaseModel):
    message: Name = Field(max_length=20000)
    chat_id: uuid.UUID | None = None
    node_ids: list[str] | None = Field(default=None, max_length=50)
    # Evaluation: False keeps the shared memory untouched, so every run of the task
    # bank starts from the same context.
    persist_context: bool = True
    bank_task_id: str | None = Field(
        default=None, min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$"
    )
    repetition: int | None = Field(default=None, ge=1, le=100)


class RunNodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    node_id: str
    area: str
    title: str
    parent_id: str
    task: str | None
    output: str | None
    started_at: datetime | None
    finished_at: datetime | None


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chat_id: uuid.UUID | None
    message: str
    bank_task_id: str | None
    repetition: int | None
    persist_context: bool
    provider: str
    model: str
    model_reported: str | None
    graph_hash: str
    context_hash: str
    plan_source: Literal["model", "reply", "fallback", "explicit", "mock"] | None
    plan_reason: str | None
    plan_raw: str | None
    reply: str | None
    summary: str | None
    status: Literal["running", "completed", "error"]
    error: str | None
    intervention: bool
    started_at: datetime
    planned_at: datetime | None
    finished_at: datetime | None
    nodes: list[RunNodeOut] = Field(default_factory=list)


class RunPatchIn(BaseModel):
    intervention: bool


class AiConfigOut(BaseModel):
    provider: str
    model: str


# --- "Crear con IA" (orchestrator builder) ---


class BuilderNode(BaseModel):
    # Short id inside the proposal; `parent` is another node's key (None = the orchestrator).
    key: str = Field(min_length=1, max_length=40)
    parent: str | None = Field(default=None, max_length=40)
    area: str = Field(max_length=32)
    title: str = Field(max_length=200)
    color: NodeColor | None = None
    purpose: str = Field(default="", max_length=500)
    skill: str | None = Field(default=None, max_length=8000)


class BuilderProposal(BaseModel):
    name: str = Field(max_length=120)
    summary: str = Field(default="", max_length=500)
    nodes: list[BuilderNode] = Field(min_length=1, max_length=14)


class BuilderMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=20000)
    # Assistant turns carry back the proposal they made, so the model can revise it.
    proposal: BuilderProposal | None = None


class BuilderIn(BaseModel):
    messages: list[BuilderMessage] = Field(min_length=1, max_length=60)


class BuilderOut(BaseModel):
    reply: str
    proposal: BuilderProposal | None = None
