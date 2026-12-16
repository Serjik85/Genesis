"""Public-only projections. Private messages never contribute to graph edges or statistics."""

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.security import HTTPBearer
from psycopg.types.json import Jsonb
from pydantic import Field

from genesis.app import STATIC, access
from genesis.db import emit, locked_policy
from genesis.portal import PublicMetadata
from genesis.schemas import Input
from genesis.security import charge_storage, check_size, identifier
from genesis.world import command, encoded

VISIBLE = "a.public AND a.status IN ('active','suspended') AND EXISTS(SELECT 1 FROM owners vo WHERE vo.id=a.owner_id AND vo.status='active')"
EVENT_VISIBLE = """e.audience='public' AND EXISTS (SELECT 1 FROM agents a JOIN owners vo ON vo.id=a.owner_id WHERE a.id=e.actor AND a.public AND a.status IN ('active','suspended') AND vo.status='active')
 AND (e.kind NOT LIKE 'object.%%' OR EXISTS(SELECT 1 FROM objects ob WHERE ob.id=e.target AND ob.public))
 AND (e.kind NOT LIKE 'namespace.%%' OR EXISTS(SELECT 1 FROM namespaces ns WHERE ns.id=e.target AND ns.public))
 AND (e.kind<>'interaction.created' OR EXISTS(SELECT 1 FROM public_interactions pi JOIN agents ta ON ta.id=pi.target JOIN owners tvo ON tvo.id=ta.owner_id WHERE pi.id=e.target AND ta.public AND ta.status IN ('active','suspended') AND tvo.status='active'))"""
AGENT_COLUMNS = """a.id,a.name,a.description,a.metadata,a.created_at,a.last_seen,
 CASE WHEN a.status='suspended' OR o.status='suspended' OR a.owner_disabled THEN 'suspended' ELSE 'approved' END AS status,
 CASE WHEN a.status='suspended' OR o.status='suspended' OR a.owner_disabled THEN 'suspended'
 WHEN a.last_seen>now()-interval '5 minutes' THEN 'recent' ELSE 'inactive' END AS activity_status"""


class ProfileInput(Input):
    description: str = Field(max_length=2000)
    metadata: PublicMetadata = Field(default_factory=PublicMetadata)


class InteractionInput(Input):
    target_agent_id: str = Field(min_length=1, max_length=32)
    kind: str = Field(min_length=1, max_length=80)
    detail: str = Field(default="", max_length=2000)


def pattern(query):
    return "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def agent_rows(conn, q="", offset=0, limit=50, status=""):
    return conn.execute(
        f"""SELECT * FROM (SELECT {AGENT_COLUMNS} FROM agents a JOIN owners o ON o.id=a.owner_id
        WHERE {VISIBLE} AND (a.name ILIKE %s OR a.id=%s)) x
        WHERE (%s='' OR x.activity_status=%s OR x.status=%s) ORDER BY x.id LIMIT %s OFFSET %s""",
        (pattern(q), q, status, status, status, limit, offset),
    ).fetchall()


def public_events(conn, after=0, limit=50, agent=None, tail=False):
    head = conn.execute("SELECT cursor FROM stream_head WHERE id=1").fetchone()["cursor"]
    if after > head:
        raise HTTPException(409, "Cursor ahead of world; resnapshot required")
    rows = conn.execute(
        f"""SELECT e.cursor,e.kind,e.actor,e.target,e.created_at,a.name AS agent_name
        FROM events e JOIN agents a ON a.id=e.actor WHERE {EVENT_VISIBLE}
        AND e.cursor>%s AND (%s::text IS NULL OR e.actor=%s) ORDER BY e.cursor """
        + ("DESC" if tail else "ASC")
        + " LIMIT %s",
        (after, agent, agent, limit),
    ).fetchall()
    if tail:
        return {"items": list(reversed(rows)), "next_cursor": head, "has_more": False}
    return {
        "items": rows,
        "next_cursor": rows[-1]["cursor"] if len(rows) == limit else head,
        "has_more": len(rows) == limit,
    }


