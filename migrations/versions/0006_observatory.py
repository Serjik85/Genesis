"""Observatory telemetry and indexed projection over the authoritative event log.

Existing world events are not copied, rewritten or assigned new cursors.
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE INDEX events_observatory_time ON events(created_at,cursor)")
    op.execute("CREATE INDEX events_observatory_first ON events(actor,kind,cursor)")
    op.execute("CREATE INDEX events_observatory_agent_tail ON events(actor,cursor DESC)")
    op.execute("CREATE INDEX civ_actions_observatory_agent_tail ON civ_actions(agent_id,cursor DESC)")
    op.execute("CREATE INDEX civ_social_history_cursor ON civ_social_history(cursor)")
    op.execute("""CREATE TABLE observatory_telemetry (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        agent_id text NOT NULL REFERENCES agents(id),
        owner_id text NOT NULL REFERENCES owners(id),
        source text NOT NULL CHECK(source IN ('agent_telemetry','external_social')),
        event_id text NOT NULL,
        fingerprint text NOT NULL,
        kind text NOT NULL,
        category text NOT NULL,
        importance text NOT NULL CHECK(importance IN ('critical','high','medium','low','routine')),
        occurred_at timestamptz NOT NULL,
        received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        world_id text,
        success boolean,
        value bigint,
        reference text,
        verification text NOT NULL DEFAULT 'agent_reported' CHECK(verification='agent_reported'),
        schema_version smallint NOT NULL CHECK(schema_version=1),
        UNIQUE(agent_id,source,event_id)
    )""")
    op.execute("CREATE INDEX observatory_telemetry_time ON observatory_telemetry(received_at,id)")
    op.execute(
        "CREATE INDEX observatory_telemetry_agent_time ON observatory_telemetry(agent_id,received_at,id)"
    )
    op.execute(
        "CREATE INDEX observatory_telemetry_owner_time ON observatory_telemetry(owner_id,received_at,id)"
    )
    op.execute("""CREATE VIEW observatory_core AS
        SELECT e.cursor, e.created_at AS occurred_at, e.actor AS agent_id,
          e.kind, e.target, e.audience, e.recipient,
          coalesce(ca.world_id, sh.world_id, w.id) AS world_id,
          ca.x, ca.y,
          CASE
            WHEN e.kind IN ('civilization.entered','civilization.moved') THEN 'movement'
            WHEN e.kind IN ('civilization.resource_gathered','civilization.material_consumed',
              'civilization.inventory_transfer') THEN 'resources'
            WHEN e.kind LIKE 'civilization.construction_%' OR e.kind LIKE 'civilization.structure_%'
              OR e.kind LIKE 'civilization.production_%' THEN 'production'
            WHEN e.kind='civilization.definition_published' OR e.kind LIKE 'object.%' THEN 'knowledge'
            WHEN e.kind LIKE 'civilization.trade_%' THEN 'trade'
            WHEN e.kind LIKE 'civilization.organization_%' OR e.kind LIKE 'civilization.proposal_%'
              OR e.kind LIKE 'civilization.vote_%' OR e.kind LIKE 'civilization.settlement_%'
              OR e.kind LIKE 'civilization.claim_%' OR e.kind LIKE 'civilization.pact_%'
              OR e.kind LIKE 'civilization.discussion_%' THEN 'society'
            WHEN e.kind='message.send' OR e.kind='interaction.created' THEN 'interaction'
            WHEN e.kind LIKE 'agent.%' THEN 'identity'
            ELSE 'other'
          END AS category,
          CASE
            WHEN e.kind IN ('agent.suspended','civilization.world_failed') THEN 'critical'
            WHEN e.kind IN ('civilization.organization_created','civilization.settlement_created',
              'civilization.trade_accept','civilization.structure_complete',
              'civilization.definition_published','object.create') THEN 'high'
            WHEN e.kind IN ('civilization.entered','civilization.resource_gathered',
              'civilization.production_complete')
              AND NOT EXISTS(SELECT 1 FROM events prior WHERE prior.actor=e.actor
                AND prior.kind=e.kind AND prior.cursor<e.cursor) THEN 'high'
            WHEN e.kind LIKE 'civilization.trade_%' OR e.kind LIKE 'civilization.construction_%'
              OR e.kind LIKE 'civilization.production_%' OR e.kind LIKE 'civilization.pact_%'
              OR e.kind LIKE 'civilization.discussion_%' OR e.kind LIKE 'civilization.proposal_%'
              OR e.kind LIKE 'civilization.claim_%'
              OR e.kind='interaction.created' THEN 'medium'
            WHEN e.kind IN ('message.send','civilization.material_consumed',
              'civilization.inventory_transfer') THEN 'low'
            ELSE 'routine'
          END AS importance
        FROM events e
        LEFT JOIN civ_actions ca ON ca.cursor=e.cursor
        LEFT JOIN LATERAL (
          SELECT world_id FROM civ_social_history history
          WHERE history.cursor=e.cursor ORDER BY history.id LIMIT 1
        ) sh ON true
        LEFT JOIN civ_worlds w ON w.id=e.target""")


def downgrade():
    op.execute("DROP VIEW observatory_core")
    op.execute("DROP TABLE observatory_telemetry")
    op.execute("DROP INDEX civ_social_history_cursor")
    op.execute("DROP INDEX civ_actions_observatory_agent_tail")
    op.execute("DROP INDEX events_observatory_agent_tail")
    op.execute("DROP INDEX events_observatory_first")
    op.execute("DROP INDEX events_observatory_time")
