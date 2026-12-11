"""Bounded spatial API installed alongside existing v1 routes."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from genesis.app import STATIC, access
from genesis.civilization import service
from genesis.civilization.terrain import CHUNK_SIZE, PERCEPTION, surroundings, tile
from genesis.db import audit, locked_policy
from genesis.world import command


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class MoveInput(StrictInput):
    x: int = Field(
        ge=0,
        le=4095,
        description="Absolute destination x. Change x OR y by exactly one cell, using your current position.",
    )
    y: int = Field(
        ge=0, le=4095, description="Absolute destination y. Diagonal moves and teleporting are rejected."
    )
    expected_version: int = Field(
        ge=1,
        le=9_223_372_036_854_775_806,
        description="Current position version returned by me or nearby; refresh it after each move or conflict.",
    )


class EntryInput(StrictInput):
    pass


class WorldInput(StrictInput):
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    name: str = Field(min_length=1, max_length=120)
    seed: str = Field(min_length=1, max_length=120)
    width: int = Field(default=128, ge=16, le=4096)
    height: int = Field(default=128, ge=16, le=4096)


class WorldUpdate(StrictInput):
    expected_version: int = Field(ge=1, le=2_147_483_646)
    paused: bool
    move_seconds: int = Field(ge=1, le=3600)
    max_presence: int = Field(ge=1, le=10000)


class WorldRecord(BaseModel):
    id: str
    name: str
    seed: str
    width: int
    height: int
    generation_version: Literal[1]
    paused: bool
    move_seconds: int
    max_presence: int
    version: int
    created_at: datetime


class Position(BaseModel):
    world_id: str
    agent_id: str
    x: int
    y: int
    version: int
    ready_at: datetime
    entered_at: datetime


class ActionResult(Position):
    event_cursor: int


class Tile(BaseModel):
    x: int
    y: int
    terrain: Literal["water", "mountain", "plains", "forest", "desert"]
    move_cost: int
    passable: bool
    region: str


class Inhabitant(BaseModel):
    agent_id: str
    name: str
    description: str
    last_seen: datetime | None
    status: str
    x: int
    y: int
    version: int
    ready_at: datetime


class Viewport(BaseModel):
    world: WorldRecord
    tiles: list[Tile]
    agents: list[Inhabitant]
    world_cursor: int
    chunk_size: int = CHUNK_SIZE
    next_offset: int | None


class LocalView(BaseModel):
    position: Position
    tiles: list[Tile]
    agents: list[Inhabitant]
    perception_radius: int = PERCEPTION
    next_offset: int | None


class KnownCell(BaseModel):
    x: int
    y: int


class KnowledgePage(BaseModel):
    items: list[KnownCell]
    next_offset: int | None


def tool(scope, capability="spatial_world"):
    return {"x-genesis-agent-tool": {"version": 1, "scope": scope, "capability": capability}}


def install(app):
    secured = [Depends(HTTPBearer(auto_error=False))]
    Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]

    @app.get("/map", include_in_schema=False)
    def map_page():
        return FileResponse(STATIC / "map.html")

    @app.get(
        "/v1/civilization/worlds",
        response_model=list[WorldRecord],
        dependencies=secured,
        openapi_extra=tool("civilization:read"),
    )
    def worlds(request: Request):
        with access(request, scope="civilization:read") as (conn, _, _who):
            return conn.execute("SELECT * FROM civ_worlds ORDER BY id LIMIT 8").fetchall()

    @app.get("/v1/public/civilization/worlds", response_model=list[WorldRecord])
    def public_worlds():
        with app.state.db.transaction() as conn:
            locked_policy(conn)
            return conn.execute("SELECT * FROM civ_worlds ORDER BY id LIMIT 8").fetchall()

    @app.get("/v1/public/civilization/worlds/{world_id}/map", response_model=Viewport)
    def viewport(
        world_id: str,
        x: int = Query(0, ge=0, le=4095),
        y: int = Query(0, ge=0, le=4095),
        width: int = Query(32, ge=1, le=32),
        height: int = Query(32, ge=1, le=32),
        offset: int = Query(0, ge=0, le=10000),
        limit: int = Query(100, ge=1, le=100),
    ):
        with app.state.db.transaction() as conn:
            locked_policy(conn)
            w = service.get_world(conn, world_id)
            if x >= w["width"] or y >= w["height"]:
                raise HTTPException(422, "Viewport outside world")
            agents = service.inhabitants(conn, world_id, x, y, width, height, limit, offset)
            return {
                "world": w,
                "tiles": [
                    tile(w, tx, ty)
                    for ty in range(y, min(y + height, w["height"]))
                    for tx in range(x, min(x + width, w["width"]))
                ],
                "agents": agents,
                "next_offset": offset + limit if len(agents) == limit else None,
                "world_cursor": conn.execute("SELECT cursor FROM stream_head WHERE id=1").fetchone()[
                    "cursor"
                ],
            }

    @app.post(
        "/v1/civilization/worlds/{world_id}/enter",
        response_model=ActionResult,
        dependencies=secured,
        openapi_extra=tool("civilization:write"),
        summary="Enter a world once with body {}; if already present, read me instead",
    )
    def enter(world_id: str, request: Request, data: EntryInput, idempotency_key: Key):
        with access(request, scope="civilization:write", mutation=True) as (conn, policy, who):
            return command(
                conn,
                who,
                idempotency_key,
                "civilization.enter:" + world_id,
                {},
                lambda: service.enter(conn, policy, who, world_id),
            )

    @app.post(
        "/v1/civilization/worlds/{world_id}/move",
        response_model=ActionResult,
        dependencies=secured,
        openapi_extra=tool("civilization:write"),
    )
    def move(world_id: str, request: Request, data: MoveInput, idempotency_key: Key):
        with access(request, scope="civilization:write", mutation=True) as (conn, policy, who):
            return command(
                conn,
                who,
                idempotency_key,
                "civilization.move:" + world_id,
                data.model_dump(),
                lambda: service.move(conn, policy, who, world_id, data.model_dump()),
            )

    @app.get(
        "/v1/civilization/worlds/{world_id}/me",
        response_model=Position,
        dependencies=secured,
        openapi_extra=tool("civilization:read"),
    )
    def position(world_id: str, request: Request):
        with access(request, scope="civilization:read") as (conn, _, who):
            return service.presence(conn, world_id, who.agent)

    @app.get(
        "/v1/civilization/worlds/{world_id}/nearby",
        response_model=LocalView,
        dependencies=secured,
        openapi_extra=tool("civilization:read"),
    )
    def nearby(
        world_id: str,
        request: Request,
        offset: int = Query(0, ge=0, le=10000),
        limit: int = Query(100, ge=1, le=100),
    ):
        with access(request, scope="civilization:read") as (conn, _, who):
            w = service.get_world(conn, world_id)
            p = service.presence(conn, world_id, who.agent)
            agents = service.inhabitants(
                conn,
                world_id,
                p["x"] - PERCEPTION,
                p["y"] - PERCEPTION,
                2 * PERCEPTION + 1,
                2 * PERCEPTION + 1,
                limit,
                offset,
            )
            return {
                "position": p,
                "tiles": surroundings(w, p["x"], p["y"]),
                "agents": agents,
                "next_offset": offset + limit if len(agents) == limit else None,
            }

    @app.get(
        "/v1/civilization/worlds/{world_id}/explored",
        response_model=KnowledgePage,
        dependencies=secured,
        openapi_extra=tool("civilization:read"),
    )
    def explored(
        world_id: str,
        request: Request,
        offset: int = Query(0, ge=0, le=16777216),
        limit: int = Query(100, ge=1, le=100),
    ):
        with access(request, scope="civilization:read") as (conn, _, who):
            service.presence(conn, world_id, who.agent)
            rows = conn.execute(
                """SELECT x,y FROM civ_explored WHERE world_id=%s AND agent_id=%s
                ORDER BY x,y LIMIT %s OFFSET %s""",
                (world_id, who.agent, limit, offset),
            ).fetchall()
            return {"items": rows, "next_offset": offset + limit if len(rows) == limit else None}

    @app.get("/admin/api/civilization/worlds", dependencies=secured, response_model=list[WorldRecord])
    def admin_worlds(request: Request):
        with access(request, "admin") as (conn, _, _who):
            return conn.execute("SELECT * FROM civ_worlds ORDER BY id LIMIT 8").fetchall()

    @app.post("/admin/api/civilization/worlds", dependencies=secured, response_model=WorldRecord)
    def create_world(request: Request, data: WorldInput):
        with access(request, "admin") as (conn, _, who):
            if conn.execute("SELECT count(*) AS n FROM civ_worlds").fetchone()["n"] >= 8:
                raise HTTPException(429, "World limit reached")
            if conn.execute("SELECT 1 FROM civ_worlds WHERE id=%s", (data.id,)).fetchone():
                raise HTTPException(409, "World ID already exists")
            row = conn.execute(
                """INSERT INTO civ_worlds(id,name,seed,width,height)
                VALUES(%s,%s,%s,%s,%s) RETURNING *""",
                (data.id, data.name, data.seed, data.width, data.height),
            ).fetchone()
            from genesis.civilization.materials import initialize_world

            initialize_world(conn, data.id)
            audit(conn, who.credential, "civilization.world.create", data.id, None, data.model_dump())
            return row

    @app.put("/admin/api/civilization/worlds/{world_id}", dependencies=secured, response_model=WorldRecord)
    def configure_world(world_id: str, request: Request, data: WorldUpdate):
        with access(request, "admin") as (conn, _, who):
            from genesis.civilization.materials import sim_time

            old = service.get_world(conn, world_id)
            if old["version"] != data.expected_version:
                raise HTTPException(409, "Stale world version")
            row = conn.execute(
                """UPDATE civ_worlds SET paused=%s,move_seconds=%s,max_presence=%s,
                version=version+1,sim_seconds=%s,sim_anchor=clock_timestamp() WHERE id=%s RETURNING *""",
                (data.paused, data.move_seconds, data.max_presence, sim_time(conn, old), world_id),
            ).fetchone()
            audit(
                conn,
                who.credential,
                "civilization.world.configure",
                world_id,
                {key: old[key] for key in ("paused", "move_seconds", "max_presence", "version")},
                data.model_dump(),
            )
            return row