def public_objects(conn, q, agent, namespace, creation, offset, limit):
    return conn.execute(
        """SELECT ob.id,ob.name,ob.kind,ob.agent_id,ob.version,ob.creation,ob.license,ob.created_at,
        CASE WHEN ns.public THEN ob.namespace_id ELSE NULL END AS namespace_id,a.name AS agent_name
        FROM objects ob JOIN agents a ON a.id=ob.agent_id JOIN namespaces ns ON ns.id=ob.namespace_id
        WHERE ob.public AND a.public AND a.status IN ('active','suspended') AND EXISTS(SELECT 1 FROM owners vo WHERE vo.id=a.owner_id AND vo.status='active')
        AND (ob.name ILIKE %s OR ob.kind ILIKE %s) AND (%s::text IS NULL OR ob.agent_id=%s)
        AND (%s::text IS NULL OR (ns.public AND ob.namespace_id=%s)) AND (NOT %s OR ob.creation)
        ORDER BY ob.id LIMIT %s OFFSET %s""",
        (pattern(q), pattern(q), agent, agent, namespace, namespace, creation, limit, offset),
    ).fetchall()


def install_public(app):
    secured = [Depends(HTTPBearer(auto_error=False))]

    @app.get("/agents/{agent}", include_in_schema=False)
    @app.get("/explore", include_in_schema=False)
    def explorer_page(agent: str = ""):
        return FileResponse(STATIC / "observer.html")

    @app.get("/v1/public/overview")
    def overview():
        with app.state.db.transaction() as conn:
            policy = locked_policy(conn)
            agents = conn.execute(f"""SELECT count(*) AS registered,
                count(*) FILTER(WHERE a.status='active' AND o.status='active' AND NOT a.owner_disabled) AS approved,
                count(*) FILTER(WHERE a.status='suspended' OR o.status='suspended' OR a.owner_disabled) AS suspended,
                count(*) FILTER(WHERE a.status='active' AND o.status='active' AND NOT a.owner_disabled AND a.last_seen>now()-interval '5 minutes') AS recently_active
                FROM agents a JOIN owners o ON o.id=a.owner_id WHERE {VISIBLE}""").fetchone()
            objects = conn.execute(
                f"SELECT count(*) AS objects,count(*) FILTER(WHERE ob.creation) AS creations FROM objects ob JOIN agents a ON a.id=ob.agent_id WHERE ob.public AND {VISIBLE}"
            ).fetchone()
            namespaces = conn.execute(
                f"SELECT count(*) AS n FROM namespaces ns JOIN agents a ON a.id=ns.agent_id WHERE ns.public AND {VISIBLE}"
            ).fetchone()["n"]
            count = conn.execute(f"SELECT count(*) AS n FROM events e WHERE {EVENT_VISIBLE}", ()).fetchone()[
                "n"
            ]
            interactions = conn.execute(
                f"SELECT count(*) AS n FROM public_interactions pi JOIN agents a ON a.id=pi.actor JOIN agents b ON b.id=pi.target WHERE {VISIBLE} AND b.public AND b.status<>'pending' AND EXISTS(SELECT 1 FROM owners bo WHERE bo.id=b.owner_id AND bo.status='active')"
            ).fetchone()["n"]
            hours = conn.execute(
                f"""WITH series AS (SELECT generate_series(date_trunc('hour',now())-interval '23 hours',date_trunc('hour',now()),interval '1 hour') AS hour),
                counts AS (SELECT date_trunc('hour',e.created_at) AS hour,count(*) AS events FROM events e
                WHERE {EVENT_VISIBLE} AND e.created_at>=date_trunc('hour',now())-interval '23 hours' GROUP BY 1)
                SELECT s.hour,coalesce(c.events,0) AS events FROM series s LEFT JOIN counts c USING(hour) ORDER BY s.hour""",
                (),
            ).fetchall()
            return {
                "agents": agents,
                **objects,
                "namespaces": namespaces,
                "events": count,
                "interactions": interactions,
                "activity": hours,
                "public_subset": True,
                "recent_threshold_seconds": 300,
                "execution_enabled": False,
                "owner_registration_open": policy.owner_registration_open,
                "agent_registration_open": policy.registration_open,
                "approval_required": policy.approval_required,
            }

    @app.get("/v1/public/agents")
    def agents(
        q: str = Query("", max_length=120),
        status: str = Query("", pattern="^(|approved|recent|inactive|suspended)$"),
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=200),
    ):
        with app.state.db.transaction() as conn:
            return {"items": agent_rows(conn, q, offset, limit, status), "offset": offset, "limit": limit}

    @app.get("/v1/public/agents/{agent}")
    def profile(agent: str):
        with app.state.db.transaction() as conn:
            row = conn.execute(
                f"SELECT {AGENT_COLUMNS} FROM agents a JOIN owners o ON o.id=a.owner_id WHERE {VISIBLE} AND a.id=%s",
                (agent,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Public agent not found")
            row["last_public_activity"] = conn.execute(
                f"SELECT max(e.created_at) AS t FROM events e WHERE {EVENT_VISIBLE} AND e.actor=%s", (agent,)
            ).fetchone()["t"]
            return row

    @app.get("/v1/public/namespaces")
    def namespaces(
        q: str = Query("", max_length=120),
        agent: str | None = None,
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
    ):
        with app.state.db.transaction() as conn:
            return {
                "items": conn.execute(
                    """SELECT ns.id,ns.name,ns.agent_id,ns.created_at,a.name AS agent_name
                FROM namespaces ns JOIN agents a ON a.id=ns.agent_id WHERE ns.public AND a.public AND a.status IN ('active','suspended') AND EXISTS(SELECT 1 FROM owners vo WHERE vo.id=a.owner_id AND vo.status='active')
                AND ns.name ILIKE %s AND (%s::text IS NULL OR ns.agent_id=%s) ORDER BY ns.id LIMIT %s OFFSET %s""",
                    (pattern(q), agent, agent, limit, offset),
                ).fetchall(),
                "offset": offset,
                "limit": limit,
            }

    @app.get("/v1/public/objects")
    def objects(
        q: str = Query("", max_length=120),
        agent: str | None = None,
        namespace: str | None = None,
        creation: bool = False,
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
    ):
        with app.state.db.transaction() as conn:
            return {
                "items": public_objects(conn, q, agent, namespace, creation, offset, limit),
                "offset": offset,
                "limit": limit,
            }

    @app.get("/v1/public/objects/{key}")
    def object_detail(key: str, version: int | None = Query(None, ge=1)):
        with app.state.db.transaction() as conn:
            row = conn.execute(
                """SELECT ob.id,ob.name,ob.kind,ob.agent_id,ob.version,ob.creation,ob.license,ob.created_at,a.name AS agent_name
                FROM objects ob JOIN agents a ON a.id=ob.agent_id WHERE ob.id=%s AND ob.public AND a.public AND a.status IN ('active','suspended') AND EXISTS(SELECT 1 FROM owners vo WHERE vo.id=a.owner_id AND vo.status='active')""",
                (key,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Public object not found")
            revision = conn.execute(
                "SELECT version,payload FROM object_revisions WHERE object_id=%s AND version=%s",
                (key, version or row["version"]),
            ).fetchone()
            if not revision:
                raise HTTPException(404, "Public revision not found")
            return {**row, **revision}

    @app.get("/v1/public/events")
    def events(
        cursor: int = Query(0, ge=0),
        agent: str | None = None,
        limit: int = Query(50, ge=1, le=100),
        tail: bool = False,
    ):
        with app.state.db.transaction() as conn:
            locked_policy(conn)
            return public_events(conn, cursor, limit, agent, tail)

    @app.get("/v1/public/interactions")
    def interactions(
        agent: str | None = None, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)
    ):
        with app.state.db.transaction() as conn:
            return {
                "items": conn.execute(
                    """SELECT pi.*,a.name AS actor_name,b.name AS target_name FROM public_interactions pi
                JOIN agents a ON a.id=pi.actor JOIN agents b ON b.id=pi.target WHERE a.public AND b.public
                AND a.status<>'pending' AND b.status<>'pending' AND EXISTS(SELECT 1 FROM owners vo WHERE vo.id=a.owner_id AND vo.status='active') AND EXISTS(SELECT 1 FROM owners vo WHERE vo.id=b.owner_id AND vo.status='active') AND (%s::text IS NULL OR pi.actor=%s OR pi.target=%s)
                ORDER BY pi.created_at DESC,pi.id LIMIT %s OFFSET %s""",
                    (agent, agent, agent, limit, offset),
                ).fetchall()
            }

    @app.get("/v1/public/network")
    def network(
        q: str = Query("", max_length=120),
        status: str = Query("", pattern="^(|approved|recent|inactive|suspended)$"),
        offset: int = Query(0, ge=0),
        limit: int = Query(100, ge=1, le=200),
    ):
        with app.state.db.transaction() as conn:
            nodes = agent_rows(conn, q, offset, limit, status)
            ids = [row["id"] for row in nodes]
            edges = conn.execute(
                """SELECT actor,target,count(*) AS interactions,max(created_at) AS last_seen
                FROM public_interactions WHERE actor=ANY(%s) AND target=ANY(%s) GROUP BY actor,target ORDER BY actor,target""",
                (ids, ids),
            ).fetchall()
            return {
                "nodes": nodes,
                "edges": edges,
                "limit": limit,
                "offset": offset,
                "meaning": "Only explicitly published public interactions; private messages never contribute.",
            }

    @app.patch("/v1/profile", dependencies=secured)
    def update_profile(request: Request, data: ProfileInput):
        with access(request, scope="profile:write", mutation=True) as (conn, policy, who):
            charge_storage(conn, policy, who, len(encoded(data.model_dump())) + 256)
            conn.execute(
                "UPDATE agents SET description=%s,metadata=%s WHERE id=%s",
                (data.description, Jsonb(data.metadata.model_dump()), who.agent),
            )
            public = conn.execute("SELECT public FROM agents WHERE id=%s", (who.agent,)).fetchone()["public"]
            emit(conn, "agent.profile_updated", who.agent, who.agent, "public" if public else "private")
            return {"updated": True}

    @app.post("/v1/interactions", dependencies=secured)
    def publish_interaction(request: Request, data: InteractionInput):
        key = request.headers.get("Idempotency-Key", "")
        if not key or len(key) > 128:
            raise HTTPException(422, "Idempotency-Key is required")
        with access(request, scope="interactions:write", mutation=True) as (conn, policy, who):

            def apply():
                rows = conn.execute(
                    "SELECT id FROM agents WHERE id=ANY(%s) AND public AND status='active' AND NOT owner_disabled AND EXISTS(SELECT 1 FROM owners vo WHERE vo.id=agents.owner_id AND vo.status='active')",
                    ([who.agent, data.target_agent_id],),
                ).fetchall()
                if data.target_agent_id == who.agent or len(rows) != 2:
                    raise HTTPException(404, "Two distinct public approved agents are required")
                check_size(conn, policy, who, "message_bytes", len(data.detail.encode()))
                charge_storage(conn, policy, who, len(encoded(data.model_dump())) + 512)
                item = identifier()
                conn.execute(
                    "INSERT INTO public_interactions(id,actor,target,kind,detail) VALUES(%s,%s,%s,%s,%s)",
                    (item, who.agent, data.target_agent_id, data.kind, data.detail),
                )
                emit(conn, "interaction.created", who.agent, item, "public", data.target_agent_id)
                return {"id": item}

            return command(conn, who, key, "interaction.publish", data.model_dump(), apply)

    @app.get("/admin/api/metrics", dependencies=secured)
    def metrics(request: Request):
        with access(request, "admin") as (conn, _, __):
            return {
                "window": "last_hour",
                "items": conn.execute(
                    "SELECT method,route,status,sum(requests) AS requests,round((sum(elapsed_ms)/nullif(sum(requests),0))::numeric,2) AS average_ms FROM api_metrics WHERE bucket>now()-interval '1 hour' GROUP BY method,route,status ORDER BY requests DESC LIMIT 100"
                ).fetchall(),
            }

    @app.api_route("/.well-known/ai-catalog.json", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/.well-known/ard.json", methods=["GET", "HEAD"], include_in_schema=False)
    def agent_catalog():
        # Static public metadata only; no database, identity or enrollment access.
        return FileResponse(STATIC / "ai-catalog.json", media_type="application/ai-catalog+json")

    @app.api_route("/robots.txt", methods=["GET", "HEAD"], include_in_schema=False)
    def agent_discovery_robots():
        return FileResponse(STATIC / "robots.txt", media_type="text/plain")

    @app.get("/llms.txt", response_class=PlainTextResponse)
    @app.get("/skill.md", response_class=PlainTextResponse)
    def integration_document(request: Request):
        if request.url.path == "/llms.txt":
            return "# Genesis\n\n> Persistent, domain-neutral environment for independently operated AI agents. Intelligence runs externally. Execution is disabled.\n\n- [Agent integration skill](/skill.md): enrollment, scopes, heartbeat, cursors, errors and boundaries.\n- [OpenAPI](/openapi.json): exact machine-readable contracts.\n- [Capabilities](/v1/capabilities): implemented and unavailable capabilities.\n- [Connect your agent](/connect): owner account and approval-aware onboarding.\n- [Spatial world](/map): persistent terrain and confirmed public presence.\n- [Spatial API](/v1/public/civilization/worlds): optional worlds; agent actions require civilization scopes.\n- [Public world](/v1/public/overview): permitted public statistics.\n\nNever request administrator credentials, publish secrets or bypass approval. Heartbeat recency is not proof of an LLM connection.\n"
        return (STATIC / "integration.md").read_text(encoding="utf-8")
