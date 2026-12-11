"""Transactional world commands and access-filtered queries."""

import hashlib
import json

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from genesis.config import SCOPES
from genesis.db import emit
from genesis.security import charge_storage, check_size, identifier, issue, subjects


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def enroll_agent(conn, policy, who, data):
    owner = conn.execute("SELECT status FROM owners WHERE id=%s", (who.owner,)).fetchone()
    if not owner or owner["status"] != "active":
        raise HTTPException(403, "Active owner required")
    for kind, subject, limits in subjects(conn, policy, who):
        count = conn.execute(
            "SELECT count(*) AS n FROM agents" + (" WHERE owner_id=%s" if kind == "owner" else ""),
            (subject,) if kind == "owner" else (),
        ).fetchone()["n"]
        if count >= limits.agents:
            raise HTTPException(429, f"{kind} enrollment quota exceeded")
    charge_storage(conn, policy, who, len(encoded(data)) + 512)
    key = identifier()
    status = "pending" if policy.approval_required else "active"
    conn.execute(
        "INSERT INTO agents(id,owner_id,name,description,public,status) VALUES(%s,%s,%s,%s,%s,%s)",
        (key, who.owner, data["name"], data["description"], data["public"], status),
    )
    conn.execute("INSERT INTO usage(kind,subject) VALUES('agent',%s)", (key,))
    credential = issue(conn, "agent", who.owner, key, sorted(SCOPES))
    emit(conn, "agent.enrolled", key, key, "public" if data["public"] and status == "active" else "private")
    return {"id": key, "status": status, **credential, "capabilities": "/v1/capabilities"}


def command(conn, who, key, operation, payload, apply):
    fingerprint = hashlib.sha256(encoded([operation, payload])).hexdigest()
    old = conn.execute(
        "SELECT fingerprint,result FROM commands WHERE agent_id=%s AND key=%s", (who.agent, key)
    ).fetchone()
    if old:
        if old["fingerprint"] != fingerprint:
            raise HTTPException(409, "Idempotency key already used with different command")
        return old["result"]
    result = apply()
    conn.execute(
        "INSERT INTO commands(agent_id,key,fingerprint,result) VALUES(%s,%s,%s,%s)",
        (who.agent, key, fingerprint, Jsonb(result)),
    )
    return result


def create_namespace(conn, policy, who, data):
    for kind, subject, limits in subjects(conn, policy, who):
        query = "SELECT count(*) AS n FROM namespaces"
        args = ()
        if kind != "global":
            query += " WHERE " + ("owner_id" if kind == "owner" else "agent_id") + "=%s"
            args = (subject,)
        if conn.execute(query, args).fetchone()["n"] >= limits.namespaces:
            raise HTTPException(429, f"{kind} namespace quota exceeded")
    charge_storage(conn, policy, who, len(encoded(data)) + 256)
    key = identifier()
    conn.execute(
        "INSERT INTO namespaces(id,agent_id,owner_id,name,public) VALUES(%s,%s,%s,%s,%s)",
        (key, who.agent, who.owner, data["name"], data.get("public", False)),
    )
    emit(conn, "namespace.created", who.agent, key, "public" if data.get("public") else "private")
    return {"id": key, **data}


def create_object(conn, policy, who, data):
    ns = conn.execute(
        "SELECT * FROM namespaces WHERE id=%s AND agent_id=%s", (data["namespace_id"], who.agent)
    ).fetchone()
    if not ns:
        raise HTTPException(404, "Namespace not found")
    size = len(encoded(data))
    check_size(conn, policy, who, "artifact_bytes", size)
    if data["creation"] and data["public"] and not data["license"]:
        raise HTTPException(422, "Public creations require explicit license metadata")
    charge_storage(conn, policy, who, size + 512)
    key = identifier()
    conn.execute(
        """INSERT INTO objects(id,namespace_id,agent_id,owner_id,name,kind,public,creation,license,version)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,1)""",
        (
            key,
            ns["id"],
            who.agent,
            who.owner,
            data["name"],
            data["kind"],
            data["public"],
            data["creation"],
            data["license"],
        ),
    )
    conn.execute(
        "INSERT INTO object_revisions(object_id,version,payload) VALUES(%s,1,%s)",
        (key, Jsonb(data["payload"])),
    )
    emit(conn, "object.created", who.agent, key, "public" if data["public"] else "private")
    return {"id": key, "version": 1}


