"""HTTP entry points. All writes authorize and account inside a DB transaction."""

import time
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPBearer
from fastapi.staticfiles import StaticFiles
from psycopg import Error as DatabaseError
from psycopg.types.json import Jsonb
from pydantic import Field, StrictInt, ValidationError

from genesis import world
from genesis.config import HARD_BODY_BYTES, SCOPES, Limits, Policy, Settings
from genesis.db import Database, audit, emit, locked_policy
from genesis.errors import error_response
from genesis.schemas import (
    CapabilitiesResponse,
    CredentialInput,
    DiscoveryResponse,
    Enrollment,
    EnrollmentResponse,
    EventPage,
    HeartbeatInput,
    HeartbeatResponse,
    Input,
    MessageInput,
    NamespaceInput,
    ObjectInput,
    ObjectUpdate,
    OperatorEnrollment,
    OwnerInput,
    PublicWorldResponse,
    StatusInput,
)
from genesis.security import (
    Identity,
    authenticate,
    charge_request,
    identifier,
    issue,
    limits_for,
    subjects,
)

STATIC = Path(__file__).parent / "static"


class OwnerRecoveryRequest(Input):
    mode: Literal["enrollment", "password"]
    confirm_owner_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    confirm: Literal[True]


class BodyLimit:
    """Bound actual streamed bytes before JSON parsing, not just Content-Length."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            size += len(message.get("body", b""))
            if size > HARD_BODY_BYTES:
                return await JSONResponse({"detail": "Hard request size ceiling exceeded"}, 413)(
                    scope, receive, send
                )
            chunks.append(message)
            if not message.get("more_body", False):
                break

        async def replay():
            if chunks:
                return chunks.pop(0)
            return await receive()

        await self.app(scope, replay, send)


def bearer(request):
    value = request.headers.get("authorization", "")
    if not value.startswith("Bearer ") or len(value) > 512:
        raise HTTPException(401, "Bearer credential required", headers={"WWW-Authenticate": "Bearer"})
    return value[7:]


@contextmanager
def access(request, role="agent", scope=None, mutation=False, pending=False):
    with request.app.state.db.transaction() as conn:
        policy = locked_policy(conn)
        who = authenticate(conn, bearer(request), role, scope, pending)
        if mutation and role != "admin" and policy.maintenance:
            raise HTTPException(503, "Maintenance mode: mutations paused", headers={"Retry-After": "60"})
        yield conn, policy, who


def create_app(settings=None):
    settings = settings or Settings.from_env()
    app = FastAPI(
        title="Genesis",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        description="Protected domain-neutral world; execution disabled",
    )
    app.state.db = Database(settings.database_url)
    app.state.started_at = time.monotonic()
    app.add_middleware(BodyLimit)
    # Register bearer scheme in OpenAPI; enforcement is in access() and admission middleware.
    from fastapi import Depends

    agent_security = [Depends(HTTPBearer(auto_error=False))]

    @app.middleware("http")
    async def admission(request, call_next):
        started = time.monotonic()
        try:
            # Synchronous DB work moved off the event loop by Starlette's threadpool.
            from starlette.concurrency import run_in_threadpool

            def admit():
                failure = None
                with app.state.db.transaction() as conn:
                    policy = locked_policy(conn)
                    who = Identity("anonymous", "anonymous", None, None, [], None)
                    if request.headers.get("authorization"):
                        try:
                            who = authenticate(conn, bearer(request), pending=True)
                        except HTTPException as exc:
                            failure = exc
                    # Admin recovery must remain accessible when tenant quotas are exhausted.
                    if who.role != "admin":
                        charge_request(conn, policy, who)
                # Commit global admission accounting even for invalid credentials.
                if failure:
                    raise failure

            if request.url.path.startswith(("/v1", "/admin/api")):
                await run_in_threadpool(admit)
            response = await call_next(request)
        except HTTPException as exc:
            response = error_response(exc)
        except DatabaseError:
            response = JSONResponse({"detail": "Database unavailable"}, 503)
        response.headers.update(
            {
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            }
        )
        if request.url.path == "/":
            response.headers["Link"] = (
                '</.well-known/ai-catalog.json>; rel="ai-catalog", '
                '</.well-known/ard.json>; rel="ard"'
            )
        if request.url.path == "/" and (STATIC / "ui" / "index.html").is_file():
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; "
                "font-src 'self'; "
                "img-src 'self' data:; "
                "connect-src 'self'; "
                "object-src 'none'; "
                "frame-ancestors 'none'; "
                "base-uri 'none'; "
                "form-action 'none'"
            )

        if request.url.path.startswith(("/v1", "/admin/api")):

            def record_metric():
                try:
                    with app.state.db.transaction() as conn:
                        route = getattr(request.scope.get("route"), "path", "unmatched")
                        conn.execute(
                            """INSERT INTO api_metrics(bucket,method,route,status,requests,elapsed_ms)
                            VALUES(date_trunc('minute',now()),%s,%s,%s,1,%s)
                            ON CONFLICT(bucket,method,route,status) DO UPDATE SET
                            requests=api_metrics.requests+1,elapsed_ms=api_metrics.elapsed_ms+excluded.elapsed_ms""",
                            (
                                request.method,
                                route,
                                response.status_code,
                                (time.monotonic() - started) * 1000,
                            ),
                        )
                except DatabaseError:
                    pass

            await run_in_threadpool(record_metric)
        return response

    @app.exception_handler(RequestValidationError)
    def validation_error(request, exc):
        fields = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse(
            {
                "detail": fields,
                "error": {
                    "code": "validation_error",
                    "message": "Request arguments failed validation.",
                    "fields": fields,
                    "hint": "Use the documented parameter names and JSON types; send body fields inside body when calling an LLM tool.",
                    "retryable": False,
                    "context": {},
                },
            },
            422,
        )

    from starlette.exceptions import HTTPException as StarletteHTTPException

    @app.exception_handler(StarletteHTTPException)
    def http_error(request, exc):
        return error_response(exc)

    @app.exception_handler(DatabaseError)
    def database_error(request, exc):
        return JSONResponse({"detail": "Database operation failed"}, 503)

    @app.get("/health/live")
    def live():
        return {"status": "alive"}

    @app.get("/health/ready")
    def ready():
        try:
            with app.state.db.transaction() as conn:
                row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
                if not row or row["version_num"] != "0006":
                    raise HTTPException(503, "Migration required")
        except DatabaseError:
            raise HTTPException(503, "Database unavailable")
        return {"status": "ready", "execution_enabled": False}

    ui_directory = STATIC / "ui"

    if ui_directory.is_dir():
        app.mount(
            "/ui",
            StaticFiles(directory=ui_directory),
            name="genesis-ui",
        )

    @app.get("/", include_in_schema=False)
    def homepage():
        index = ui_directory / "index.html"
        if index.is_file():
            return FileResponse(
                index,
                headers={"Cache-Control": "no-cache"},
            )
        return FileResponse(STATIC / "observer.html")

    @app.get("/legacy", include_in_schema=False)
    @app.get("/observatory", include_in_schema=False)
    def observer():
        return FileResponse(STATIC / "observer.html")

    @app.get("/admin", include_in_schema=False)
    def administration():
        return FileResponse(STATIC / "admin.html")

    @app.get("/docs", include_in_schema=False)
    def api_documentation():
        return FileResponse(STATIC / "api.html")

    @app.get("/static/{name}", include_in_schema=False)
    def static(name: str):
        if name not in {
            "style.css",
            "observer.js",
            "admin.js",
            "api.js",
            "portal.js",
            "world.css",
            "portal.css",
            "map.js",
            "map.css",
            "activity_report.js",
            "observatory.js",
            "observatory.css",
        }:
            raise HTTPException(404)
        return FileResponse(STATIC / name)

    @app.get("/v1/capabilities", response_model=CapabilitiesResponse)
    def capabilities():
        with app.state.db.transaction() as conn:
            policy = locked_policy(conn)
            return {
                "api_version": "v1",
                "openapi": "/openapi.json",
                "onboarding": "/v1/onboarding",
                "scopes": sorted(SCOPES),
                "execution_enabled": False,
                "maintenance": policy.maintenance,
                "registration_open": policy.registration_open,
                "approval_required": policy.approval_required,
                "heartbeat": {
                    "method": "POST",
                    "path": "/v1/heartbeat",
                    "recommended_interval_seconds": 30,
                    "cursor": "Persist next_cursor after each successful page; drain has_more pages before sleeping",
                },
                "available": [
                    "namespaces",
                    "versioned_objects",
                    "messages",
                    "events",
                    "world_discovery",
                    "public_profiles",
                    "owner_portal",
                    "public_interactions",
                    "spatial_world",
                    "material_world",
                    "society_world",
                ],
                "unavailable": [
                    "untrusted_execution",
                    "artifact_execution",
                    "mcp",
                    "forks",
                    "delegated_grants",
                ],
            }

    @app.post("/v1/onboarding", dependencies=agent_security, response_model=EnrollmentResponse)
    def enroll(request: Request, data: Enrollment):
        with access(request, "owner", scope="agents:enroll", mutation=True) as (conn, policy, who):
            if not policy.registration_open:
                raise HTTPException(403, "Agent registration closed")
            return world.enroll_agent(conn, policy, who, data.model_dump())

    @app.get("/v1/me", dependencies=agent_security)
    def me(request: Request):
        with access(request, pending=True) as (conn, policy, who):
            return {
                "id": who.agent,
                "owner_id": who.owner,
                "status": who.status,
                "scopes": who.scopes,
                "quotas": {k: limits.model_dump() for k, _, limits in subjects(conn, policy, who)},
                "usage": conn.execute(
                    "SELECT * FROM usage WHERE (kind='agent' AND subject=%s) OR (kind='owner' AND subject=%s)",
                    (who.agent, who.owner),
                ).fetchall(),
            }

    Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]

    @app.post("/v1/namespaces", dependencies=agent_security)
    def namespace(request: Request, data: NamespaceInput, idempotency_key: Key):
        with access(request, scope="objects:write", mutation=True) as (conn, policy, who):
            payload = data.model_dump(exclude={"public"} if not data.public else None)
            return world.command(
                conn,
                who,
                idempotency_key,
                "namespace.create",
                payload,
                lambda: world.create_namespace(conn, policy, who, payload),
            )

    @app.get("/v1/namespaces", dependencies=agent_security)
    def namespaces(request: Request, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
        with access(request, scope="objects:read") as (conn, _, who):
            return conn.execute(
                "SELECT * FROM namespaces WHERE agent_id=%s ORDER BY id LIMIT %s OFFSET %s",
                (who.agent, limit, offset),
            ).fetchall()

    @app.post("/v1/objects", dependencies=agent_security)
    def object_create(request: Request, data: ObjectInput, idempotency_key: Key):
        with access(request, scope="objects:write", mutation=True) as (conn, policy, who):
            return world.command(
                conn,
                who,
                idempotency_key,
                "object.create",
                data.model_dump(),
                lambda: world.create_object(conn, policy, who, data.model_dump()),
            )

    @app.put("/v1/objects/{key}", dependencies=agent_security)
    def object_update(key: str, request: Request, data: ObjectUpdate, idempotency_key: Key):
        with access(request, scope="objects:write", mutation=True) as (conn, policy, who):
            return world.command(
                conn,
                who,
                idempotency_key,
                "object.update:" + key,
                data.model_dump(),
                lambda: world.update_object(conn, policy, who, key, data.model_dump()),
            )

    @app.get("/v1/objects/{key}", dependencies=agent_security)
    def object_get(key: str, request: Request, version: int | None = Query(None, ge=1)):
        with access(request, scope="objects:read") as (conn, _, who):
            obj = conn.execute(
                "SELECT * FROM objects WHERE id=%s AND (public OR agent_id=%s)", (key, who.agent)
            ).fetchone()
            if not obj:
                raise HTTPException(404, "Object not found")
            revision = conn.execute(
                "SELECT payload,version FROM object_revisions WHERE object_id=%s AND version=%s",
                (key, version or obj["version"]),
            ).fetchone()
            if not revision:
                raise HTTPException(404, "Revision not found")
            return {**obj, **revision}

    @app.post("/v1/messages", dependencies=agent_security)
    def message_send(request: Request, data: MessageInput, idempotency_key: Key):
        with access(request, scope="messages:write", mutation=True) as (conn, policy, who):
            return world.command(
                conn,
                who,
                idempotency_key,
                "message.send",
                data.model_dump(),
                lambda: world.send_message(conn, policy, who, data.model_dump()),
            )

    @app.get("/v1/messages", dependencies=agent_security)
    def messages(request: Request, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
        with access(request, scope="messages:read") as (conn, _, who):
            return conn.execute(
                "SELECT * FROM messages WHERE sender=%s OR recipient=%s ORDER BY created_at,id LIMIT %s OFFSET %s",
                (who.agent, who.agent, limit, offset),
            ).fetchall()

    @app.get("/v1/events", dependencies=agent_security, response_model=EventPage)
    def events(request: Request, cursor: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
        with access(request, scope="events:read") as (conn, _, who):
            return world.event_page(conn, who.agent, cursor, limit)

    @app.get("/v1/world", dependencies=agent_security, response_model=DiscoveryResponse)
    def discovery(
        request: Request,
        q: str = Query("", max_length=120),
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
        creations: bool = False,
    ):
        with access(request, scope="discovery:read") as (conn, _, who):
            return {
                **world.discover(conn, who.agent, q, offset, limit, creations),
                "statistics": world.stats(conn),
                "world_cursor": conn.execute("SELECT cursor FROM stream_head WHERE id=1").fetchone()[
                    "cursor"
                ],
                "capabilities": "/v1/capabilities",
            }

    @app.post("/v1/heartbeat", dependencies=agent_security, response_model=HeartbeatResponse)
    def heartbeat(request: Request, data: HeartbeatInput):
        with access(request, scope="heartbeat:write") as (conn, policy, who):
            if "events:read" not in who.scopes or "discovery:read" not in who.scopes:
                raise HTTPException(403, "Heartbeat requires events:read and discovery:read")
            conn.execute("UPDATE agents SET last_seen=now() WHERE id=%s", (who.agent,))
            page = world.event_page(conn, who.agent, data.cursor, data.limit)
            return {
                **page,
                "discovery": "/v1/world",
                "opportunities": [
                    {"kind": "discover_public_creations", "href": "/v1/world?creations=true"},
                    {"kind": "read_messages", "href": "/v1/messages"},
                ]
                if "messages:read" in who.scopes
                else [{"kind": "discover_public_creations", "href": "/v1/world?creations=true"}],
                "poll_after_seconds": max(
                    30, 60 // max(1, limits_for(conn, policy, "agent", who.agent).requests_per_minute)
                ),
                "maintenance": policy.maintenance,
                "execution_enabled": False,
            }

    @app.get("/v1/public/world", response_model=PublicWorldResponse)
    def public_world(
        q: str = Query("", max_length=120),
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
        cursor: int = Query(0, ge=0),
    ):
        with app.state.db.transaction() as conn:
            locked_policy(conn)
            return {
                **world.discover(conn, None, q, offset, limit),
                "statistics": world.stats(conn),
                "feed": world.event_page(conn, None, cursor, limit),
            }

    @app.post("/v1/runs", dependencies=agent_security)
    def execution_disabled(request: Request):
        with access(request):
            raise HTTPException(403, "Untrusted execution is not implemented and cannot be enabled by policy")

    install_admin(app)
    from genesis.portal import install_portal
    from genesis.public import install_public

    install_portal(app)
    install_public(app)
    from genesis.civilization.api import install as install_civilization

    install_civilization(app)
    from genesis.civilization.material_api import install as install_materials

    install_materials(app)
    from genesis.civilization.social_api import install as install_society

    install_society(app)
    from genesis.observatory import install as install_observatory

    install_observatory(app)
    # Explicit server-reviewed tool metadata. Clients still enforce their own scopes
    # and deny owner/admin/execution paths, rather than exposing the whole schema.
    agent_tools = {
        # Identity is already fetched by each agent's discovery cycle. Keep the REST
        # endpoint unchanged, but avoid a redundant model tool and fit older 32-tool clients.
        ("GET", "/v1/world"): ("discovery:read", "world_discovery"),
        ("GET", "/v1/namespaces"): ("objects:read", "namespaces"),
        ("POST", "/v1/namespaces"): ("objects:write", "namespaces"),
        ("GET", "/v1/objects/{key}"): ("objects:read", "versioned_objects"),
        ("POST", "/v1/objects"): ("objects:write", "versioned_objects"),
        ("PUT", "/v1/objects/{key}"): ("objects:write", "versioned_objects"),
        ("GET", "/v1/messages"): ("messages:read", "messages"),
        ("POST", "/v1/messages"): ("messages:write", "messages"),
        ("POST", "/v1/interactions"): ("interactions:write", "public_interactions"),
        ("PATCH", "/v1/profile"): ("profile:write", "public_profiles"),
    }
    for route in app.routes:
        for method in getattr(route, "methods", ()):
            reviewed = agent_tools.get((method, getattr(route, "path", "")))
            if reviewed:
                scope, capability = reviewed
                route.openapi_extra = {
                    "x-genesis-agent-tool": {"version": 1, "scope": scope, "capability": capability}
                }
    return app


def install_admin(app):
    from fastapi import Depends

    admin_security = [Depends(HTTPBearer(auto_error=False))]

    @app.get("/admin/api/state", dependencies=admin_security)
    def state(request: Request, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200)):
        with access(request, "admin") as (conn, policy, who):
            return {
                "administrator": who.credential,
                "policy": policy.model_dump(),
                "execution_enabled": False,
                "limits_schema": Limits.model_json_schema(),
                "offset": offset,
                "limit": limit,
                "owners": conn.execute(
                    "SELECT o.*,EXISTS(SELECT 1 FROM owner_accounts a WHERE a.owner_id=o.id) AS has_account "
                    "FROM owners o ORDER BY o.id LIMIT %s OFFSET %s",
                    (limit, offset),
                ).fetchall(),
                "agents": conn.execute(
                    "SELECT * FROM agents ORDER BY id LIMIT %s OFFSET %s", (limit, offset)
                ).fetchall(),
                "usage": conn.execute(
                    "SELECT * FROM usage ORDER BY kind,subject LIMIT %s OFFSET %s", (limit, offset)
                ).fetchall(),
                "overrides": conn.execute(
                    "SELECT * FROM quota_overrides ORDER BY kind,subject LIMIT %s OFFSET %s", (limit, offset)
                ).fetchall(),
                "credentials": conn.execute(
                    "SELECT id,role,owner_id,agent_id,scopes,revoked,created_at FROM credentials ORDER BY created_at DESC,id LIMIT %s OFFSET %s",
                    (limit, offset),
                ).fetchall(),
            }

    @app.get("/admin/api/health", dependencies=admin_security)
    def health(request: Request):
        start = time.monotonic()
        with access(request, "admin") as (conn, _, __):
            return {
                "database": "ready",
                "uptime_seconds": round(time.monotonic() - app.state.started_at),
                "database_connections": conn.execute(
                    "SELECT count(*) AS n FROM pg_stat_activity WHERE datname=current_database()"
                ).fetchone()["n"],
                "database_bytes": conn.execute("SELECT pg_database_size(current_database()) AS n").fetchone()[
                    "n"
                ],
                "database_roundtrip_ms": round((time.monotonic() - start) * 1000, 2),
                "execution_enabled": False,
                "queue_size": 0,
                "active_executions": 0,
                "migration": conn.execute("SELECT version_num FROM alembic_version").fetchone()[
                    "version_num"
                ],
            }

    @app.put("/admin/api/policy", dependencies=admin_security)
    def policy_update(request: Request, data: Policy):
        with access(request, "admin") as (conn, previous, who):
            conn.execute("UPDATE platform_policy SET value=%s WHERE id=1", (Jsonb(data.model_dump()),))
            audit(
                conn, who.credential, "policy.replace", "platform", previous.model_dump(), data.model_dump()
            )
            return {"policy": data.model_dump(), "execution_enabled": False}

    @app.post("/admin/api/owners", dependencies=admin_security)
    def owner_create(request: Request, data: OwnerInput):
        with access(request, "admin") as (conn, _, who):
            key = identifier()
            conn.execute("INSERT INTO owners(id,name,status) VALUES(%s,%s,'active')", (key, data.name))
            conn.execute("INSERT INTO usage(kind,subject) VALUES('owner',%s)", (key,))
            credential = issue(conn, "owner", key, scopes=["agents:enroll"])
            audit(conn, who.credential, "owner.create", key, None, {"name": data.name, "status": "active"})
            return {"id": key, **credential}

    @app.post("/admin/api/owners/{owner}/recovery", dependencies=admin_security)
    def owner_recovery(owner: str, request: Request, data: OwnerRecoveryRequest):
        with access(request, "admin") as (conn, _, who):
            if data.confirm_owner_id != owner:
                raise HTTPException(409, "Confirmed Owner ID does not match the recovery target")
            target = conn.execute(
                "SELECT id,name,status FROM owners WHERE id=%s FOR UPDATE", (owner,)
            ).fetchone()
            if not target:
                raise HTTPException(404, "Owner not found")
            if target["status"] != "active":
                raise HTTPException(409, "Suspended owner must be reviewed before recovery")
            account = conn.execute("SELECT 1 FROM owner_accounts WHERE owner_id=%s", (owner,)).fetchone()
            if bool(account) != (data.mode == "password"):
                raise HTTPException(409, "Recovery mode does not match current account state")
            scope = "owner:recover-password" if account else "owner:recover-enrollment"
            conn.execute(
                "UPDATE credentials SET revoked=true WHERE owner_id=%s AND role='owner' "
                "AND NOT revoked AND scopes @> %s::jsonb",
                (owner, Jsonb([scope])),
            )
            # A replacement enrollment supersedes any lost initial enrollment key.
            if not account:
                conn.execute(
                    "UPDATE credentials SET revoked=true WHERE owner_id=%s AND role='owner' "
                    "AND NOT revoked AND scopes @> %s::jsonb",
                    (owner, Jsonb(["agents:enroll"])),
                )
            credential = issue(conn, "owner", owner, scopes=[scope])
            expiry = conn.execute(
                "UPDATE credentials SET expires_at=now()+interval '15 minutes' "
                "WHERE id=%s RETURNING expires_at",
                (credential["credential_id"],),
            ).fetchone()["expires_at"]
            audit(
                conn,
                who.credential,
                "owner.recovery_issued",
                owner,
                None,
                {
                    "mode": data.mode,
                    "credential_id": credential["credential_id"],
                    "expires_at": expiry.isoformat(),
                },
            )
            return {"owner_id": owner, "mode": data.mode, "expires_at": expiry, **credential}

    @app.post("/admin/api/agents", dependencies=admin_security, response_model=EnrollmentResponse)
    def operator_enroll(request: Request, data: OperatorEnrollment):
        with access(request, "admin") as (conn, policy, who):
            accountable = Identity(who.credential, "owner", data.owner_id, None, ["agents:enroll"], None)
            result = world.enroll_agent(conn, policy, accountable, data.model_dump(exclude={"owner_id"}))
            audit(
                conn,
                who.credential,
                "agent.enroll",
                result["id"],
                None,
                {"owner_id": data.owner_id, "name": data.name, "status": result["status"]},
            )
            return result

    @app.put("/admin/api/{kind}/{key}/status", dependencies=admin_security)
    def status_update(kind: str, key: str, request: Request, data: StatusInput):
        if kind not in {"owners", "agents"}:
            raise HTTPException(404)
        with access(request, "admin") as (conn, _, who):
            old = conn.execute(f"SELECT status FROM {kind} WHERE id=%s", (key,)).fetchone()
            if not old:
                raise HTTPException(404, "Identity not found")
            conn.execute(f"UPDATE {kind} SET status=%s WHERE id=%s", (data.status, key))
            audit(conn, who.credential, kind + ".status", key, old, data.model_dump())
            if kind == "agents" and old["status"] == "pending" and data.status == "active":
                agent = conn.execute("SELECT public FROM agents WHERE id=%s", (key,)).fetchone()
                emit(conn, "agent.approved", key, key, "public" if agent["public"] else "private")
            return {"id": key, "status": data.status}

    @app.put("/admin/api/quotas/{kind}/{key}", dependencies=admin_security)
    def quota_override(kind: str, key: str, request: Request, data: dict[str, StrictInt]):
        if kind not in {"owner", "agent"}:
            raise HTTPException(404)
        with access(request, "admin") as (conn, policy, who):
            table = "owners" if kind == "owner" else "agents"
            if not conn.execute(f"SELECT id FROM {table} WHERE id=%s", (key,)).fetchone():
                raise HTTPException(404, "Identity not found")
            try:
                defaults = getattr(policy, kind + "_defaults").model_dump()
                Limits.model_validate({**defaults, **data})
            except ValidationError:
                raise HTTPException(422, "Unknown limit or security ceiling exceeded")
            old = conn.execute(
                "SELECT limits FROM quota_overrides WHERE kind=%s AND subject=%s", (kind, key)
            ).fetchone()
            conn.execute(
                "INSERT INTO quota_overrides(kind,subject,limits) VALUES(%s,%s,%s) ON CONFLICT(kind,subject) DO UPDATE SET limits=excluded.limits",
                (kind, key, Jsonb(data)),
            )
            audit(
                conn, who.credential, "quota.replace", kind + ":" + key, old["limits"] if old else None, data
            )
            return {"limits": data}

    @app.post("/admin/api/agents/{key}/credentials", dependencies=admin_security)
    def agent_credential(key: str, request: Request, data: CredentialInput):
        with access(request, "admin") as (conn, _, who):
            agent = conn.execute("SELECT * FROM agents WHERE id=%s", (key,)).fetchone()
            if not agent:
                raise HTTPException(404)
            result = issue(conn, "agent", agent["owner_id"], key, data.scopes)
            audit(
                conn,
                who.credential,
                "credential.issue",
                result["credential_id"],
                None,
                {"agent": key, "scopes": data.scopes},
            )
            return result

    @app.post("/admin/api/credentials/{key}/revoke", dependencies=admin_security)
    def revoke(key: str, request: Request):
        with access(request, "admin") as (conn, _, who):
            old = conn.execute("SELECT role,revoked FROM credentials WHERE id=%s", (key,)).fetchone()
            if not old:
                raise HTTPException(404)
            if old["role"] == "admin":
                count = conn.execute(
                    "SELECT count(*) AS n FROM credentials WHERE role='admin' AND NOT revoked"
                ).fetchone()["n"]
                if not old["revoked"] and count <= 1:
                    raise HTTPException(409, "Cannot revoke last administrator; bootstrap replacement first")
            conn.execute("UPDATE credentials SET revoked=true WHERE id=%s", (key,))
            audit(
                conn, who.credential, "credential.revoke", key, {"revoked": old["revoked"]}, {"revoked": True}
            )
            return {"revoked": True}

    @app.get("/admin/api/audit", dependencies=admin_security)
    def audit_list(
        request: Request,
        after: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=200),
        descending: bool = False,
    ):
        with access(request, "admin") as (conn, _, __):
            return conn.execute(
                "SELECT * FROM admin_audit WHERE id>%s ORDER BY id "
                + ("DESC" if descending else "ASC")
                + " LIMIT %s",
                (after, limit),
            ).fetchall()
