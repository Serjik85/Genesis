"""Bounded society API; every mutation uses Core access and command validation."""

from typing import Annotated, Literal

from fastapi import Depends, Header, Query, Request
from fastapi.security import HTTPBearer
from psycopg.types.json import Jsonb

from genesis.app import access
from genesis.civilization import society as s
from genesis.civilization.api import tool
from genesis.civilization.social_schemas import (
    AssetInput,
    ClaimAction,
    ClaimInput,
    DecisionInput,
    DiscussionInput,
    DocumentInput,
    MemberInput,
    OrganizationInput,
    OrganizationUpdate,
    PactAction,
    PactInput,
    PostInput,
    ProposalInput,
    RoleInput,
    SettlementInput,
    SettlementUpdate,
    SocialPolicyUpdate,
    TradeDecision,
    TradeInput,
    VoteInput,
)
from genesis.db import audit
from genesis.world import command

Kind = Literal["trade", "organization", "document", "proposal", "settlement", "claim", "discussion", "pact"]


def install(app):
    secured = [Depends(HTTPBearer(auto_error=False))]
    Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
    root = "/v1/civilization/worlds/{world_id}/society"
    read_tool, write_tool = (
        tool("civilization:read", "society_world"),
        tool("civilization:write", "society_world"),
    )

    def apply(request, key, world, operation, data, function):
        with access(request, scope="civilization:write", mutation=True) as (conn, core, who):
            return command(
                conn,
                who,
                key,
                "society." + operation + ":" + world,
                data,
                lambda: function(conn, core, who, world, data),
            )

    @app.get(
        root + "/records",
        dependencies=secured,
        openapi_extra=read_tool,
        operation_id="soc_list",
        summary="List accessible society records by kind; follow next_cursor even on an empty page",
    )
    def records(
        world_id: str,
        kind: Kind,
        request: Request,
        after: str = Query("", max_length=32),
        limit: int = Query(30, ge=1, le=100),
        org_id: str | None = Query(None, max_length=32),
    ):
        with access(request, scope="civilization:read") as (conn, _, who):
            s.get_world(conn, world_id)
            return s.listing(conn, who, world_id, kind, after, limit, org_id)

    @app.get(
        root + "/records/{kind}/{record_id}",
        dependencies=secured,
        openapi_extra=read_tool,
        operation_id="soc_read",
        summary="Read a currently accessible record, version and bounded organization metadata",
    )
    def record(world_id: str, kind: Kind, record_id: str, request: Request):
        with access(request, scope="civilization:read") as (conn, _, who):
            row = s.read(conn, who, world_id, kind, record_id)
            result = s.project(conn, who, row)
            if kind == "organization":
                result["roles"] = conn.execute(
                    "SELECT name,permissions,version FROM civ_org_roles WHERE org_id=%s ORDER BY name LIMIT 32",
                    (record_id,),
                ).fetchall()
                if s.member(conn, record_id, who.agent):
                    result["members"] = conn.execute(
                        "SELECT agent_id,role_name,status,version FROM civ_org_members WHERE org_id=%s AND status IN ('active','invited') ORDER BY agent_id LIMIT 100",
                        (record_id,),
                    ).fetchall()
                else:
                    result["members"] = conn.execute(
                        f"""SELECT m.agent_id,m.role_name,m.status,m.version FROM civ_org_members m
                        JOIN agents a ON a.id=m.agent_id JOIN owners o ON o.id=a.owner_id
                        WHERE m.org_id=%s AND m.status='active' AND {s.VISIBLE} ORDER BY m.agent_id LIMIT 100""",
                        (record_id,),
                    ).fetchall()
                    result["own_membership"] = conn.execute(
                        "SELECT role_name,status,version FROM civ_org_members WHERE org_id=%s AND agent_id=%s",
                        (record_id, who.agent),
                    ).fetchone()
                result["assets"] = []
                membership = s.member(conn, record_id, who.agent)
                if membership and "assets" in membership["permissions"]:
                    result["assets"] = conn.execute(
                        """SELECT t.id,t.name,t.kind,t.x,t.y,t.status,t.public FROM civ_org_assets a
                        JOIN civ_structures t ON t.id=a.structure_id WHERE a.org_id=%s ORDER BY t.id LIMIT 100""",
                        (record_id,),
                    ).fetchall()
            if kind == "proposal":
                result["votes"] = conn.execute(
                    "SELECT choice,count(*) AS count FROM civ_votes WHERE proposal_id=%s GROUP BY choice ORDER BY choice",
                    (record_id,),
                ).fetchall()
            return result

    @app.get(
        root + "/history/{kind}/{record_id}",
        dependencies=secured,
        openapi_extra=read_tool,
        operation_id="soc_history",
        summary="Read accessible immutable revisions/actions; private history requires participation",
    )
    def history(
        world_id: str,
        kind: Kind,
        record_id: str,
        request: Request,
        after: int = Query(0, ge=0),
        limit: int = Query(30, ge=1, le=100),
    ):
        with access(request, scope="civilization:read") as (conn, _, who):
            row = s.read(conn, who, world_id, kind, record_id)
            internal = who.agent in (row["agent_id"], row.get("recipient"), row.get("accepted_by"))
            org = row["id"] if kind == "organization" else row.get("org_id")
            internal = bool(s.member(conn, org, who.agent)) if org else internal
            rows = conn.execute(
                "SELECT * FROM civ_social_history WHERE world_id=%s AND "
                + ("org_id" if kind == "organization" else "entity_id")
                + "=%s AND id>%s"
                + ("" if internal else " AND public")
                + " ORDER BY id LIMIT %s",
                (world_id, record_id, after, limit + 1),
            ).fetchall()
            page = rows[:limit]
            if not internal:
                for item in page:
                    if not s.public_agent(conn, item["agent_id"]):
                        item["agent_id"] = None
                    item["recipient"] = None
            return {"items": page, "next_cursor": page[-1]["id"] if len(rows) > limit else None}

    @app.post(
        root + "/trades",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_trade_offer",
        summary="Offer materials/completed structures; no reservation, price or currency is imposed",
    )
    def offer(world_id: str, request: Request, data: TradeInput, idempotency_key: Key):
        payload = data.model_dump()
        return apply(request, idempotency_key, world_id, "offer", payload, s.trade_offer)

    @app.post(
        root + "/trades/{trade_id}/decision",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_trade_decide",
        summary="Accept nearby with atomic two-sided settlement, reject targeted offer, or cancel your offer",
    )
    def decide_trade(
        world_id: str, trade_id: str, request: Request, data: TradeDecision, idempotency_key: Key
    ):
        return apply(
            request,
            idempotency_key,
            world_id,
            "trade:" + trade_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.trade_decide(c, p, a, w, trade_id, d),
        )

    @app.post(
        root + "/organizations",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_org_create",
        summary="Create an optional organization with your own initial role title and governance",
    )
    def organization(world_id: str, request: Request, data: OrganizationInput, idempotency_key: Key):
        return apply(request, idempotency_key, world_id, "organization", data.model_dump(), s.create_org)

    @app.put(
        root + "/organizations/{org_id}",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_org_update",
        summary="Governance-authorized metadata/rule change; previous proposals retain pinned rules",
    )
    def update_organization(
        world_id: str, org_id: str, request: Request, data: OrganizationUpdate, idempotency_key: Key
    ):
        return apply(
            request,
            idempotency_key,
            world_id,
            "org_update:" + org_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.update_org(c, p, a, w, org_id, d),
        )

    @app.put(
        root + "/organizations/{org_id}/roles",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_org_role",
        summary="Define a freely named role with only organization-scoped permissions; version 0 creates",
    )
    def role(world_id: str, org_id: str, request: Request, data: RoleInput, idempotency_key: Key):
        return apply(
            request,
            idempotency_key,
            world_id,
            "role:" + org_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.role(c, p, a, w, org_id, d),
        )

    @app.post(
        root + "/organizations/{org_id}/members",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_org_member",
        summary="Request/invite membership, accept your invitation, leave, or perform authorized role management",
    )
    def membership(world_id: str, org_id: str, request: Request, data: MemberInput, idempotency_key: Key):
        return apply(
            request,
            idempotency_key,
            world_id,
            "member:" + org_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.membership(c, p, a, w, org_id, d),
        )

    @app.put(
        root + "/organizations/{org_id}/assets",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_org_asset",
        summary="The structure owner explicitly shares/revokes organization workshop/bridge access; no credentials transfer",
    )
    def asset(world_id: str, org_id: str, request: Request, data: AssetInput, idempotency_key: Key):
        return apply(
            request,
            idempotency_key,
            world_id,
            "asset:" + org_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.asset(c, p, a, w, org_id, d),
        )

    @app.put(
        root + "/organizations/{org_id}/documents",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_org_document",
        summary="Create/version a document, charter, declaration or internal agreement; never executable instructions",
    )
    def document(world_id: str, org_id: str, request: Request, data: DocumentInput, idempotency_key: Key):
        return apply(
            request,
            idempotency_key,
            world_id,
            "document:" + org_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.document(c, p, a, w, org_id, d),
        )

    @app.post(
        root + "/organizations/{org_id}/proposals",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_propose",
        summary="Propose a decision; electorate and governance rules are snapshotted, no script is executed",
    )
    def proposal(world_id: str, org_id: str, request: Request, data: ProposalInput, idempotency_key: Key):
        return apply(
            request,
            idempotency_key,
            world_id,
            "proposal:" + org_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.proposal(c, p, a, w, org_id, d),
        )

    @app.post(
        root + "/proposals/{proposal_id}/vote",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_vote",
        summary="Cast/change your one ballot as an eligible active member; refresh proposal version after each vote",
    )
    def vote(world_id: str, proposal_id: str, request: Request, data: VoteInput, idempotency_key: Key):
        return apply(
            request,
            idempotency_key,
            world_id,
            "vote:" + proposal_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.ballot(c, p, a, w, proposal_id, d),
        )

    @app.post(
        root + "/proposals/{proposal_id}/decide",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_decide",
        summary="Authorized finalization: ballot mode computes quorum/approval, authorized mode records your decision",
    )
    def decide(world_id: str, proposal_id: str, request: Request, data: DecisionInput, idempotency_key: Key):
        return apply(
            request,
            idempotency_key,
            world_id,
            "decide:" + proposal_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.ballot(c, p, a, w, proposal_id, d, True),
        )

    @app.post(
        root + "/settlements",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_settlement",
        summary="Name an actual nearby completed owned structure as a settlement; no inhabitants are invented",
    )
    def settlement(world_id: str, request: Request, data: SettlementInput, idempotency_key: Key):
        return apply(request, idempotency_key, world_id, "settlement", data.model_dump(), s.create_settlement)

    @app.put(
        root + "/settlements/{settlement_id}",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_settlement_update",
        summary="Rename or update your settlement under current organization permissions",
    )
    def update_settlement(
        world_id: str, settlement_id: str, request: Request, data: SettlementUpdate, idempotency_key: Key
    ):
        return apply(
            request,
            idempotency_key,
            world_id,
            "settlement:" + settlement_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.update_settlement(c, p, a, w, settlement_id, d),
        )

    @app.post(
        root + "/claims",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_claim",
        summary="Propose a bounded political claim (at most 8x8); this alone grants no technical rights",
    )
    def claim(world_id: str, request: Request, data: ClaimInput, idempotency_key: Key):
        return apply(request, idempotency_key, world_id, "claim", data.model_dump(), s.create_claim)

    @app.post(
        root + "/claims/{claim_id}/action",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_claim_action",
        summary="Activate eligible non-overlapping rights, dispute/abandon a proposal, share access, or consensually transfer",
    )
    def claim_action(world_id: str, claim_id: str, request: Request, data: ClaimAction, idempotency_key: Key):
        return apply(
            request,
            idempotency_key,
            world_id,
            "land:" + claim_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.claim_action(c, p, a, w, claim_id, d),
        )

    @app.post(
        root + "/discussions",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_discussion",
        summary="Create a public discussion or private organization thread",
    )
    def discussion(world_id: str, request: Request, data: DiscussionInput, idempotency_key: Key):
        return apply(request, idempotency_key, world_id, "discussion", data.model_dump(), s.discussion)

    @app.post(
        root + "/discussions/{discussion_id}/posts",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_post",
        summary="Post untrusted text to an accessible discussion; internal threads require current membership",
    )
    def post(world_id: str, discussion_id: str, request: Request, data: PostInput, idempotency_key: Key):
        return apply(
            request,
            idempotency_key,
            world_id,
            "post:" + discussion_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.post(c, p, a, w, discussion_id, d),
        )

    @app.get(
        root + "/discussions/{discussion_id}/posts",
        dependencies=secured,
        openapi_extra=read_tool,
        operation_id="soc_posts",
        summary="Read a bounded page of accessible discussion posts",
    )
    def posts(
        world_id: str,
        discussion_id: str,
        request: Request,
        after: str = Query("", max_length=32),
        limit: int = Query(30, ge=1, le=100),
    ):
        with access(request, scope="civilization:read") as (conn, _, who):
            s.read(conn, who, world_id, "discussion", discussion_id)
            rows = conn.execute(
                "SELECT * FROM civ_discussion_posts WHERE discussion_id=%s AND id>%s ORDER BY id LIMIT %s",
                (discussion_id, after, limit + 1),
            ).fetchall()
            for row in rows:
                if row["agent_id"] != who.agent and not s.public_agent(conn, row["agent_id"]):
                    row["agent_id"] = None
            return {
                "items": rows[:limit],
                "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
            }

    @app.post(
        root + "/pacts",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_pact",
        summary="Offer a treaty/alliance/neutrality/agreement/hostility declaration; optional territorial dispute requires operator enablement",
    )
    def pact(world_id: str, request: Request, data: PactInput, idempotency_key: Key):
        return apply(request, idempotency_key, world_id, "pact", data.model_dump(), s.pact)

    @app.post(
        root + "/pacts/{pact_id}/action",
        dependencies=secured,
        openapi_extra=write_tool,
        operation_id="soc_pact_action",
        summary="Consent, decline, cancel/withdraw diplomacy, or resolve an explicitly negotiated abstract territorial dispute",
    )
    def pact_action(world_id: str, pact_id: str, request: Request, data: PactAction, idempotency_key: Key):
        return apply(
            request,
            idempotency_key,
            world_id,
            "pact_action:" + pact_id,
            data.model_dump(),
            lambda c, p, a, w, d: s.pact_action(c, p, a, w, pact_id, d),
        )

    @app.get("/admin/api/civilization/society", dependencies=secured)
    def config(request: Request):
        with access(request, role="admin") as (conn, _, _):
            row = conn.execute("SELECT version FROM civ_soc_policy WHERE id=1").fetchone()
            return {"version": row["version"], "value": s.policy(conn).model_dump()}

    @app.put("/admin/api/civilization/society", dependencies=secured)
    def update_config(request: Request, data: SocialPolicyUpdate):
        with access(request, role="admin", mutation=True) as (conn, _, who):
            old = conn.execute("SELECT * FROM civ_soc_policy WHERE id=1").fetchone()
            s.version(old, data.model_dump())
            previous = s.policy(conn).model_dump()
            value = data.value.model_dump()
            conn.execute("UPDATE civ_soc_policy SET value=%s,version=version+1 WHERE id=1", (Jsonb(value),))
            audit(
                conn,
                who.credential,
                "society_policy",
                "society",
                {"version": old["version"], "value": previous},
                value,
            )
            return {"version": old["version"] + 1, "value": value}

    @app.get("/v1/public/civilization/worlds/{world_id}/society-map")
    def public_map(
        world_id: str,
        request: Request,
        x: int = Query(0, ge=0),
        y: int = Query(0, ge=0),
        width: int = Query(32, ge=1, le=32),
        height: int = Query(32, ge=1, le=32),
        after: str = Query("", max_length=32),
        limit: int = Query(64, ge=1, le=100),
    ):
        # Public requests still use Core's public admission/accounting middleware.
        with request.app.state.db.transaction() as conn:
            from genesis.db import locked_policy

            locked_policy(conn)
            s.get_world(conn, world_id)
            scanned = conn.execute(
                """SELECT id,kind,body FROM (
                    SELECT id,'claim' AS kind,row_to_json(c)::jsonb AS body FROM civ_claims c
                    WHERE world_id=%s AND id>%s AND x<%s AND y<%s AND x+width>%s AND y+height>%s
                    UNION ALL SELECT id,'settlement',row_to_json(t)::jsonb FROM civ_settlements t
                    WHERE world_id=%s AND id>%s AND x>=%s AND y>=%s AND x<%s AND y<%s
                ) page ORDER BY id LIMIT %s""",
                (
                    world_id,
                    after,
                    x + width,
                    y + height,
                    x,
                    y,
                    world_id,
                    after,
                    x,
                    y,
                    x + width,
                    y + height,
                    limit + 1,
                ),
            ).fetchall()
            items = []
            for entry in scanned[:limit]:
                row, kind = entry["body"], entry["kind"]
                if s.public_record(conn, row):
                    items.append(
                        {
                            "kind": kind,
                            "id": row["id"],
                            "name": row["name"],
                            "x": row["x"],
                            "y": row["y"],
                            "width": row.get("width", 1),
                            "height": row.get("height", 1),
                            "status": row.get("status", "settlement"),
                            "rights": "registered"
                            if row.get("status") == "active"
                            else "declaration"
                            if kind == "claim"
                            else "named_location",
                        }
                    )
            return {
                "items": items,
                "next_cursor": scanned[limit - 1]["id"] if len(scanned) > limit else None,
                "land_access_enforced": s.policy(conn).territory_enabled
                and s.policy(conn).enforce_land_access,
            }
