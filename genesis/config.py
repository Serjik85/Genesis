"""Operator policy with non-configurable security ceilings."""

import os
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

HARD_BODY_BYTES = 2 * 1024 * 1024
SCOPES = frozenset(
    {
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
    }
)


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    storage_bytes: int = Field(default=10_485_760, ge=0, le=1_099_511_627_776)
    requests_per_minute: int = Field(default=120, ge=0, le=100_000)
    message_bytes: int = Field(default=8192, ge=0, le=65_536)
    artifact_bytes: int = Field(default=262_144, ge=0, le=1_048_576)
    execution_ms: int = Field(default=1000, ge=0, le=5000)
    memory_bytes: int = Field(default=67_108_864, ge=0, le=268_435_456)
    queue_size: int = Field(default=10, ge=0, le=1000)
    concurrent_executions: int = Field(default=1, ge=0, le=16)
    agents: int = Field(default=10, ge=0, le=10000)
    namespaces: int = Field(default=100, ge=0, le=100000)


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    global_limits: Limits = Field(
        default_factory=lambda: Limits(
            storage_bytes=1_073_741_824, requests_per_minute=6000, agents=1000, namespaces=10000
        )
    )
    owner_defaults: Limits = Field(default_factory=Limits)
    agent_defaults: Limits = Field(default_factory=lambda: Limits(agents=0))
    registration_open: bool = False
    approval_required: bool = True
    maintenance: bool = False
    emergency_execution_stop: bool = True
    owner_registration_open: bool = False


@dataclass(frozen=True)
class Settings:
    database_url: str

    @classmethod
    def from_env(cls):
        url = os.environ.get("GENESIS_DATABASE_URL", "")
        if not url.startswith("postgresql://"):
            raise RuntimeError("GENESIS_DATABASE_URL must be an explicit postgresql:// URL")
        return cls(url)
