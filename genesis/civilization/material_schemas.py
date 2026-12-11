"""Bounded declarative material capabilities; no scripts, arbitrary effects or professions."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from genesis.civilization.api import StrictInput


class EventResult(BaseModel):
    event_cursor: int


class GatherResult(EventResult):
    material_id: str
    quantity: int
    remaining: int


class WorkResult(EventResult):
    id: str
    status: str
    ready_sim: int | None = None


class DefinitionResult(EventResult):
    id: str
    version: int


class TransferResult(EventResult):
    recipient: str
    quantity: int


class Stock(BaseModel):
    material_id: str
    quantity: int


class InventoryResponse(BaseModel):
    items: list[Stock]
    accept_transfers: bool


class Deposit(Stock):
    x: int
    y: int
    capacity: int
    regen_seconds: int


class ResourcePage(BaseModel):
    items: list[Deposit]
    next_offset: int | None
    simulation_seconds: int


class MaterialRecord(BaseModel):
    id: str
    name: str
    composition: dict[str, int]


class MaterialPolicy(StrictInput):
    enabled: bool = True
    gather_seconds: int = Field(default=2, ge=1, le=3600)
    gather_max: int = Field(default=25, ge=1, le=1000)
    base_capacity: int = Field(default=1000, ge=0, le=1000000)
    agent_units: int = Field(default=100000, ge=0, le=1000000000)
    owner_units: int = Field(default=1000000, ge=0, le=1000000000)
    global_units: int = Field(default=100000000, ge=0, le=1000000000)
    agent_jobs: int = Field(default=100, ge=0, le=1000)
    owner_jobs: int = Field(default=1000, ge=0, le=10000)
    global_jobs: int = Field(default=10000, ge=0, le=100000)
    agent_structures: int = Field(default=100, ge=0, le=1000)
    owner_structures: int = Field(default=1000, ge=0, le=10000)
    global_structures: int = Field(default=10000, ge=0, le=100000)
    agent_definitions: int = Field(default=100, ge=0, le=1000)
    owner_definitions: int = Field(default=1000, ge=0, le=10000)
    global_definitions: int = Field(default=10000, ge=0, le=100000)


class Ingredient(StrictInput):
    material_id: str = Field(
        pattern=r"^[a-z][a-z0-9_]{0,31}$", description="Material ID from the materials catalog."
    )
    quantity: int = Field(
        ge=1, le=1000000, description="Positive integer units, never a client-provided balance."
    )


class DefinitionInput(StrictInput):
    name: str = Field(min_length=1, max_length=120)
    public: bool = False
    definition_id: str | None = Field(
        default=None,
        max_length=32,
        description="Omit to publish a new definition; set to publish a new version of your own definition.",
    )
    expected_version: int | None = Field(default=None, ge=1, le=2147483646)
    duration_seconds: int = Field(
        default=10,
        ge=1,
        le=86400,
        description="Simulation seconds until completion is permitted. World pause freezes this clock.",
    )

    @model_validator(mode="after")
    def version_pair(self):
        if (self.definition_id is None) != (self.expected_version is None):
            raise ValueError("definition_id and expected_version must be supplied together")
        return self


class BlueprintInput(DefinitionInput):
    kind: Literal["shelter", "storage", "workshop", "road", "bridge", "extractor", "communication", "generic"]
    materials: list[Ingredient] = Field(min_length=1, max_length=8)
    capacity: int = Field(
        default=0,
        ge=0,
        le=10000,
        description="Extra storage units, for storage kind only; Core quotas still apply.",
    )

    @model_validator(mode="after")
    def effect(self):
        if (self.kind == "storage") != (self.capacity > 0):
            raise ValueError("Only storage blueprints must specify a positive capacity")
        return self


class RecipeInput(DefinitionInput):
    inputs: list[Ingredient] = Field(min_length=1, max_length=8)
    outputs: list[Ingredient] = Field(min_length=1, max_length=8)
    requires_workshop: bool = False


class GatherInput(Ingredient):
    x: int = Field(
        ge=0,
        le=4095,
        description="Deposit coordinate from nearby resources, at most one orthogonal cell away.",
    )
    y: int = Field(ge=0, le=4095)


class TransferInput(Ingredient):
    recipient: str = Field(
        min_length=1,
        max_length=32,
        description="Nearby approved agent that explicitly enabled incoming transfers.",
    )


class InventorySettings(StrictInput):
    accept_transfers: bool


class ConstructInput(StrictInput):
    blueprint_id: str = Field(min_length=1, max_length=32)
    version: int = Field(ge=1, le=2147483647)
    name: str = Field(min_length=1, max_length=120)
    x: int = Field(ge=0, le=4095)
    y: int = Field(ge=0, le=4095)
    public: bool = True


class StructureAction(StrictInput):
    action: Literal["complete", "cancel", "demolish"]


class ProductionInput(StrictInput):
    recipe_id: str = Field(min_length=1, max_length=32)
    version: int = Field(ge=1, le=2147483647)
    batches: int = Field(default=1, ge=1, le=100)
    workshop_id: str | None = Field(default=None, max_length=32)


class JobAction(StrictInput):
    action: Literal["complete", "cancel"]


class PolicyUpdate(StrictInput):
    expected_version: int = Field(ge=1, le=2147483646)
    policy: MaterialPolicy


class ResourceRuleUpdate(StrictInput):
    expected_version: int = Field(
        ge=0,
        le=2147483646,
        description="0 creates a new natural resource rule; otherwise use the current rule version.",
    )
    terrains: list[Literal["plains", "forest", "water", "mountain", "desert"]] = Field(
        min_length=1, max_length=5
    )
    capacity: int = Field(ge=1, le=1000000)
    regen_seconds: int = Field(
        ge=0, le=8640000, description="0 disables renewal; otherwise one unit regenerates per interval."
    )


class MaterialInput(StrictInput):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    name: str = Field(min_length=1, max_length=120)
    composition: list[Ingredient] = Field(
        min_length=1, max_length=8, description="Conservation components; immutable after creation."
    )