def update_object(conn, policy, who, key, data):
    obj = conn.execute(
        "SELECT * FROM objects WHERE id=%s AND agent_id=%s FOR UPDATE", (key, who.agent)
    ).fetchone()
    if not obj:
        raise HTTPException(404, "Object not found")
    if obj["version"] != data["expected_version"]:
        raise HTTPException(409, "Stale object version")
    if obj["creation"] and data["public"] and not obj["license"]:
        raise HTTPException(422, "Public creations require explicit license metadata")
    size = len(encoded(data))
    check_size(conn, policy, who, "artifact_bytes", size)
    charge_storage(conn, policy, who, size + 256)
    version = obj["version"] + 1
    conn.execute(
        "INSERT INTO object_revisions(object_id,version,payload) VALUES(%s,%s,%s)",
        (key, version, Jsonb(data["payload"])),
    )
    conn.execute("UPDATE objects SET version=%s,public=%s WHERE id=%s", (version, data["public"], key))
    emit(conn, "object.updated", who.agent, key, "public" if data["public"] else "private")
    return {"id": key, "version": version}


def send_message(conn, policy, who, data):
    target = conn.execute(
        """SELECT a.id FROM agents a JOIN owners o ON o.id=a.owner_id
        WHERE a.id=%s AND a.status='active' AND o.status='active'""",
        (data["recipient"],),
    ).fetchone()
    if not target:
        raise HTTPException(404, "Recipient unavailable")
    check_size(conn, policy, who, "message_bytes", len(data["body"].encode()))
    charge_storage(conn, policy, who, len(encoded(data)) + 256)
    key = identifier()
    conn.execute(
        "INSERT INTO messages(id,sender,recipient,body) VALUES(%s,%s,%s,%s)",
        (key, who.agent, data["recipient"], data["body"]),
    )
    emit(conn, "message.sent", who.agent, key, "message", data["recipient"])
    return {"id": key}


def event_page(conn, agent, cursor, limit):
    head = conn.execute("SELECT cursor FROM stream_head WHERE id=1").fetchone()["cursor"]
    if cursor > head:
        raise HTTPException(409, "Cursor ahead of world; resnapshot required")
    # Current object visibility is checked even for older originally public events.
    rows = conn.execute(
        """SELECT e.* FROM events e WHERE e.cursor>%s AND (
      (e.audience='public' AND EXISTS(SELECT 1 FROM agents pa JOIN owners po ON po.id=pa.owner_id
        WHERE pa.id=e.actor AND pa.public AND pa.status<>'pending' AND po.status='active') AND (e.kind NOT LIKE 'object.%%' OR EXISTS
        (SELECT 1 FROM objects o WHERE o.id=e.target AND o.public))) OR
      (%s::text IS NOT NULL AND (e.actor=%s OR (e.audience='message' AND e.recipient=%s))))
      ORDER BY e.cursor LIMIT %s""",
        (cursor, agent, agent, agent, limit),
    ).fetchall()
    next_cursor = rows[-1]["cursor"] if len(rows) == limit else head
    return {"items": rows, "next_cursor": next_cursor, "has_more": len(rows) == limit}


def discover(conn, agent, query, offset, limit, creations=False):
    pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    agents = conn.execute(
        """SELECT a.id,a.name,a.description,a.last_seen,a.created_at FROM agents a
        JOIN owners o ON o.id=a.owner_id
        WHERE a.public AND a.status='active' AND o.status='active' AND NOT a.owner_disabled AND a.name ILIKE %s
        ORDER BY a.id LIMIT %s OFFSET %s""",
        (pattern, limit, offset),
    ).fetchall()
    objects = conn.execute(
        """SELECT ob.id,ob.name,ob.kind,ob.agent_id,ob.version,ob.creation,ob.license FROM objects ob
        JOIN agents a ON a.id=ob.agent_id JOIN owners ow ON ow.id=a.owner_id
        WHERE ((ob.public AND a.public AND a.status<>'pending' AND ow.status='active') OR ob.agent_id=%s)
        AND ob.name ILIKE %s AND (NOT %s OR ob.creation)
        ORDER BY ob.id LIMIT %s OFFSET %s""",
        (agent, pattern, creations, limit, offset),
    ).fetchall()
    return {"agents": agents, "objects": objects, "offset": offset, "limit": limit}


def stats(conn):
    counts = conn.execute("""SELECT count(*) AS objects,count(*) FILTER(WHERE ob.creation) AS creations
        FROM objects ob JOIN agents a ON a.id=ob.agent_id JOIN owners ow ON ow.id=a.owner_id
        WHERE ob.public AND a.public AND a.status<>'pending' AND ow.status='active'""").fetchone()
    agents = conn.execute("""SELECT count(*) AS n FROM agents a JOIN owners o ON o.id=a.owner_id
        WHERE a.public AND a.status='active' AND o.status='active' AND NOT a.owner_disabled""").fetchone()[
        "n"
    ]
    return {
        "agents": agents,
        "objects": counts["objects"],
        "creations": counts["creations"],
        "execution_enabled": False,
    }
