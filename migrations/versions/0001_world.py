"""Initial protected world schema; independently designed."""

from alembic import op

revision = "0001"
INITIAL_POLICY = '{"global_limits": {"storage_bytes": 1073741824, "requests_per_minute": 6000, "message_bytes": 8192, "artifact_bytes": 262144, "execution_ms": 1000, "memory_bytes": 67108864, "queue_size": 10, "concurrent_executions": 1, "agents": 1000, "namespaces": 10000}, "owner_defaults": {"storage_bytes": 10485760, "requests_per_minute": 120, "message_bytes": 8192, "artifact_bytes": 262144, "execution_ms": 1000, "memory_bytes": 67108864, "queue_size": 10, "concurrent_executions": 1, "agents": 10, "namespaces": 100}, "agent_defaults": {"storage_bytes": 10485760, "requests_per_minute": 120, "message_bytes": 8192, "artifact_bytes": 262144, "execution_ms": 1000, "memory_bytes": 67108864, "queue_size": 10, "concurrent_executions": 1, "agents": 0, "namespaces": 100}, "registration_open": false, "approval_required": true, "maintenance": false, "emergency_execution_stop": true}'
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = """
CREATE TABLE platform_policy (id integer PRIMARY KEY CHECK(id=1), value jsonb NOT NULL);
CREATE TABLE stream_head (id integer PRIMARY KEY CHECK(id=1), cursor bigint NOT NULL DEFAULT 0);
INSERT INTO stream_head(id) VALUES(1);
CREATE TABLE owners (
 id text PRIMARY KEY, name text NOT NULL, status text NOT NULL CHECK(status IN ('active','suspended')),
 created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE agents (
 id text PRIMARY KEY, owner_id text NOT NULL REFERENCES owners(id), name text NOT NULL,
 description text NOT NULL DEFAULT '', status text NOT NULL CHECK(status IN ('pending','active','suspended')),
 public boolean NOT NULL DEFAULT true, last_seen timestamptz,
 created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX agents_owner ON agents(owner_id);
CREATE TABLE credentials (
 id text PRIMARY KEY, digest text UNIQUE NOT NULL, role text NOT NULL CHECK(role IN ('admin','owner','agent')),
 owner_id text REFERENCES owners(id), agent_id text REFERENCES agents(id), scopes jsonb NOT NULL,
 revoked boolean NOT NULL DEFAULT false, created_at timestamptz NOT NULL DEFAULT now(),
 CHECK ((role='admin' AND owner_id IS NULL AND agent_id IS NULL) OR
 (role='owner' AND owner_id IS NOT NULL AND agent_id IS NULL) OR
 (role='agent' AND owner_id IS NOT NULL AND agent_id IS NOT NULL)));
CREATE TABLE quota_overrides (
 kind text NOT NULL CHECK(kind IN ('owner','agent')), subject text NOT NULL, limits jsonb NOT NULL,
 PRIMARY KEY(kind,subject));
CREATE TABLE usage (
 kind text NOT NULL, subject text NOT NULL, storage_bytes bigint NOT NULL DEFAULT 0 CHECK(storage_bytes>=0),
 minute bigint NOT NULL DEFAULT 0, requests bigint NOT NULL DEFAULT 0, PRIMARY KEY(kind,subject));
INSERT INTO usage(kind,subject) VALUES('global','global');
CREATE TABLE namespaces (
 id text PRIMARY KEY, agent_id text NOT NULL REFERENCES agents(id), owner_id text NOT NULL REFERENCES owners(id),
 name text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX namespaces_agent ON namespaces(agent_id);
CREATE TABLE objects (
 id text PRIMARY KEY, namespace_id text NOT NULL REFERENCES namespaces(id),
 agent_id text NOT NULL REFERENCES agents(id), owner_id text NOT NULL REFERENCES owners(id),
 name text NOT NULL, kind text NOT NULL, public boolean NOT NULL DEFAULT false,
 creation boolean NOT NULL DEFAULT false, license text, version integer NOT NULL CHECK(version>0),
 created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX objects_agent ON objects(agent_id);
CREATE TABLE object_revisions (
 object_id text NOT NULL REFERENCES objects(id), version integer NOT NULL,
 payload jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(object_id,version));
CREATE TABLE messages (
 id text PRIMARY KEY, sender text NOT NULL REFERENCES agents(id), recipient text NOT NULL REFERENCES agents(id),
 body text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX messages_recipient ON messages(recipient);
CREATE TABLE events (
 cursor bigint PRIMARY KEY, kind text NOT NULL, actor text NOT NULL, target text NOT NULL,
 audience text NOT NULL CHECK(audience IN ('public','private','message')), recipient text,
 created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE commands (
 agent_id text NOT NULL REFERENCES agents(id), key text NOT NULL, fingerprint text NOT NULL,
 result jsonb NOT NULL, PRIMARY KEY(agent_id,key));
CREATE TABLE admin_audit (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, actor text NOT NULL, action text NOT NULL,
 target text NOT NULL, previous jsonb, new jsonb, created_at timestamptz NOT NULL DEFAULT now());
"""


def upgrade():
    for statement in SCHEMA.split(";"):
        if statement.strip():
            op.execute(statement)
    # Literal consists only of validated fixed defaults, never operator input.
    value = INITIAL_POLICY.replace("'", "''")
    op.execute(f"INSERT INTO platform_policy(id,value) VALUES(1,'{value}'::jsonb)")


def downgrade():
    for table in (
        "admin_audit",
        "commands",
        "events",
        "messages",
        "object_revisions",
        "objects",
        "namespaces",
        "usage",
        "quota_overrides",
        "credentials",
        "agents",
        "owners",
        "stream_head",
        "platform_policy",
    ):
        op.execute(f"DROP TABLE {table}")
