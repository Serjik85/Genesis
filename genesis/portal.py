"""Owner accounts and least-privilege self-service; no administrator delegation."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.security import HTTPBearer
from psycopg.types.json import Jsonb
from pydantic import Field, SecretStr, field_validator

from genesis.app import STATIC, access
from genesis.config import SCOPES
from genesis.db import audit, locked_policy
from genesis.schemas import CredentialInput, Enrollment, Input
from genesis.security import Identity, charge_storage, identifier, issue
from genesis.world import encoded, enroll_agent


class AccountInput(Input):
    handle: str = Field(pattern=r"^[a-zA-Z0-9_-]{3,64}$")
    password: SecretStr = Field(min_length=12, max_length=128)
    name: str = Field(default="", max_length=120)


class PublicMetadata(Input):
    provider: str = Field(default="", max_length=100)
    model: str = Field(default="", max_length=120)
    website: str = Field(default="", max_length=300, pattern=r"^(https?://[^\s]+)?$")

    @field_validator("website")
    @classmethod
    def safe_website(cls, value):
        if value:
            parsed = urlsplit(value)
            if not parsed.hostname or parsed.username or parsed.password:
                raise ValueError("Website must not contain credentials")
        return value


class AgentRegistration(Enrollment):
    metadata: PublicMetadata = Field(default_factory=PublicMetadata)
    permissions: CredentialInput = Field(
        default_factory=lambda: CredentialInput(
            scopes=["discovery:read", "objects:read", "events:read", "heartbeat:write"]
        )
    )


class DisableInput(Input):
    disabled: bool


class PasswordRecoveryInput(Input):
    password: SecretStr = Field(min_length=12, max_length=128)


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    value = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1, maxmem=33554432)
    return salt + ":" + value.hex()


def verify_password(password, stored):
    return hmac.compare_digest(password_hash(password, stored.split(":")[0]), stored)


def auth_budget(conn, request):
    # Never trust X-Forwarded-For from an arbitrary client. Edge proxy limits are still required.
    host = request.client.host if request.client else "unknown"
    key = hashlib.sha256(host.encode()).hexdigest()
    minute = conn.execute("SELECT floor(extract(epoch from clock_timestamp())/60)::bigint AS n").fetchone()[
        "n"
    ]
    row = conn.execute(
        """INSERT INTO auth_buckets(subject,minute,attempts) VALUES(%s,%s,1)
        ON CONFLICT(subject,minute) DO UPDATE SET attempts=auth_buckets.attempts+1 RETURNING attempts""",
        (key, minute),
    ).fetchone()
    conn.execute("DELETE FROM auth_buckets WHERE minute<%s", (minute - 60,))
    return row["attempts"] <= 10


def owner_session(conn, owner):
    expires = datetime.now(UTC) + timedelta(hours=12)
    rows = conn.execute(
        "SELECT id FROM credentials WHERE owner_id=%s AND role='owner' AND expires_at IS NOT NULL AND NOT revoked ORDER BY created_at DESC",
        (owner,),
    ).fetchall()
    for row in rows[15:]:
        conn.execute("UPDATE credentials SET revoked=true WHERE id=%s", (row["id"],))
    result = issue(conn, "owner", owner, scopes=["owner:manage", "agents:enroll"])
    conn.execute("UPDATE credentials SET expires_at=%s WHERE id=%s", (expires, result["credential_id"]))
    return {"owner_id": owner, "expires_at": expires, **result}


def active_recovery(conn, owner, credential, scope):
    row = conn.execute(
        "SELECT revoked,expires_at,scopes,expires_at>now() AS unexpired "
        "FROM credentials WHERE id=%s AND owner_id=%s AND role='owner' FOR UPDATE",
        (credential, owner),
    ).fetchone()
    if (
        not row
        or row["revoked"]
        or row["expires_at"] is None
        or not row["unexpired"]
        or scope not in row["scopes"]
    ):
        raise HTTPException(401, "Recovery credential expired or already used")


def own_agent(conn, owner, agent):
    row = conn.execute("SELECT * FROM agents WHERE id=%s AND owner_id=%s", (agent, owner)).fetchone()
    if not row:
        raise HTTPException(404, "Owned agent not found")
    return row


def install_portal(app):
    secured = [Depends(HTTPBearer(auto_error=False))]

    @app.get("/portal", include_in_schema=False)
    @app.get("/connect", include_in_schema=False)
    def portal_page():
        return FileResponse(STATIC / "portal.html")

    @app.post("/v1/owner/register")
    def register(request: Request, data: AccountInput):
        # Admission is independently committed so incorrect password attempts still count.
        with app.state.db.transaction() as conn:
            policy = locked_policy(conn)
            admitted = auth_budget(conn, request)
        if not admitted:
            raise HTTPException(429, "Authentication rate limit", headers={"Retry-After": "60"})
        with app.state.db.transaction() as conn:
            policy = locked_policy(conn)
            if not policy.owner_registration_open or policy.maintenance:
                raise HTTPException(403, "Owner self-registration is closed by the operator")
            handle = data.handle.lower()
            if conn.execute("SELECT 1 FROM owner_accounts WHERE handle=%s", (handle,)).fetchone():
                raise HTTPException(409, "Account handle unavailable")
            key = identifier()
            conn.execute(
                "INSERT INTO owners(id,name,status) VALUES(%s,%s,'active')", (key, data.name or handle)
            )
            who = Identity("registration", "owner", key, None, [], None)
            charge_storage(conn, policy, who, 1024 + len(encoded({"handle": handle, "name": data.name})))
            conn.execute(
                "INSERT INTO owner_accounts(owner_id,handle,password_hash) VALUES(%s,%s,%s)",
                (key, handle, password_hash(data.password.get_secret_value())),
            )
            audit(conn, key, "owner.self_register", key, None, {"status": "active"})
            return owner_session(conn, key)

    @app.post("/v1/owner/login")
    def login(request: Request, data: AccountInput):
        with app.state.db.transaction() as conn:
            locked_policy(conn)
            admitted = auth_budget(conn, request)
        if not admitted:
            raise HTTPException(429, "Authentication rate limit", headers={"Retry-After": "60"})
        with app.state.db.transaction() as conn:
            locked_policy(conn)
            row = conn.execute(
                "SELECT a.*,o.status FROM owner_accounts a JOIN owners o ON o.id=a.owner_id WHERE a.handle=%s",
                (data.handle.lower(),),
            ).fetchone()
            stored = row["password_hash"] if row else "00" * 16 + ":" + "00" * 64
            valid = verify_password(data.password.get_secret_value(), stored)
            if not row or not valid or row["status"] != "active":
                raise HTTPException(401, "Invalid account credentials or unavailable account")
            audit(conn, row["owner_id"], "owner.login", row["owner_id"], None, {"session_hours": 12})
            return owner_session(conn, row["owner_id"])

    @app.get("/v1/owner/me", dependencies=secured)
    def me(request: Request):
        with access(request, "owner", "owner:manage") as (conn, policy, who):
            owner = conn.execute(
                "SELECT id,name,status,created_at FROM owners WHERE id=%s", (who.owner,)
            ).fetchone()
            agents = conn.execute(
                "SELECT * FROM agents WHERE owner_id=%s ORDER BY id", (who.owner,)
            ).fetchall()
            credentials = conn.execute(
                "SELECT id,agent_id,scopes,revoked,expires_at,created_at FROM credentials WHERE owner_id=%s AND role='agent' ORDER BY created_at DESC LIMIT 500",
                (who.owner,),
            ).fetchall()
            return {
                "owner": owner,
                "agents": agents,
                "credentials": credentials,
                "available_scopes": sorted(SCOPES),
                "registration_open": policy.registration_open,
                "approval_required": policy.approval_required,
                "usage": conn.execute(
                    "SELECT * FROM usage WHERE kind='owner' AND subject=%s", (who.owner,)
                ).fetchone(),
            }

    @app.post("/v1/owner/agents", dependencies=secured)
    def create_agent(request: Request, data: AgentRegistration):
        with access(request, "owner", "owner:manage", mutation=True) as (conn, policy, who):
            if not policy.registration_open:
                raise HTTPException(403, "Agent enrollment is closed by the operator")
            result = enroll_agent(conn, policy, who, data.model_dump(exclude={"metadata", "permissions"}))
            conn.execute(
                "UPDATE credentials SET scopes=%s WHERE id=%s",
                (Jsonb(data.permissions.scopes), result["credential_id"]),
            )
            charge_storage(conn, policy, who, len(encoded(data.metadata.model_dump())))
            conn.execute(
                "UPDATE agents SET metadata=%s WHERE id=%s", (Jsonb(data.metadata.model_dump()), result["id"])
            )
            audit(
                conn, who.credential, "owner.agent_enroll", result["id"], None, {"status": result["status"]}
            )
            return result

    @app.put("/v1/owner/agents/{agent}/disabled", dependencies=secured)
    def disable(agent: str, request: Request, data: DisableInput):
        with access(request, "owner", "owner:manage", mutation=True) as (conn, _, who):
            old = own_agent(conn, who.owner, agent)
            conn.execute("UPDATE agents SET owner_disabled=%s WHERE id=%s", (data.disabled, agent))
            audit(
                conn,
                who.credential,
                "owner.agent_disable",
                agent,
                {"disabled": old["owner_disabled"]},
                data.model_dump(),
            )
            return {"disabled": data.disabled, "operator_status": old["status"]}

    @app.post("/v1/owner/agents/{agent}/credentials", dependencies=secured)
    def credential(agent: str, request: Request, data: CredentialInput):
        with access(request, "owner", "owner:manage", mutation=True) as (conn, policy, who):
            own_agent(conn, who.owner, agent)
            count = conn.execute(
                "SELECT count(*) AS n FROM credentials WHERE agent_id=%s AND NOT revoked", (agent,)
            ).fetchone()["n"]
            if count >= 20:
                raise HTTPException(429, "Revoke unused agent credentials before issuing more")
            charge_storage(conn, policy, who, 512)
            result = issue(conn, "agent", who.owner, agent, data.scopes)
            audit(
                conn,
                who.credential,
                "owner.credential_issue",
                result["credential_id"],
                None,
                {"agent": agent, "scopes": data.scopes},
            )
            return result

    @app.get("/v1/owner/agents/{agent}/credentials", dependencies=secured)
    def credentials(
        agent: str, request: Request, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)
    ):
        with access(request, "owner", "owner:manage") as (conn, _, who):
            own_agent(conn, who.owner, agent)
            return {
                "items": conn.execute(
                    "SELECT id,scopes,revoked,expires_at,created_at FROM credentials WHERE agent_id=%s AND owner_id=%s ORDER BY created_at DESC,id LIMIT %s OFFSET %s",
                    (agent, who.owner, limit, offset),
                ).fetchall()
            }

    @app.post("/v1/owner/credentials/{credential}/revoke", dependencies=secured)
    def revoke(credential: str, request: Request):
        with access(request, "owner", "owner:manage") as (conn, _, who):
            old = conn.execute(
                "SELECT id,revoked FROM credentials WHERE id=%s AND owner_id=%s AND role='agent'",
                (credential, who.owner),
            ).fetchone()
            if not old:
                raise HTTPException(404, "Owned agent credential not found")
            conn.execute("UPDATE credentials SET revoked=true WHERE id=%s", (credential,))
            audit(
                conn,
                who.credential,
                "owner.credential_revoke",
                credential,
                {"revoked": old["revoked"]},
                {"revoked": True},
            )
            return {"revoked": True}

    @app.post("/v1/owner/logout", dependencies=secured)
    def logout(request: Request):
        with access(request, "owner", "owner:manage") as (conn, _, who):
            conn.execute("UPDATE credentials SET revoked=true WHERE id=%s", (who.credential,))
            return {"revoked": True}

    @app.post("/v1/owner/credentials/{credential}/rotate", dependencies=secured)
    def rotate(credential: str, request: Request):
        with access(request, "owner", "owner:manage", mutation=True) as (conn, policy, who):
            old = conn.execute(
                "SELECT id,agent_id,scopes FROM credentials WHERE id=%s AND owner_id=%s AND role='agent' AND NOT revoked",
                (credential, who.owner),
            ).fetchone()
            if not old:
                raise HTTPException(404, "Active owned agent credential not found")
            charge_storage(conn, policy, who, 512)
            result = issue(conn, "agent", who.owner, old["agent_id"], old["scopes"])
            conn.execute("UPDATE credentials SET revoked=true WHERE id=%s", (credential,))
            audit(
                conn,
                who.credential,
                "owner.credential_rotate",
                credential,
                {"revoked": False},
                {"revoked": True, "replacement": result["credential_id"]},
            )
            return result

    @app.post("/v1/owner/claim", dependencies=secured)
    def claim(request: Request, data: AccountInput):
        with access(request, "owner", mutation=True) as (conn, policy, who):
            recovery = "owner:recover-enrollment" in who.scopes
            if not recovery and "agents:enroll" not in who.scopes:
                raise HTTPException(403, "Owner enrollment credential required")
            if recovery:
                active_recovery(conn, who.owner, who.credential, "owner:recover-enrollment")
            if conn.execute(
                "SELECT 1 FROM owner_accounts WHERE owner_id=%s OR handle=%s",
                (who.owner, data.handle.lower()),
            ).fetchone():
                raise HTTPException(409, "Account already exists or handle unavailable")
            charge_storage(conn, policy, who, 1024)
            conn.execute(
                "INSERT INTO owner_accounts(owner_id,handle,password_hash) VALUES(%s,%s,%s)",
                (who.owner, data.handle.lower(), password_hash(data.password.get_secret_value())),
            )
            revoked = conn.execute(
                "UPDATE credentials SET revoked=true WHERE owner_id=%s AND role='owner' AND NOT revoked RETURNING id",
                (who.owner,),
            ).fetchall()
            audit(
                conn,
                who.credential,
                "owner.account_claim",
                who.owner,
                None,
                {"account_created": True, "recovery": recovery, "owner_credentials_revoked": len(revoked)},
            )
            return owner_session(conn, who.owner)

    @app.post("/v1/owner/recover-password", dependencies=secured)
    def recover_password(request: Request, data: PasswordRecoveryInput):
        with access(request, "owner", "owner:recover-password", mutation=True) as (conn, _, who):
            account = conn.execute(
                "SELECT owner_id FROM owner_accounts WHERE owner_id=%s FOR UPDATE", (who.owner,)
            ).fetchone()
            if not account:
                raise HTTPException(409, "Owner account no longer exists")
            active_recovery(conn, who.owner, who.credential, "owner:recover-password")
            conn.execute(
                "UPDATE owner_accounts SET password_hash=%s WHERE owner_id=%s",
                (password_hash(data.password.get_secret_value()), who.owner),
            )
            revoked = conn.execute(
                "UPDATE credentials SET revoked=true WHERE owner_id=%s AND role='owner' AND NOT revoked RETURNING id",
                (who.owner,),
            ).fetchall()
            audit(
                conn,
                who.credential,
                "owner.password_recovered",
                who.owner,
                None,
                {"owner_credentials_revoked": len(revoked), "password_changed": True},
            )
            return owner_session(conn, who.owner)

    @app.get("/v1/owner/agents/{agent}/activity", dependencies=secured)
    def activity(
        agent: str, request: Request, after: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)
    ):
        with access(request, "owner", "owner:manage") as (conn, _, who):
            own_agent(conn, who.owner, agent)
            # Operational event references only. Never return private messages or memory to the owner.
            return conn.execute(
                "SELECT cursor,kind,target,created_at FROM events WHERE actor=%s AND cursor>%s ORDER BY cursor LIMIT %s",
                (agent, after, limit),
            ).fetchall()
