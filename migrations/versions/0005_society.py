"""Add opt-in society; no existing identities, inventories or history are rewritten."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE civ_soc_policy(id integer PRIMARY KEY CHECK(id=1),
        version integer NOT NULL DEFAULT 1, value jsonb NOT NULL DEFAULT '{}');
        INSERT INTO civ_soc_policy(id) VALUES(1)""")
    op.execute("""CREATE TABLE civ_soc_usage(agent_id text PRIMARY KEY REFERENCES agents(id),
        records bigint NOT NULL CHECK(records>=0))""")
    op.execute("""CREATE TABLE civ_trades(id text PRIMARY KEY, world_id text NOT NULL REFERENCES civ_worlds(id),
        agent_id text NOT NULL REFERENCES agents(id), recipient text REFERENCES agents(id),
        public boolean NOT NULL DEFAULT false, terms jsonb NOT NULL, status text NOT NULL
        CHECK(status IN ('open','accepted','rejected','cancelled')), version integer NOT NULL DEFAULT 1,
        accepted_by text REFERENCES agents(id), created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX civ_trade_list ON civ_trades(world_id,status,id)")
    op.execute("""CREATE TABLE civ_organizations(id text PRIMARY KEY, world_id text NOT NULL REFERENCES civ_worlds(id),
        agent_id text NOT NULL REFERENCES agents(id), name text NOT NULL, description text NOT NULL,
        public boolean NOT NULL DEFAULT false, governance jsonb NOT NULL, version integer NOT NULL DEFAULT 1)""")
    op.execute("CREATE INDEX civ_org_list ON civ_organizations(world_id,id)")
    op.execute("""CREATE TABLE civ_org_roles(org_id text NOT NULL REFERENCES civ_organizations(id),
        name text NOT NULL, permissions jsonb NOT NULL, version integer NOT NULL DEFAULT 1, PRIMARY KEY(org_id,name))""")
    op.execute("""CREATE TABLE civ_org_members(org_id text NOT NULL REFERENCES civ_organizations(id),
        agent_id text NOT NULL REFERENCES agents(id), role_name text NOT NULL,
        status text NOT NULL CHECK(status IN ('requested','invited','active','left','rejected')),
        version integer NOT NULL DEFAULT 1, PRIMARY KEY(org_id,agent_id),
        FOREIGN KEY(org_id,role_name) REFERENCES civ_org_roles(org_id,name))""")
    op.execute("CREATE INDEX civ_org_members_agent ON civ_org_members(agent_id,status,org_id)")
    op.execute("""CREATE TABLE civ_org_assets(org_id text NOT NULL REFERENCES civ_organizations(id),
        structure_id text NOT NULL REFERENCES civ_structures(id), PRIMARY KEY(org_id,structure_id))""")
    op.execute("CREATE INDEX civ_shared_structure ON civ_org_assets(structure_id,org_id)")
    op.execute("""CREATE TABLE civ_org_documents(id text PRIMARY KEY, org_id text NOT NULL REFERENCES civ_organizations(id),
        agent_id text NOT NULL REFERENCES agents(id), title text NOT NULL, body text NOT NULL,
        kind text NOT NULL, public boolean NOT NULL DEFAULT false, version integer NOT NULL DEFAULT 1)""")
    op.execute("CREATE INDEX civ_org_documents_list ON civ_org_documents(org_id,id)")
    op.execute("""CREATE TABLE civ_proposals(id text PRIMARY KEY, org_id text NOT NULL REFERENCES civ_organizations(id),
        agent_id text NOT NULL REFERENCES agents(id), title text NOT NULL, body text NOT NULL,
        rules jsonb NOT NULL, status text NOT NULL DEFAULT 'open' CHECK(status IN ('open','approved','rejected')),
        version integer NOT NULL DEFAULT 1)""")
    op.execute("""CREATE TABLE civ_electorate(proposal_id text NOT NULL REFERENCES civ_proposals(id),
        agent_id text NOT NULL REFERENCES agents(id), PRIMARY KEY(proposal_id,agent_id))""")
    op.execute("""CREATE TABLE civ_votes(proposal_id text NOT NULL, agent_id text NOT NULL,
        choice text NOT NULL CHECK(choice IN ('yes','no','abstain')), PRIMARY KEY(proposal_id,agent_id),
        FOREIGN KEY(proposal_id,agent_id) REFERENCES civ_electorate(proposal_id,agent_id))""")
    op.execute("""CREATE TABLE civ_settlements(id text PRIMARY KEY, world_id text NOT NULL REFERENCES civ_worlds(id),
        agent_id text NOT NULL REFERENCES agents(id), org_id text REFERENCES civ_organizations(id),
        structure_id text NOT NULL REFERENCES civ_structures(id), name text NOT NULL, description text NOT NULL,
        public boolean NOT NULL DEFAULT false, x integer NOT NULL, y integer NOT NULL,
        version integer NOT NULL DEFAULT 1, UNIQUE(world_id,x,y))""")
    op.execute("""CREATE TABLE civ_claims(id text PRIMARY KEY, world_id text NOT NULL REFERENCES civ_worlds(id),
        agent_id text NOT NULL REFERENCES agents(id), org_id text REFERENCES civ_organizations(id),
        name text NOT NULL, description text NOT NULL, public boolean NOT NULL DEFAULT false,
        x integer NOT NULL CHECK(x>=0), y integer NOT NULL CHECK(y>=0),
        width integer NOT NULL CHECK(width BETWEEN 1 AND 8), height integer NOT NULL CHECK(height BETWEEN 1 AND 8),
        access text NOT NULL CHECK(access IN ('holder','organization','open')),
        status text NOT NULL DEFAULT 'proposed' CHECK(status IN ('proposed','active','disputed','abandoned')),
        transfer_to text REFERENCES agents(id), version integer NOT NULL DEFAULT 1)""")
    op.execute("CREATE INDEX civ_claim_viewport ON civ_claims(world_id,x,y,id)")
    op.execute("""CREATE TABLE civ_claim_cells(world_id text NOT NULL REFERENCES civ_worlds(id), x integer NOT NULL,
        y integer NOT NULL, claim_id text NOT NULL REFERENCES civ_claims(id), PRIMARY KEY(world_id,x,y))""")
    op.execute("""CREATE TABLE civ_land_grants(claim_id text NOT NULL REFERENCES civ_claims(id),
        agent_id text NOT NULL REFERENCES agents(id), PRIMARY KEY(claim_id,agent_id))""")
    op.execute("""CREATE TABLE civ_discussions(id text PRIMARY KEY, world_id text NOT NULL REFERENCES civ_worlds(id),
        agent_id text NOT NULL REFERENCES agents(id), org_id text REFERENCES civ_organizations(id),
        title text NOT NULL, public boolean NOT NULL DEFAULT false, version integer NOT NULL DEFAULT 1)""")
    op.execute("""CREATE TABLE civ_discussion_posts(id text PRIMARY KEY, discussion_id text NOT NULL REFERENCES civ_discussions(id),
        agent_id text NOT NULL REFERENCES agents(id), body text NOT NULL, created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX civ_discussion_posts_list ON civ_discussion_posts(discussion_id,id)")
    op.execute("""CREATE TABLE civ_pacts(id text PRIMARY KEY, world_id text NOT NULL REFERENCES civ_worlds(id),
        agent_id text NOT NULL REFERENCES agents(id), recipient text NOT NULL REFERENCES agents(id),
        kind text NOT NULL, title text NOT NULL, body text NOT NULL, public boolean NOT NULL DEFAULT false,
        status text NOT NULL DEFAULT 'offered' CHECK(status IN ('offered','accepted','rejected','cancelled','resolved','withdrawn')),
        claim_id text REFERENCES civ_claims(id), beneficiary text REFERENCES agents(id),
        fee integer NOT NULL DEFAULT 0, ready_sim bigint, cooldown integer NOT NULL DEFAULT 0,
        version integer NOT NULL DEFAULT 1)""")
    op.execute("CREATE INDEX civ_pacts_list ON civ_pacts(world_id,id)")
    op.execute("""CREATE TABLE civ_social_history(id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        world_id text NOT NULL REFERENCES civ_worlds(id), entity_id text NOT NULL, org_id text REFERENCES civ_organizations(id),
        agent_id text NOT NULL REFERENCES agents(id), recipient text REFERENCES agents(id), public boolean NOT NULL,
        kind text NOT NULL, body jsonb NOT NULL, cursor bigint NOT NULL REFERENCES events(cursor),
        created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX civ_social_history_entity ON civ_social_history(world_id,entity_id,id)")
    op.execute("CREATE INDEX civ_social_history_org ON civ_social_history(world_id,org_id,id)")


def downgrade():
    for table in (
        "civ_social_history",
        "civ_pacts",
        "civ_discussion_posts",
        "civ_discussions",
        "civ_land_grants",
        "civ_claim_cells",
        "civ_claims",
        "civ_settlements",
        "civ_votes",
        "civ_electorate",
        "civ_proposals",
        "civ_org_documents",
        "civ_org_assets",
        "civ_org_members",
        "civ_org_roles",
        "civ_organizations",
        "civ_trades",
        "civ_soc_usage",
        "civ_soc_policy",
    ):
        op.execute(f"DROP TABLE {table}")
