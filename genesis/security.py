import hashlib
import secrets
from dataclasses import dataclass

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from genesis.config import Limits


def identifier():
    return secrets.token_hex(16)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue(conn, role, owner=None, agent=None, scopes=()):
    token = "gn_" + secrets.token_urlsafe(32)
    key = identifier()
    conn.execute(
        "INSERT INTO credentials(id,digest,role,owner_id,agent_id,scopes) VALUES(%s,%s,%s,%s,%s,%s)",
        (key, digest(token), role, owner, agent, Jsonb(list(scopes))),
    )
    return {"credential_id": key, "token": token}


@dataclass
class Identity:
    credential: str
    role: str
    owner: str | None
    agent: str | None
    scopes: list[str]
    status: str | None


def authenticate(conn, token, role=None, scope=None, pending=False):
    row = conn.execute(
        """SELECT c.*, a.status AS agent_status, a.owner_disabled, o.status AS owner_status
        FROM credentials c LEFT JOIN agents a ON a.id=c.agent_id
        LEFT JOIN owners o ON o.id=c.owner_id WHERE c.digest=%s AND NOT c.revoked
        AND (c.expires_at IS NULL OR c.expires_at>now())""",
        (digest(token),),
    ).fetchone()
    if not row:
        raise HTTPException(401, "Invalid or revoked credential", headers={"WWW-Authenticate": "Bearer"})
    if role and row["role"] != role:
        raise HTTPException(403, "Wrong credential role")
    if row["owner_status"] == "suspended" or row["agent_status"] == "suspended" or row["owner_disabled"]:
        raise HTTPException(403, "Identity suspended")
    if row["role"] == "agent" and row["agent_status"] != "active" and not pending:
        raise HTTPException(403, "Enrollment awaiting approval")
    if scope and scope not in row["scopes"]:
        raise HTTPException(403, "Missing scope: " + scope)
    return Identity(
        row["id"], row["role"], row["owner_id"], row["agent_id"], row["scopes"], row["agent_status"]
    )


def limits_for(conn, policy, kind, subject):
    defaults = getattr(policy, kind + "_defaults").model_dump()
    row = conn.execute(
        "SELECT limits FROM quota_overrides WHERE kind=%s AND subject=%s", (kind, subject)
    ).fetchone()
    if row:
        defaults.update(row["limits"])
    return Limits.model_validate(defaults)


def subjects(conn, policy, who):
    result = [("global", "global", policy.global_limits)]
    if who.owner:
        result.append(("owner", who.owner, limits_for(conn, policy, "owner", who.owner)))
    if who.agent:
        result.append(("agent", who.agent, limits_for(conn, policy, "agent", who.agent)))
    return result


def charge_request(conn, policy, who):
    minute = conn.execute("SELECT floor(extract(epoch from clock_timestamp())/60)::bigint AS n").fetchone()[
        "n"
    ]
    rows = []
    for kind, subject, limits in subjects(conn, policy, who):
        conn.execute("INSERT INTO usage(kind,subject) VALUES(%s,%s) ON CONFLICT DO NOTHING", (kind, subject))
        row = conn.execute("SELECT * FROM usage WHERE kind=%s AND subject=%s", (kind, subject)).fetchone()
        count = row["requests"] if row["minute"] == minute else 0
        if count >= limits.requests_per_minute:
            raise HTTPException(429, f"{kind} request quota exceeded", headers={"Retry-After": "60"})
        rows.append((kind, subject, count + 1))
    for kind, subject, count in rows:
        conn.execute(
            "UPDATE usage SET minute=%s,requests=%s WHERE kind=%s AND subject=%s",
            (minute, count, kind, subject),
        )


def charge_storage(conn, policy, who, size):
    for kind, subject, limits in subjects(conn, policy, who):
        conn.execute("INSERT INTO usage(kind,subject) VALUES(%s,%s) ON CONFLICT DO NOTHING", (kind, subject))
        used = conn.execute(
            "SELECT storage_bytes FROM usage WHERE kind=%s AND subject=%s", (kind, subject)
        ).fetchone()["storage_bytes"]
        if used + size > limits.storage_bytes:
            raise HTTPException(429, f"{kind} storage quota exceeded")
        conn.execute(
            "UPDATE usage SET storage_bytes=storage_bytes+%s WHERE kind=%s AND subject=%s",
            (size, kind, subject),
        )


def check_size(conn, policy, who, field, size):
    for kind, _, limits in subjects(conn, policy, who):
        if size > getattr(limits, field):
            raise HTTPException(413, f"{kind} {field} limit exceeded")
