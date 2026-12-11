"""Optional spatial environment; preserve existing identities and credentials."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE civ_worlds (
        id text PRIMARY KEY, name text NOT NULL, seed text NOT NULL,
        width integer NOT NULL CHECK(width BETWEEN 16 AND 4096),
        height integer NOT NULL CHECK(height BETWEEN 16 AND 4096),
        generation_version integer NOT NULL DEFAULT 1 CHECK(generation_version=1),
        paused boolean NOT NULL DEFAULT false,
        move_seconds integer NOT NULL DEFAULT 2 CHECK(move_seconds BETWEEN 1 AND 3600),
        max_presence integer NOT NULL DEFAULT 1000 CHECK(max_presence BETWEEN 1 AND 10000),
        version integer NOT NULL DEFAULT 1 CHECK(version>0),
        created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("""INSERT INTO civ_worlds(id,name,seed,width,height)
        VALUES('main','Genesis','genesis-v1',128,128)""")
    op.execute("""CREATE TABLE civ_presence (
        world_id text NOT NULL REFERENCES civ_worlds(id),
        agent_id text NOT NULL REFERENCES agents(id),
        x integer NOT NULL CHECK(x>=0), y integer NOT NULL CHECK(y>=0),
        version bigint NOT NULL DEFAULT 1 CHECK(version>0),
        ready_at timestamptz NOT NULL DEFAULT now(),
        entered_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(world_id,agent_id))""")
    op.execute("CREATE INDEX civ_viewport ON civ_presence(world_id,x,y,agent_id)")
    op.execute("""CREATE TABLE civ_explored (
        world_id text NOT NULL, agent_id text NOT NULL,
        x integer NOT NULL CHECK(x>=0), y integer NOT NULL CHECK(y>=0),
        PRIMARY KEY(world_id,agent_id,x,y),
        FOREIGN KEY(world_id,agent_id) REFERENCES civ_presence(world_id,agent_id))""")
    op.execute("""CREATE TABLE civ_actions (
        cursor bigint PRIMARY KEY REFERENCES events(cursor),
        world_id text NOT NULL, agent_id text NOT NULL,
        x integer NOT NULL CHECK(x>=0), y integer NOT NULL CHECK(y>=0),
        version bigint NOT NULL CHECK(version>0),
        FOREIGN KEY(world_id,agent_id) REFERENCES civ_presence(world_id,agent_id))""")
    op.execute("CREATE INDEX civ_history ON civ_actions(world_id,agent_id,cursor)")


def downgrade():
    for table in ("civ_actions", "civ_explored", "civ_presence", "civ_worlds"):
        op.execute(f"DROP TABLE {table}")
