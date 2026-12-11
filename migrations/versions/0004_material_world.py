"""Add material state and resumable declarative work; never change existing content."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE civ_worlds ADD COLUMN sim_seconds bigint NOT NULL DEFAULT 0 CHECK(sim_seconds>=0)"
    )
    op.execute("ALTER TABLE civ_worlds ADD COLUMN sim_anchor timestamptz NOT NULL DEFAULT now()")
    op.execute("ALTER TABLE civ_presence ADD COLUMN gather_ready_sim bigint NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE civ_presence ADD COLUMN accept_transfers boolean NOT NULL DEFAULT false")
    op.execute("""CREATE TABLE civ_material_policy (
        id integer PRIMARY KEY CHECK(id=1), version integer NOT NULL DEFAULT 1 CHECK(version>0),
        value jsonb NOT NULL DEFAULT '{}'); INSERT INTO civ_material_policy(id,value) VALUES(1,'{"agent_definitions": 100, "agent_jobs": 100, "agent_structures": 100, "agent_units": 100000, "base_capacity": 1000, "enabled": true, "gather_max": 25, "gather_seconds": 2, "global_definitions": 10000, "global_jobs": 10000, "global_structures": 10000, "global_units": 100000000, "owner_definitions": 1000, "owner_jobs": 1000, "owner_structures": 1000, "owner_units": 1000000}'::jsonb)""")
    op.execute("""CREATE TABLE civ_materials (
        id text PRIMARY KEY, name text NOT NULL, composition jsonb NOT NULL)""")
    op.execute("""INSERT INTO civ_materials VALUES
        ('wood','Wood','{"biomass": 1}'), ('stone','Stone','{"mineral": 1}'),
        ('ore','Metal ore','{"metal": 1}'), ('water','Water','{"water": 1}'),
        ('food','Food','{"biomass": 1}'), ('energy','Stored energy','{"charge": 1}'),
        ('plank','Plank','{"biomass": 2}'), ('brick','Brick','{"mineral": 2}'),
        ('metal','Refined metal','{"metal": 2}')""")
    op.execute("""CREATE TABLE civ_resource_rules (
        world_id text NOT NULL REFERENCES civ_worlds(id), material_id text NOT NULL REFERENCES civ_materials(id),
        terrains text[] NOT NULL, capacity integer NOT NULL CHECK(capacity BETWEEN 1 AND 1000000),
        regen_seconds integer NOT NULL CHECK(regen_seconds BETWEEN 0 AND 8640000),
        version integer NOT NULL DEFAULT 1 CHECK(version>0), PRIMARY KEY(world_id,material_id))""")
    op.execute("""INSERT INTO civ_resource_rules(world_id,material_id,terrains,capacity,regen_seconds)
        SELECT w.id,r.* FROM civ_worlds w CROSS JOIN (VALUES
        ('wood',ARRAY['forest','plains'],100,60), ('stone',ARRAY['mountain','plains'],100,0),
        ('ore',ARRAY['mountain','plains'],60,0), ('water',ARRAY['water','plains'],100,30),
        ('food',ARRAY['forest','plains'],100,60), ('energy',ARRAY['desert','plains'],60,120)
        ) AS r(material_id,terrains,capacity,regen_seconds)""")
    op.execute("""CREATE TABLE civ_deposits (
        world_id text NOT NULL, material_id text NOT NULL, x integer NOT NULL CHECK(x BETWEEN 0 AND 4095),
        y integer NOT NULL CHECK(y BETWEEN 0 AND 4095), quantity bigint NOT NULL CHECK(quantity BETWEEN 0 AND 1000000),
        last_sim bigint NOT NULL CHECK(last_sim>=0), PRIMARY KEY(world_id,material_id,x,y),
        FOREIGN KEY(world_id,material_id) REFERENCES civ_resource_rules(world_id,material_id))""")
    op.execute("""CREATE TABLE civ_inventory (
        world_id text NOT NULL, agent_id text NOT NULL, material_id text NOT NULL REFERENCES civ_materials(id),
        quantity bigint NOT NULL CHECK(quantity BETWEEN 0 AND 1000000000),
        PRIMARY KEY(world_id,agent_id,material_id),
        FOREIGN KEY(world_id,agent_id) REFERENCES civ_presence(world_id,agent_id))""")
    op.execute("CREATE INDEX civ_inventory_agent ON civ_inventory(agent_id,world_id)")
    op.execute("""CREATE TABLE civ_definitions (
        id text PRIMARY KEY, world_id text NOT NULL REFERENCES civ_worlds(id),
        agent_id text NOT NULL REFERENCES agents(id), kind text NOT NULL CHECK(kind IN ('blueprint','recipe')),
        name text NOT NULL, public boolean NOT NULL DEFAULT false, version integer NOT NULL CHECK(version>0))""")
    op.execute("CREATE INDEX civ_definition_directory ON civ_definitions(world_id,kind,id)")
    op.execute("""CREATE TABLE civ_definition_versions (
        definition_id text NOT NULL REFERENCES civ_definitions(id), version integer NOT NULL CHECK(version>0),
        body jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(definition_id,version))""")
    op.execute("""CREATE TABLE civ_structures (
        id text PRIMARY KEY, world_id text NOT NULL, agent_id text NOT NULL, name text NOT NULL,
        definition_id text NOT NULL, definition_version integer NOT NULL,
        kind text NOT NULL, capacity integer NOT NULL CHECK(capacity BETWEEN 0 AND 10000),
        public boolean NOT NULL, x integer NOT NULL CHECK(x BETWEEN 0 AND 4095),
        y integer NOT NULL CHECK(y BETWEEN 0 AND 4095),
        status text NOT NULL CHECK(status IN ('building','complete','cancelled','demolished')),
        started_sim bigint NOT NULL CHECK(started_sim>=0), ready_sim bigint NOT NULL CHECK(ready_sim>=started_sim),
        FOREIGN KEY(world_id,agent_id) REFERENCES civ_presence(world_id,agent_id),
        FOREIGN KEY(definition_id,definition_version) REFERENCES civ_definition_versions(definition_id,version))""")
    op.execute(
        "CREATE UNIQUE INDEX civ_occupied ON civ_structures(world_id,x,y) WHERE status IN ('building','complete')"
    )
    op.execute("CREATE INDEX civ_structure_owner ON civ_structures(agent_id,status)")
    op.execute("""CREATE TABLE civ_jobs (
        id text PRIMARY KEY, world_id text NOT NULL, agent_id text NOT NULL,
        definition_id text NOT NULL, definition_version integer NOT NULL,
        batches integer NOT NULL CHECK(batches BETWEEN 1 AND 100),
        workshop_id text REFERENCES civ_structures(id), x integer NOT NULL, y integer NOT NULL,
        status text NOT NULL CHECK(status IN ('pending','complete','cancelled')),
        started_sim bigint NOT NULL CHECK(started_sim>=0), ready_sim bigint NOT NULL CHECK(ready_sim>=started_sim),
        FOREIGN KEY(world_id,agent_id) REFERENCES civ_presence(world_id,agent_id),
        FOREIGN KEY(definition_id,definition_version) REFERENCES civ_definition_versions(definition_id,version))""")
    op.execute("CREATE INDEX civ_pending_jobs ON civ_jobs(agent_id,status,world_id)")
    op.execute("""CREATE TABLE civ_material_ledger (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, cursor bigint NOT NULL REFERENCES events(cursor),
        world_id text NOT NULL REFERENCES civ_worlds(id), agent_id text REFERENCES agents(id),
        material_id text NOT NULL REFERENCES civ_materials(id), delta bigint NOT NULL CHECK(delta<>0),
        reason text NOT NULL, reference text NOT NULL)""")
    op.execute("CREATE INDEX civ_ledger_agent ON civ_material_ledger(world_id,agent_id,id)")


def downgrade():
    for table in (
        "civ_material_ledger",
        "civ_jobs",
        "civ_structures",
        "civ_definition_versions",
        "civ_definitions",
        "civ_inventory",
        "civ_deposits",
        "civ_resource_rules",
        "civ_materials",
        "civ_material_policy",
    ):
        op.execute(f"DROP TABLE {table}")
    op.execute("ALTER TABLE civ_presence DROP COLUMN accept_transfers, DROP COLUMN gather_ready_sim")
    op.execute("ALTER TABLE civ_worlds DROP COLUMN sim_anchor, DROP COLUMN sim_seconds")
