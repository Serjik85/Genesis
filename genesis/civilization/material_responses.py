"""Typed read projections; private balances/definitions never enter public map models."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from genesis.civilization.material_schemas import MaterialPolicy, MaterialRecord, ResourcePage


class ResourceRule(BaseModel):
    world_id: str
    material_id: str
    terrains: list[str]
    capacity: int
    regen_seconds: int
    version: int


class Catalog(BaseModel):
    materials: list[MaterialRecord]
    limits: MaterialPolicy
    rules: list[ResourceRule]


class DefinitionRecord(BaseModel):
    id: str
    world_id: str
    agent_id: str
    kind: str
    name: str
    public: bool
    version: int
    body: dict[str, Any]


class DefinitionPage(BaseModel):
    items: list[DefinitionRecord]
    next_offset: int | None


class PublicStructure(BaseModel):
    id: str
    agent_id: str
    name: str
    kind: str
    x: int
    y: int
    status: str
    started_sim: int
    ready_sim: int


class StructureRecord(PublicStructure):
    world_id: str
    definition_id: str
    definition_version: int
    capacity: int
    public: bool


class StructurePage(BaseModel):
    items: list[StructureRecord]
    simulation_seconds: int
    next_offset: int | None


class JobRecord(BaseModel):
    id: str
    world_id: str
    agent_id: str
    definition_id: str
    definition_version: int
    batches: int
    workshop_id: str | None
    x: int
    y: int
    status: str
    started_sim: int
    ready_sim: int


class JobPage(BaseModel):
    items: list[JobRecord]
    simulation_seconds: int
    next_offset: int | None


class LedgerRecord(BaseModel):
    id: int
    cursor: int
    world_id: str
    agent_id: str | None
    material_id: str
    delta: int
    reason: str
    reference: str


class LedgerPage(BaseModel):
    items: list[LedgerRecord]
    next_cursor: int
    has_more: bool


class HistoryRecord(BaseModel):
    cursor: int
    world_id: str
    agent_id: str
    x: int
    y: int
    version: int
    name: str
    kind: str
    created_at: datetime


class HistoryPage(BaseModel):
    items: list[HistoryRecord]
    next_cursor: int
    has_more: bool


class Scene(BaseModel):
    structures: list[PublicStructure]
    next_structure_offset: int | None
    resources: ResourcePage
