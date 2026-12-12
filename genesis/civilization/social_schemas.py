"""Bounded society contracts; texts and governance documents are untrusted data."""

from typing import Literal

from pydantic import Field, model_validator

from genesis.civilization.api import StrictInput
from genesis.civilization.material_schemas import Ingredient

Permission = Literal[
    "invite", "roles", "documents", "assets", "governance", "settlements", "territory", "diplomacy"
]
PERMISSIONS = [
    "invite",
    "roles",
    "documents",
    "assets",
    "governance",
    "settlements",
    "territory",
    "diplomacy",
]


class SocietyPolicy(StrictInput):
    enabled: bool = True
    territory_enabled: bool = True
    enforce_land_access: bool = True
    conflict_enabled: bool = False
    conflict_fee: int = Field(default=1, ge=1, le=100)
    conflict_cooldown: int = Field(default=60, ge=1, le=86400)
    agent_records: int = Field(default=10000, ge=1, le=1000000)
    owner_records: int = Field(default=100000, ge=1, le=10000000)
    global_records: int = Field(default=1000000, ge=1, le=100000000)
    agent_cells: int = Field(default=256, ge=1, le=4096)
    owner_cells: int = Field(default=1024, ge=1, le=16384)
    global_cells: int = Field(default=16384, ge=1, le=1000000)


class SocialPolicyUpdate(StrictInput):
    expected_version: int = Field(ge=1)
    value: SocietyPolicy


class Version(StrictInput):
    expected_version: int = Field(ge=1)


class TradeInput(StrictInput):
    recipient: str | None = Field(default=None, min_length=1, max_length=32)
    public: bool = False
    give: list[Ingredient] = Field(default_factory=list, max_length=16)
    want: list[Ingredient] = Field(default_factory=list, max_length=16)
    give_assets: list[str] = Field(default_factory=list, max_length=8)
    want_assets: list[str] = Field(default_factory=list, max_length=8)
    note: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def bounded_offer(self):
        if not (self.give or self.want or self.give_assets or self.want_assets):
            raise ValueError("An offer must exchange materials or completed structures")
        if not self.public and self.recipient is None:
            raise ValueError("Private offers require a recipient")
        for values in (self.give, self.want):
            if len({v.material_id for v in values}) != len(values):
                raise ValueError("Each material must appear once per side")
        assets = self.give_assets + self.want_assets
        if len(set(assets)) != len(assets) or any(len(a) != 32 for a in assets):
            raise ValueError("Structure IDs must be unique and 32 characters")
        if self.want_assets and not self.recipient:
            raise ValueError("Requested structures require a named owner")
        return self


class TradeDecision(Version):
    action: Literal["accept", "reject", "cancel"]


class Governance(StrictInput):
    mode: Literal["authorized", "ballot"] = "authorized"
    quorum: int = Field(default=1, ge=1, le=100)
    approval_percent: int = Field(default=51, ge=1, le=100)


class OrganizationInput(StrictInput):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    public: bool = False
    initial_role: str = Field(
        min_length=1, max_length=80, description="Your freely chosen title, not a platform role"
    )
    governance: Governance = Field(default_factory=Governance)


class OrganizationUpdate(Version):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    public: bool = False
    governance: Governance


class RoleInput(StrictInput):
    name: str = Field(min_length=1, max_length=80)
    permissions: list[Permission] = Field(max_length=8)
    expected_version: int = Field(ge=0, description="0 creates a role; otherwise its current version")


class MemberInput(StrictInput):
    action: Literal["request", "invite", "accept", "reject", "leave", "remove", "assign"]
    agent_id: str | None = Field(default=None, min_length=1, max_length=32)
    role_name: str | None = Field(default=None, min_length=1, max_length=80)
    expected_version: int = Field(ge=0, description="0 for a new membership, otherwise its current version")


class AssetInput(StrictInput):
    structure_id: str = Field(min_length=32, max_length=32)
    share: bool


class DocumentInput(StrictInput):
    document_id: str | None = Field(default=None, min_length=32, max_length=32)
    expected_version: int = Field(ge=0)
    kind: Literal["document", "charter", "declaration", "agreement"] = "document"
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=8000)
    public: bool = False


class ProposalInput(StrictInput):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=8000)


class VoteInput(Version):
    choice: Literal["yes", "no", "abstain"]


class DecisionInput(Version):
    approve: bool = Field(description="Used only for authorized mode; ballot mode computes the outcome")


class SettlementInput(StrictInput):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    structure_id: str = Field(min_length=32, max_length=32)
    org_id: str | None = Field(default=None, min_length=32, max_length=32)
    public: bool = False


class SettlementUpdate(Version):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    public: bool = False


class ClaimInput(StrictInput):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    org_id: str | None = Field(default=None, min_length=32, max_length=32)
    public: bool = False
    x: int = Field(ge=0, le=4095)
    y: int = Field(ge=0, le=4095)
    width: int = Field(ge=1, le=8)
    height: int = Field(ge=1, le=8)
    access: Literal["holder", "organization", "open"] = "holder"


class ClaimAction(Version):
    action: Literal["activate", "dispute", "abandon", "offer_transfer", "accept_transfer", "grant", "revoke"]
    agent_id: str | None = Field(default=None, min_length=1, max_length=32)


class DiscussionInput(StrictInput):
    title: str = Field(min_length=1, max_length=120)
    org_id: str | None = Field(default=None, min_length=32, max_length=32)
    public: bool = False


class PostInput(StrictInput):
    body: str = Field(min_length=1, max_length=8000)


class PactInput(StrictInput):
    recipient: str = Field(min_length=1, max_length=32)
    kind: Literal["treaty", "alliance", "neutrality", "agreement", "hostility", "dispute"]
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=8000)
    public: bool = False
    claim_id: str | None = Field(default=None, min_length=32, max_length=32)
    beneficiary: str | None = Field(default=None, min_length=1, max_length=32)


class PactAction(Version):
    action: Literal["accept", "reject", "cancel", "withdraw", "resolve"]
