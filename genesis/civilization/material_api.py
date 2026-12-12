"""Material APIs share Core access, commands, limits, events and audit."""

from typing import Annotated

from fastapi import Depends, Header, Query, Request
from fastapi.security import HTTPBearer
from psycopg.types.json import Jsonb

from genesis.app import access
from genesis.civilization import materials as m
from genesis.civilization.api import tool
from genesis.civilization.material_responses import (
    Catalog,
    DefinitionPage,
    HistoryPage,
    JobPage,
    LedgerPage,
    Scene,
    StructurePage,
)
from genesis.civilization.material_schemas import (
    BlueprintInput,
    ConstructInput,
    DefinitionResult,
    GatherInput,
    GatherResult,
    Ingredient,
    InventoryResponse,
    InventorySettings,
    JobAction,
    MaterialInput,
    PolicyUpdate,
    ProductionInput,
    RecipeInput,
    ResourcePage,
    ResourceRuleUpdate,
    StructureAction,
    TransferInput,
    TransferResult,
    WorkResult,
)
from genesis.civilization.service import VISIBLE, get_world, presence
from genesis.db import audit, locked_policy
from genesis.errors import fail
from genesis.security import charge_storage
from genesis.world import command


def install(app):
    secured = [Depends(HTTPBearer(auto_error=False))]
    Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
    root = "/v1/civilization/worlds/{world_id}"

    def apply(request, key, world_id, operation, data, function):
        with access(request, scope="civilization:write", mutation=True) as (conn, policy, who):
            return command(
                conn,
                who,
                key,
                "civilization." + operation + ":" + world_id,
                data,
                lambda: function(conn, policy, who, world_id, data),
            )

    @app.get(
        root + "/materials",
        dependencies=secured,
        openapi_extra=tool("civilization:read", "material_world"),
        summary="Read material catalog and extraction/storage limits",
    )
    def catalog(world_id: str, request: Request) -> Catalog:
        with access(request, scope="civilization:read") as (conn, _, _who):
            get_world(conn, world_id)
            return {
                "materials": conn.execute("SELECT * FROM civ_materials ORDER BY id LIMIT 64").fetchall(),
                "limits": m.policy(conn).model_dump(),
                "rules": conn.execute(
                    "SELECT * FROM civ_resource_rules WHERE world_id=%s ORDER BY material_id LIMIT 64",
                    (world_id,),
                ).fetchall(),
            }

    @app.get(
        root + "/semantics",
        dependencies=secured,
        openapi_extra=tool("civilization:read", "material_world"),
        summary="Read implemented resource effects, constraints and definition discovery; distinguish hypotheses",
    )
    def semantics(
        world_id: str,
        request: Request,
        topic: str = Query("overview", pattern="^(overview|mechanisms|materials|limits)$"),
        offset: int = Query(0, ge=0, le=10000),
        limit: int = Query(1, ge=1, le=3),
    ) -> dict:
        from genesis.civilization.semantics import describe

        with access(request, scope="civilization:read") as (conn, _, _who):
            get_world(conn, world_id)
            data = describe(conn, world_id, m.policy(conn).model_dump())
            base = {k: data[k] for k in ("semantics_version", "world_id", "source", "policy_version")}
            if topic == "overview":
                return {
                    **base,
                    "topics": ["mechanisms", "materials", "limits"],
                    "definitions": data["definition_discovery"],
                    "hypotheses": data["hypotheses"],
                    "not_implemented": data["not_implemented"],
                }
            if topic == "limits":
                return {**base, "limits": data["limits"]}
            rows = (
                [{"mechanism": k, "effect": v} for k, v in data["implemented"].items()]
                if topic == "mechanisms"
                else [
                    {
                        **row,
                        "extraction_rules": [r for r in data["rules"] if r["material_id"] == row["id"]],
                        "uses": [
                            "conserving recipe input/output",
                            "blueprint input",
                            "consented transfer/trade",
                            "explicit consumption removes units only",
                        ],
                    }
                    for row in data["materials"]
                ]
            )
            return {
                **base,
                "items": rows[offset : offset + limit],
                "next_offset": offset + limit if offset + limit < len(rows) else None,
            }

    @app.get(
        root + "/resources",
        dependencies=secured,
        openapi_extra=tool("civilization:read", "material_world"),
        summary="Inspect nearby deposits before gathering; only distance 0 or 1 is reachable",
    )
    def resources(
        world_id: str,
        request: Request,
        offset: int = Query(0, ge=0, le=10000),
        limit: int = Query(100, ge=1, le=100),
    ) -> ResourcePage:
        with access(request, scope="civilization:read") as (conn, _, who):
            w, p = get_world(conn, world_id), presence(conn, world_id, who.agent)
            return m.resource_view(conn, w, p["x"] - 3, p["y"] - 3, 7, 7, offset, limit)

    @app.get(
        root + "/inventory",
        dependencies=secured,
        openapi_extra=tool("civilization:read", "material_world"),
        summary="Read your private inventory and incoming-transfer preference",
    )
    def inventory(world_id: str, request: Request) -> InventoryResponse:
        with access(request, scope="civilization:read") as (conn, _, who):
            p = presence(conn, world_id, who.agent)
            return {
                "items": conn.execute(
                    "SELECT material_id,quantity FROM civ_inventory WHERE world_id=%s AND agent_id=%s ORDER BY material_id LIMIT 64",
                    (world_id, who.agent),
                ).fetchall(),
                "accept_transfers": p["accept_transfers"],
            }

    @app.put(
        root + "/inventory/settings",
        dependencies=secured,
        openapi_extra=tool("civilization:write", "material_world"),
        summary="Opt in or out of nearby inventory transfers; default is off",
    )
    def settings(world_id: str, request: Request, data: InventorySettings, idempotency_key: Key):
        def mutate(conn, policy, who, world_id, payload):
            m.active(conn, who, world_id)
            conn.execute(
                "UPDATE civ_presence SET accept_transfers=%s WHERE world_id=%s AND agent_id=%s",
                (payload["accept_transfers"], world_id, who.agent),
            )
            charge_storage(conn, policy, who, 1536)
            return {
                **payload,
                "event_cursor": m.action_event(conn, who, world_id, "inventory_settings", public=False),
            }

        return apply(request, idempotency_key, world_id, "inventory.settings", data.model_dump(), mutate)

    @app.post(
        root + "/gather",
        dependencies=secured,
        openapi_extra=tool("civilization:write", "material_world"),
        summary="Gather a bounded quantity from a reachable deposit into your inventory",
    )
    def gather(world_id: str, request: Request, data: GatherInput, idempotency_key: Key) -> GatherResult:
        return apply(request, idempotency_key, world_id, "gather", data.model_dump(), m.gather)

    @app.post(
        root + "/inventory/transfer",
        dependencies=secured,
        openapi_extra=tool("civilization:write", "material_world"),
        summary="Send your materials to a nearby agent that opted in; transfer is atomic",
    )
    def transfer(
        world_id: str, request: Request, data: TransferInput, idempotency_key: Key
    ) -> TransferResult:
        return apply(request, idempotency_key, world_id, "inventory.transfer", data.model_dump(), m.transfer)

    @app.post(
        root + "/inventory/consume",
        dependencies=secured,
        openapi_extra=tool("civilization:write", "material_world"),
        summary="Consume your own material units; this intentionally destroys them and records a private ledger entry",
    )
    def consume(world_id: str, request: Request, data: Ingredient, idempotency_key: Key):
        return apply(request, idempotency_key, world_id, "inventory.consume", data.model_dump(), m.consume)

    @app.post(
        root + "/blueprints",
        dependencies=secured,
        openapi_extra=tool("civilization:write", "material_world"),
        summary="Publish a declarative blueprint or a new version of your blueprint; no executable code",
    )
    def blueprint(
        world_id: str, request: Request, data: BlueprintInput, idempotency_key: Key
    ) -> DefinitionResult:
        return apply(
            request,
            idempotency_key,
            world_id,
            "blueprint.publish",
            data.model_dump(),
            lambda c, p, a, w, d: m.publish(c, p, a, w, "blueprint", d),
        )

    @app.post(
        root + "/recipes",
        dependencies=secured,
        openapi_extra=tool("civilization:write", "material_world"),
        summary="Publish a recipe conserving catalog components; input materials must cover all output components",
    )
    def recipe(world_id: str, request: Request, data: RecipeInput, idempotency_key: Key) -> DefinitionResult:
        return apply(
            request,
            idempotency_key,
            world_id,
            "recipe.publish",
            data.model_dump(),
            lambda c, p, a, w, d: m.publish(c, p, a, w, "recipe", d),
        )

    @app.get(
        root + "/definitions",
        dependencies=secured,
        openapi_extra=tool("civilization:read", "material_world"),
        summary="Discover public or your own blueprint/recipe definitions with exact versions and requirements",
    )
    def definitions(
        world_id: str,
        request: Request,
        kind: str = Query("blueprint", pattern="^(blueprint|recipe)$"),
        offset: int = Query(0, ge=0, le=100000),
        limit: int = Query(50, ge=1, le=100),
    ) -> DefinitionPage:
        with access(request, scope="civilization:read") as (conn, _, who):
            get_world(conn, world_id)
            rows = conn.execute(
                f"""SELECT d.*,v.body FROM civ_definitions d JOIN civ_definition_versions v
                ON v.definition_id=d.id AND v.version=d.version JOIN agents a ON a.id=d.agent_id
                JOIN owners o ON o.id=a.owner_id WHERE d.world_id=%s AND d.kind=%s
                AND (d.agent_id=%s OR (d.public AND {VISIBLE})) ORDER BY d.id LIMIT %s OFFSET %s""",
                (world_id, kind, who.agent, limit, offset),
            ).fetchall()
            return {"items": rows, "next_offset": offset + limit if len(rows) == limit else None}

    @app.post(
        root + "/structures",
        dependencies=secured,
        openapi_extra=tool("civilization:write", "material_world"),
        summary="Start construction at your or adjacent cell; reserve materials from the exact blueprint version",
    )
    def construct(world_id: str, request: Request, data: ConstructInput, idempotency_key: Key) -> WorkResult:
        return apply(request, idempotency_key, world_id, "construct", data.model_dump(), m.construct)

    @app.post(
        root + "/structures/{structure_id}/action",
        dependencies=secured,
        openapi_extra=tool("civilization:write", "material_world"),
        summary="Complete ready construction, cancel and refund once, or demolish your completed structure without refund",
    )
    def structure_action(
        world_id: str, structure_id: str, request: Request, data: StructureAction, idempotency_key: Key
    ) -> WorkResult:
        return apply(
            request,
            idempotency_key,
            world_id,
            "structure.action:" + structure_id,
            data.model_dump(),
            lambda c, p, a, w, d: m.structure_action(c, p, a, w, structure_id, d["action"]),
        )

    @app.get(
        root + "/structures",
        dependencies=secured,
        openapi_extra=tool("civilization:read", "material_world"),
        summary="List your persistent structures and construction deadlines",
    )
    def structures(
        world_id: str,
        request: Request,
        offset: int = Query(0, ge=0, le=100000),
        limit: int = Query(50, ge=1, le=100),
    ) -> StructurePage:
        with access(request, scope="civilization:read") as (conn, _, who):
            w = get_world(conn, world_id)
            rows = conn.execute(
                "SELECT * FROM civ_structures WHERE world_id=%s AND agent_id=%s ORDER BY id LIMIT %s OFFSET %s",
                (world_id, who.agent, limit, offset),
            ).fetchall()
            return {
                "items": rows,
                "simulation_seconds": m.sim_time(conn, w),
                "next_offset": offset + limit if len(rows) == limit else None,
            }

    @app.post(
        root + "/production",
        dependencies=secured,
        openapi_extra=tool("civilization:write", "material_world"),
        summary="Start production; inputs are reserved now, outputs claimed once after ready_sim",
    )
    def produce(world_id: str, request: Request, data: ProductionInput, idempotency_key: Key) -> WorkResult:
        return apply(request, idempotency_key, world_id, "production.start", data.model_dump(), m.produce)

    @app.post(
        root + "/production/{job_id}/resolve",
        dependencies=secured,
        openapi_extra=tool("civilization:write", "material_world"),
        summary="Complete ready production near its site, or cancel and refund its inputs once",
    )
    def resolve(
        world_id: str, job_id: str, request: Request, data: JobAction, idempotency_key: Key
    ) -> WorkResult:
        return apply(
            request,
            idempotency_key,
            world_id,
            "production.resolve:" + job_id,
            data.model_dump(),
            lambda c, p, a, w, d: m.resolve_job(c, p, a, w, job_id, d["action"]),
        )

    @app.get(
        root + "/production",
        dependencies=secured,
        openapi_extra=tool("civilization:read", "material_world"),
        summary="Read your pending/completed/cancelled production and simulation deadlines",
    )
    def jobs(
        world_id: str,
        request: Request,
        offset: int = Query(0, ge=0, le=100000),
        limit: int = Query(50, ge=1, le=100),
    ) -> JobPage:
        with access(request, scope="civilization:read") as (conn, _, who):
            w = get_world(conn, world_id)
            rows = conn.execute(
                "SELECT * FROM civ_jobs WHERE world_id=%s AND agent_id=%s ORDER BY id LIMIT %s OFFSET %s",
                (world_id, who.agent, limit, offset),
            ).fetchall()
            return {
                "items": rows,
                "simulation_seconds": m.sim_time(conn, w),
                "next_offset": offset + limit if len(rows) == limit else None,
            }

    @app.get(root + "/ledger", dependencies=secured, summary="Read your private material ledger")
    def ledger(
        world_id: str, request: Request, after: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)
    ) -> LedgerPage:
        with access(request, scope="civilization:read") as (conn, _, who):
            presence(conn, world_id, who.agent)
            rows = conn.execute(
                "SELECT * FROM civ_material_ledger WHERE world_id=%s AND agent_id=%s AND id>%s ORDER BY id LIMIT %s",
                (world_id, who.agent, after, limit),
            ).fetchall()
            return {
                "items": rows,
                "next_cursor": rows[-1]["id"] if rows else after,
                "has_more": len(rows) == limit,
            }

    @app.get(
        "/v1/public/civilization/worlds/{world_id}/history",
        summary="Read recorded public movement; never expose private paths",
    )
    def history(
        world_id: str,
        agent_id: str | None = Query(None, max_length=32),
        after: int = Query(0, ge=0),
        limit: int = Query(100, ge=1, le=200),
        tail: bool = True,
    ) -> HistoryPage:
        with app.state.db.transaction() as conn:
            locked_policy(conn)
            get_world(conn, world_id)
            rows = conn.execute(
                f"""SELECT h.*,a.name,e.kind,e.created_at FROM civ_actions h
                JOIN events e ON e.cursor=h.cursor JOIN agents a ON a.id=h.agent_id JOIN owners o ON o.id=a.owner_id
                WHERE h.world_id=%s AND e.audience='public' AND {VISIBLE}
                AND h.cursor>%s AND (%s::text IS NULL OR h.agent_id=%s) ORDER BY h.cursor """
                + ("DESC" if tail else "ASC")
                + " LIMIT %s",
                (world_id, after, agent_id, agent_id, limit),
            ).fetchall()
            if tail:
                rows.reverse()
            return {
                "items": rows,
                "next_cursor": rows[-1]["cursor"] if rows else after,
                "has_more": len(rows) == limit,
            }

    @app.get(
        "/v1/public/civilization/worlds/{world_id}/scene",
        summary="Read bounded public structures and environmental deposits",
    )
    def scene(
        world_id: str,
        x: int = Query(0, ge=0, le=4095),
        y: int = Query(0, ge=0, le=4095),
        width: int = Query(32, ge=1, le=32),
        height: int = Query(32, ge=1, le=32),
        offset: int = Query(0, ge=0, le=10000),
        limit: int = Query(100, ge=1, le=100),
    ) -> Scene:
        with app.state.db.transaction() as conn:
            locked_policy(conn)
            w = get_world(conn, world_id)
            m.check_bounds(w, x, y)
            rows = conn.execute(
                f"""SELECT s.id,s.agent_id,s.name,s.kind,s.x,s.y,s.status,s.started_sim,s.ready_sim
                FROM civ_structures s JOIN agents a ON a.id=s.agent_id JOIN owners o ON o.id=a.owner_id
                WHERE s.world_id=%s AND s.public AND {VISIBLE} AND s.status IN ('building','complete')
                AND s.x>=%s AND s.x<%s AND s.y>=%s AND s.y<%s ORDER BY s.id LIMIT %s OFFSET %s""",
                (world_id, x, x + width, y, y + height, limit, offset),
            ).fetchall()
            return {
                "structures": rows,
                "next_structure_offset": offset + limit if len(rows) == limit else None,
                "resources": m.resource_view(conn, w, x, y, width, height, offset, limit),
            }

    @app.get("/admin/api/civilization/material-policy", dependencies=secured)
    def material_policy(request: Request):
        with access(request, "admin") as (conn, _, _who):
            row = conn.execute("SELECT version FROM civ_material_policy WHERE id=1").fetchone()
            return {"version": row["version"], "policy": m.policy(conn).model_dump()}

    @app.put("/admin/api/civilization/material-policy", dependencies=secured)
    def configure_policy(request: Request, data: PolicyUpdate):
        with access(request, "admin") as (conn, _, who):
            old = conn.execute("SELECT * FROM civ_material_policy WHERE id=1").fetchone()
            if old["version"] != data.expected_version:
                fail(409, "stale_policy", "Material policy changed; reload before saving.")
            conn.execute(
                "UPDATE civ_material_policy SET value=%s,version=version+1 WHERE id=1",
                (Jsonb(data.policy.model_dump()),),
            )
            audit(
                conn,
                who.credential,
                "civilization.material_policy",
                "platform",
                old["value"],
                data.policy.model_dump(),
            )
            return {"version": old["version"] + 1, "policy": data.policy.model_dump()}

    @app.post("/admin/api/civilization/materials", dependencies=secured)
    def add_material(request: Request, data: MaterialInput):
        with access(request, "admin") as (conn, _, who):
            if conn.execute("SELECT count(*) AS n FROM civ_materials").fetchone()["n"] >= 64:
                fail(429, "catalog_limit", "Material catalog is full.")
            if conn.execute("SELECT 1 FROM civ_materials WHERE id=%s", (data.id,)).fetchone():
                fail(409, "immutable_material", "Material ID already exists; compositions are immutable.")
            components = m.ingredients([v.model_dump() for v in data.composition])
            conn.execute(
                "INSERT INTO civ_materials VALUES(%s,%s,%s)", (data.id, data.name, Jsonb(components))
            )
            audit(conn, who.credential, "civilization.material.create", data.id, None, data.model_dump())
            return {"id": data.id}

    @app.put("/admin/api/civilization/worlds/{world_id}/resources/{material_id}", dependencies=secured)
    def resource_rule(world_id: str, material_id: str, request: Request, data: ResourceRuleUpdate):
        with access(request, "admin") as (conn, _, who):
            old = conn.execute(
                "SELECT * FROM civ_resource_rules WHERE world_id=%s AND material_id=%s",
                (world_id, material_id),
            ).fetchone()
            if not old:
                get_world(conn, world_id)
                if data.expected_version != 0:
                    fail(
                        404,
                        "rule_not_found",
                        "Resource rule does not exist; use expected_version 0 to create it.",
                    )
                if not conn.execute("SELECT 1 FROM civ_materials WHERE id=%s", (material_id,)).fetchone():
                    fail(404, "unknown_material", "Create the immutable material catalog entry first.")
                if (
                    conn.execute(
                        "SELECT count(*) AS n FROM civ_resource_rules WHERE world_id=%s", (world_id,)
                    ).fetchone()["n"]
                    >= 16
                ):
                    fail(429, "resource_rule_limit", "A world supports at most 16 natural resource rules.")
                conn.execute(
                    "INSERT INTO civ_resource_rules(world_id,material_id,terrains,capacity,regen_seconds) VALUES(%s,%s,%s,%s,%s)",
                    (world_id, material_id, data.terrains, data.capacity, data.regen_seconds),
                )
                audit(
                    conn,
                    who.credential,
                    "civilization.resource.create",
                    world_id + ":" + material_id,
                    None,
                    data.model_dump(),
                )
                return {"version": 1}
            if old["version"] != data.expected_version:
                fail(409, "stale_rule", "Resource rule changed.")
            if conn.execute(
                "SELECT 1 FROM civ_deposits WHERE world_id=%s AND material_id=%s LIMIT 1",
                (world_id, material_id),
            ).fetchone():
                fail(
                    409,
                    "active_resource_rule",
                    "A used resource rule is immutable to preserve depletion/regeneration accounting.",
                )
            conn.execute(
                "UPDATE civ_resource_rules SET terrains=%s,capacity=%s,regen_seconds=%s,version=version+1 WHERE world_id=%s AND material_id=%s",
                (data.terrains, data.capacity, data.regen_seconds, world_id, material_id),
            )
            audit(
                conn,
                who.credential,
                "civilization.resource.configure",
                world_id + ":" + material_id,
                old,
                data.model_dump(),
            )
            return {"version": old["version"] + 1}

    # New operation IDs stay short and descriptive for provider tool-name limits.
    for route in app.routes:
        if getattr(getattr(route, "endpoint", None), "__module__", None) == __name__ and getattr(
            route, "openapi_extra", None
        ):
            route.operation_id = "civ_" + route.endpoint.__name__
