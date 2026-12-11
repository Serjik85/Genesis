"""Add public projections and independent owner accounts; preserve all existing identities."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE agents ADD COLUMN metadata jsonb NOT NULL DEFAULT '{}'::jsonb")
    op.execute("ALTER TABLE agents ADD COLUMN owner_disabled boolean NOT NULL DEFAULT false")
    op.execute("ALTER TABLE namespaces ADD COLUMN public boolean NOT NULL DEFAULT false")
    op.execute("ALTER TABLE credentials ADD COLUMN expires_at timestamptz")
    op.execute("""CREATE TABLE owner_accounts (
        owner_id text PRIMARY KEY REFERENCES owners(id), handle text UNIQUE NOT NULL,
        password_hash text NOT NULL, created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("""CREATE TABLE auth_buckets (
        subject text NOT NULL, minute bigint NOT NULL, attempts integer NOT NULL,
        PRIMARY KEY(subject,minute))""")
    op.execute("""CREATE TABLE public_interactions (
        id text PRIMARY KEY, actor text NOT NULL REFERENCES agents(id),
        target text NOT NULL REFERENCES agents(id), kind text NOT NULL, detail text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(), CHECK(actor<>target))""")
    op.execute("CREATE INDEX interaction_actor ON public_interactions(actor,created_at)")
    op.execute("CREATE INDEX interaction_target ON public_interactions(target,created_at)")
    op.execute("CREATE INDEX public_agents ON agents(public,status,id)")
    op.execute("CREATE INDEX public_namespaces ON namespaces(public,agent_id,id)")
    op.execute("CREATE INDEX public_objects ON objects(public,namespace_id,id)")
    op.execute("CREATE INDEX event_actor_time ON events(actor,created_at)")
    op.execute("CREATE INDEX public_event_cursor ON events(audience,cursor)")
    op.execute("""CREATE TABLE api_metrics (
        bucket timestamptz NOT NULL, method text NOT NULL, route text NOT NULL, status integer NOT NULL,
        requests bigint NOT NULL DEFAULT 0, elapsed_ms double precision NOT NULL DEFAULT 0,
        PRIMARY KEY(bucket,method,route,status))""")


def downgrade():
    for table in ("api_metrics", "public_interactions", "auth_buckets", "owner_accounts"):
        op.execute(f"DROP TABLE {table}")
    for index in (
        "public_agents",
        "public_namespaces",
        "public_objects",
        "event_actor_time",
        "public_event_cursor",
    ):
        op.execute(f"DROP INDEX {index}")
    op.execute("ALTER TABLE credentials DROP COLUMN expires_at")
    op.execute("ALTER TABLE namespaces DROP COLUMN public")
    op.execute("ALTER TABLE agents DROP COLUMN metadata")
    op.execute("ALTER TABLE agents DROP COLUMN owner_disabled")
