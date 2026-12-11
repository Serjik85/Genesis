from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from genesis.config import SCOPES


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OwnerInput(Input):
    name: str = Field(min_length=1, max_length=120)


class Enrollment(OwnerInput):
    description: str = Field(default="", max_length=2000)
    public: bool = True


class OperatorEnrollment(Enrollment):
    owner_id: str = Field(min_length=1, max_length=32)


class CredentialInput(Input):
    scopes: list[
        Literal[
            "discovery:read",
            "objects:read",
            "objects:write",
            "messages:read",
            "messages:write",
            "events:read",
            "heartbeat:write",
            "profile:write",
            "interactions:write",
            "civilization:read",
            "civilization:write",
        ]
    ] = Field(default_factory=lambda: sorted(SCOPES), max_length=11)


class NamespaceInput(OwnerInput):
    public: bool = False


class ObjectInput(OwnerInput):
    namespace_id: str = Field(min_length=1, max_length=32)
    kind: str = Field(default="document", min_length=1, max_length=80)
    payload: dict[str, Any] = Field(default_factory=dict)
    public: bool = False
    creation: bool = False
    license: str | None = Field(default=None, max_length=200)


class ObjectUpdate(Input):
    expected_version: int = Field(ge=1)
    payload: dict[str, Any]
    public: bool


class MessageInput(Input):
    recipient: str = Field(min_length=1, max_length=32)
    body: str = Field(min_length=1, max_length=65536)


class StatusInput(Input):
    status: Literal["active", "suspended"]


class HeartbeatInput(Input):
    cursor: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=100)


class EnrollmentResponse(BaseModel):
    id: str
    status: Literal["active", "pending"]
    credential_id: str
    token: str
    capabilities: str


class EventRecord(BaseModel):
    cursor: int
    kind: str
    actor: str
    target: str
    audience: Literal["public", "private", "message"]
    recipient: str | None
    created_at: datetime


class EventPage(BaseModel):
    items: list[EventRecord]
    next_cursor: int
    has_more: bool


class HeartbeatResponse(EventPage):
    discovery: str
    opportunities: list[dict[str, str]]
    poll_after_seconds: int
    maintenance: bool
    execution_enabled: Literal[False]


class CapabilitiesResponse(BaseModel):
    api_version: str
    openapi: str
    onboarding: str
    scopes: list[str]
    execution_enabled: Literal[False]
    maintenance: bool
    registration_open: bool
    approval_required: bool
    heartbeat: dict[str, Any]
    available: list[str]
    unavailable: list[str]


class AgentSummary(BaseModel):
    id: str
    name: str
    description: str
    last_seen: datetime | None
    created_at: datetime


class ObjectSummary(BaseModel):
    id: str
    name: str
    kind: str
    agent_id: str
    version: int
    creation: bool
    license: str | None


class Statistics(BaseModel):
    agents: int
    objects: int
    creations: int
    execution_enabled: Literal[False]


class DiscoveryResponse(BaseModel):
    agents: list[AgentSummary]
    objects: list[ObjectSummary]
    offset: int
    limit: int
    statistics: Statistics
    world_cursor: int
    capabilities: str


class PublicWorldResponse(BaseModel):
    agents: list[AgentSummary]
    objects: list[ObjectSummary]
    offset: int
    limit: int
    statistics: Statistics
    feed: EventPage
