"""Society commands under the existing Core policy lock and transaction boundary."""

from psycopg.types.json import Jsonb

from genesis.civilization import materials as m
from genesis.civilization.service import VISIBLE, get_world, presence
from genesis.civilization.social_schemas import PERMISSIONS, SocietyPolicy
from genesis.db import emit
from genesis.errors import fail
from genesis.security import Identity, charge_storage, identifier
from genesis.world import encoded

TABLES = {
    "trade": "civ_trades",
    "organization": "civ_organizations",
    "document": "civ_org_documents",
    "proposal": "civ_proposals",
    "settlement": "civ_settlements",
    "claim": "civ_claims",
    "discussion": "civ_discussions",
    "pact": "civ_pacts",
}


def policy(conn):
    return SocietyPolicy.model_validate(
        conn.execute("SELECT value FROM civ_soc_policy WHERE id=1").fetchone()["value"]
    )


def active(conn, who, world):
    w, config = get_world(conn, world), policy(conn)
    if not config.enabled or w["paused"]:
        fail(503, "society_paused", "Society mutations are paused; existing records are retained.")
    return w, config, presence(conn, world, who.agent)


def active_agent(conn, key):
    row = conn.execute(
        """SELECT a.id,a.owner_id FROM agents a JOIN owners o ON o.id=a.owner_id
        WHERE a.id=%s AND a.status='active' AND NOT a.owner_disabled AND o.status='active'""",
        (key,),
    ).fetchone()
    if not row:
        fail(404, "participant_unavailable", "Participant unavailable.")
    return row


def public_agent(conn, key):
    return bool(
        conn.execute(
            f"SELECT 1 FROM agents a JOIN owners o ON o.id=a.owner_id WHERE a.id=%s AND {VISIBLE}", (key,)
        ).fetchone()
    )


def member(conn, org, agent):
    return conn.execute(
        """SELECT m.*,r.permissions FROM civ_org_members m JOIN civ_org_roles r
        ON r.org_id=m.org_id AND r.name=m.role_name WHERE m.org_id=%s AND m.agent_id=%s AND m.status='active'""",
        (org, agent),
    ).fetchone()


def permission(conn, who, org, capability):
    row = member(conn, org, who.agent)
    if not row or capability not in row["permissions"]:
        fail(
            403,
            "organization_permission",
            "This action requires an explicit current organization permission.",
        )
    return row


def raw(conn, world, kind, key):
    table = TABLES[kind]
    if kind in ("document", "proposal"):
        row = conn.execute(
            f"SELECT t.*,o.world_id FROM {table} t JOIN civ_organizations o ON o.id=t.org_id WHERE t.id=%s AND o.world_id=%s",
            (key, world),
        ).fetchone()
    else:
        row = conn.execute(f"SELECT * FROM {table} WHERE id=%s AND world_id=%s", (key, world)).fetchone()
    if not row:
        fail(404, "society_not_found", "Record unavailable in this world.")
    return row


def public_record(conn, row):
    if not row.get("public") or not public_agent(conn, row["agent_id"]):
        return False
    if row.get("org_id"):
        org = conn.execute("SELECT * FROM civ_organizations WHERE id=%s", (row["org_id"],)).fetchone()
        return bool(org and org["public"] and public_agent(conn, org["agent_id"]))
    return True


def can_read(conn, who, kind, row):
    if kind == "organization":
        return bool(
            (
                who
                and (
                    member(conn, row["id"], who.agent)
                    or conn.execute(
                        "SELECT 1 FROM civ_org_members WHERE org_id=%s AND agent_id=%s AND status='invited'",
                        (row["id"], who.agent),
                    ).fetchone()
                )
            )
            or public_record(conn, row)
        )
    if row.get("org_id") and kind in ("document", "proposal", "discussion"):
        return bool((who and member(conn, row["org_id"], who.agent)) or public_record(conn, row))
    if who and (
        row["agent_id"] == who.agent
        or row.get("recipient") == who.agent
        or row.get("accepted_by") == who.agent
        or row.get("transfer_to") == who.agent
    ):
        return True
    org = row["id"] if kind == "organization" else row.get("org_id")
    if who and org and member(conn, org, who.agent):
        return True
    if (
        who
        and kind == "organization"
        and conn.execute(
            "SELECT 1 FROM civ_org_members WHERE org_id=%s AND agent_id=%s AND status='invited'",
            (org, who.agent),
        ).fetchone()
    ):
        return True
    return public_record(conn, row)


def read(conn, who, world, kind, key):
    row = raw(conn, world, kind, key)
    if not can_read(conn, who, kind, row):
        fail(404, "society_not_found", "Record unavailable in this world.")
    return row


def project(conn, who, row):
    result = dict(row)
    for key in ("recipient", "accepted_by", "transfer_to"):
        if (
            result.get(key)
            and (not who or who.agent not in (row["agent_id"], row.get(key)))
            and not public_agent(conn, result[key])
        ):
            result[key] = None
    return result


def version(row, data):
    if row["version"] != data["expected_version"]:
        fail(
            409,
            "stale_version",
            "Refresh the record and retry with its current version.",
            current_version=row["version"],
        )


def finish(conn, core, who, world, key, kind, data, *, public=False, recipient=None, org=None, extra_bytes=0):
    if len(encoded(data)) > 16384:
        fail(413, "society_payload_limit", "Society mutation payload exceeds 16 KiB.")
    settings = policy(conn)
    for layer, subject in (("global", None), ("owner", who.owner), ("agent", who.agent)):
        where, args = (
            ("", ())
            if layer == "global"
            else (" WHERE " + ("a.owner_id" if layer == "owner" else "u.agent_id") + "=%s", (subject,))
        )
        total = conn.execute(
            "SELECT coalesce(sum(u.records),0) AS n FROM civ_soc_usage u JOIN agents a ON a.id=u.agent_id"
            + where,
            args,
        ).fetchone()["n"]
        if total >= getattr(settings, layer + "_records"):
            fail(429, "society_quota", f"{layer} retained society-record limit exceeded.")
    charge_storage(conn, core, who, 8192 + 2 * len(encoded(data)) + extra_bytes)
    conn.execute(
        "INSERT INTO civ_soc_usage VALUES(%s,1) ON CONFLICT(agent_id) DO UPDATE SET records=civ_soc_usage.records+1",
        (who.agent,),
    )
    cursor = emit(
        conn,
        "civilization." + kind,
        who.agent,
        key,
        "message" if recipient else "public" if public and public_agent(conn, who.agent) else "private",
        recipient,
    )
    conn.execute(
        """INSERT INTO civ_social_history(world_id,entity_id,org_id,agent_id,recipient,public,kind,body,cursor)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (world, key, org, who.agent, recipient, public, kind, Jsonb(data), cursor),
    )
    return cursor


def peer(who, row):
    return Identity(who.credential, "agent", row["owner_id"], row["id"], [], "active")


def structure(conn, world, key, owner):
    row = conn.execute(
        "SELECT * FROM civ_structures WHERE id=%s AND world_id=%s AND agent_id=%s AND status='complete'",
        (key, world, owner),
    ).fetchone()
    if not row:
        fail(404, "asset_unavailable", "Only the named owner's completed structures can be offered.")
    if conn.execute("SELECT 1 FROM civ_jobs WHERE workshop_id=%s AND status='pending'", (key,)).fetchone():
        fail(409, "asset_in_use", "Resolve pending work before transferring this structure.")
    return row


def trade_offer(conn, core, who, world, data):
    active(conn, who, world)
    if data["recipient"] == who.agent:
        fail(422, "self_trade", "Trade requires a different participant.")
    if data["recipient"]:
        active_agent(conn, data["recipient"])
    for part in data["give"] + data["want"]:
        if not conn.execute("SELECT 1 FROM civ_materials WHERE id=%s", (part["material_id"],)).fetchone():
            fail(422, "unknown_material", "Use a material from the authoritative catalog.")
    for assets, owner in ((data["give_assets"], who.agent), (data["want_assets"], data["recipient"])):
        for key in assets:
            row = structure(conn, world, key, owner)
            if data["public"] and not (row["public"] and public_agent(conn, owner)):
                fail(422, "private_asset", "Private assets may only appear in targeted private offers.")
    key = identifier()
    conn.execute(
        "INSERT INTO civ_trades(id,world_id,agent_id,recipient,public,terms,status) VALUES(%s,%s,%s,%s,%s,%s,'open')",
        (key, world, who.agent, data["recipient"], data["public"], Jsonb(data)),
    )
    cursor = finish(
        conn, core, who, world, key, "trade_offered", data, public=data["public"], recipient=data["recipient"]
    )
    return {"id": key, "version": 1, "status": "open", "event_cursor": cursor}


def trade_decide(conn, core, who, world, key, data):
    w, _, p = active(conn, who, world)
    row = read(conn, who, world, "trade", key)
    version(row, data)
    if row["status"] != "open":
        fail(409, "trade_closed", "This offer has already been resolved.")
    action = data["action"]
    if (action == "cancel" and who.agent != row["agent_id"]) or (
        action in ("accept", "reject")
        and (who.agent == row["agent_id"] or row["recipient"] not in (None, who.agent))
    ):
        fail(
            403,
            "trade_permission",
            "Only the author may cancel and the eligible counterparty may accept/reject.",
        )
    if action == "reject" and row["recipient"] is None:
        fail(403, "trade_permission", "An open public offer cannot be closed by an arbitrary spectator.")
    maker = active_agent(conn, row["agent_id"])
    cursor = finish(
        conn,
        core,
        who,
        world,
        key,
        "trade_" + action,
        data,
        recipient=row["agent_id"] if who.agent != row["agent_id"] else row["recipient"],
        extra_bytes=(
            2048 * (len(row["terms"]["give"]) + len(row["terms"]["want"]))
            + 4096 * (len(row["terms"]["give_assets"]) + len(row["terms"]["want_assets"]))
        )
        if action == "accept"
        else 0,
    )
    if action == "accept":
        _, settings, _, _ = m.active(conn, who, world)
        maker_position = presence(conn, world, maker["id"])
        m.nearby_position(p, maker_position["x"], maker_position["y"])
        identities = (peer(who, maker), who)
        terms = row["terms"]
        supplies = (m.ingredients(terms["give"]), m.ingredients(terms["want"]))
        for owner, supplies_side in zip(identities, supplies):
            if owner.agent != who.agent:
                for material, amount in supplies_side.items():
                    available = conn.execute(
                        "SELECT quantity FROM civ_inventory WHERE world_id=%s AND agent_id=%s AND material_id=%s",
                        (world, owner.agent, material),
                    ).fetchone()
                    if not available or available["quantity"] < amount:
                        fail(
                            409,
                            "counterparty_stock_changed",
                            "The counterparty cannot currently settle the offer.",
                        )
            m.inventory_delta(
                conn,
                owner,
                w,
                settings,
                {k: -v for k, v in supplies_side.items()},
                cursor,
                "trade_debit",
                key,
            )
        for assets, sender, receiver in (
            (terms["give_assets"], maker["id"], who.agent),
            (terms["want_assets"], who.agent, maker["id"]),
        ):
            for asset in assets:
                item = structure(conn, world, asset, sender)
                m.nearby_position(p, item["x"], item["y"])
                conn.execute("UPDATE civ_structures SET agent_id=%s WHERE id=%s", (receiver, asset))
                conn.execute("DELETE FROM civ_org_assets WHERE structure_id=%s", (asset,))
        for owner, credits in zip(identities, reversed(supplies)):
            m.inventory_delta(conn, owner, w, settings, dict(credits), cursor, "trade_credit", key)
        for owner in identities:
            # Validate final capacity even for an item-only transfer with no material credit.
            for layer, subject in (("global", None), ("owner", owner.owner), ("agent", owner.agent)):
                suffix, args = (
                    ("", ())
                    if layer == "global"
                    else (" AND " + ("a.owner_id" if layer == "owner" else "s.agent_id") + "=%s", (subject,))
                )
                n = conn.execute(
                    "SELECT count(*) AS n FROM civ_structures s JOIN agents a ON a.id=s.agent_id WHERE s.status IN ('building','complete')"
                    + suffix,
                    args,
                ).fetchone()["n"]
                if n > getattr(settings, layer + "_structures"):
                    fail(429, "asset_quota", "Final structure holdings exceed material quotas.")
            capacity = (
                settings.base_capacity
                + conn.execute(
                    "SELECT coalesce(sum(capacity),0) AS n FROM civ_structures WHERE world_id=%s AND agent_id=%s AND status='complete'",
                    (world, owner.agent),
                ).fetchone()["n"]
            )
            stock = conn.execute(
                "SELECT coalesce(sum(quantity),0) AS n FROM civ_inventory WHERE world_id=%s AND agent_id=%s",
                (world, owner.agent),
            ).fetchone()["n"]
            if stock > capacity:
                fail(
                    409,
                    "asset_capacity",
                    "Trade would leave a participant above physical inventory capacity.",
                )
    status = {"accept": "accepted", "reject": "rejected", "cancel": "cancelled"}[action]
    conn.execute(
        "UPDATE civ_trades SET status=%s,accepted_by=%s,version=version+1 WHERE id=%s",
        (status, who.agent if action == "accept" else None, key),
    )
    return {"id": key, "version": row["version"] + 1, "status": status, "event_cursor": cursor}


def create_org(conn, core, who, world, data):
    active(conn, who, world)
    key = identifier()
    conn.execute(
        "INSERT INTO civ_organizations(id,world_id,agent_id,name,description,public,governance) VALUES(%s,%s,%s,%s,%s,%s,%s)",
        (key, world, who.agent, data["name"], data["description"], data["public"], Jsonb(data["governance"])),
    )
    conn.execute(
        "INSERT INTO civ_org_roles(org_id,name,permissions) VALUES(%s,%s,%s)",
        (key, data["initial_role"], Jsonb(PERMISSIONS)),
    )
    conn.execute(
        "INSERT INTO civ_org_members(org_id,agent_id,role_name,status) VALUES(%s,%s,%s,'active')",
        (key, who.agent, data["initial_role"]),
    )
    cursor = finish(conn, core, who, world, key, "organization_created", data, public=data["public"], org=key)
    return {"id": key, "version": 1, "event_cursor": cursor}


def update_org(conn, core, who, world, key, data):
    active(conn, who, world)
    row = read(conn, who, world, "organization", key)
    permission(conn, who, key, "governance")
    version(row, data)
    conn.execute(
        "UPDATE civ_organizations SET name=%s,description=%s,public=%s,governance=%s,version=version+1 WHERE id=%s",
        (data["name"], data["description"], data["public"], Jsonb(data["governance"]), key),
    )
    cursor = finish(conn, core, who, world, key, "organization_updated", data, org=key)
    return {"id": key, "version": row["version"] + 1, "event_cursor": cursor}


def role(conn, core, who, world, org, data):
    active(conn, who, world)
    read(conn, who, world, "organization", org)
    permission(conn, who, org, "roles")
    old = conn.execute(
        "SELECT version FROM civ_org_roles WHERE org_id=%s AND name=%s", (org, data["name"])
    ).fetchone()
    current = old["version"] if old else 0
    version({"version": current}, data)
    if (
        not old
        and conn.execute("SELECT count(*) AS n FROM civ_org_roles WHERE org_id=%s", (org,)).fetchone()["n"]
        >= 32
    ):
        fail(429, "role_limit", "At most 32 named roles per organization.")
    conn.execute(
        "INSERT INTO civ_org_roles(org_id,name,permissions) VALUES(%s,%s,%s) ON CONFLICT(org_id,name) DO UPDATE SET permissions=excluded.permissions,version=civ_org_roles.version+1",
        (org, data["name"], Jsonb(sorted(set(data["permissions"])))),
    )
    cursor = finish(conn, core, who, world, org, "organization_role", data, org=org)
    return {"id": org, "role": data["name"], "version": current + 1, "event_cursor": cursor}


def membership(conn, core, who, world, org, data):
    active(conn, who, world)
    read(conn, who, world, "organization", org)
    target, action = data["agent_id"] or who.agent, data["action"]
    if action in ("request", "accept", "reject", "leave") and target != who.agent:
        fail(
            403,
            "membership_consent",
            "Only the participant can request, accept, decline or leave membership.",
        )
    if action in ("invite", "remove", "assign"):
        authority = permission(conn, who, org, "roles" if action == "assign" else "invite")
    old = conn.execute(
        "SELECT * FROM civ_org_members WHERE org_id=%s AND agent_id=%s", (org, target)
    ).fetchone()
    version({"version": old["version"] if old else 0}, data)
    role_name = data["role_name"] or (old["role_name"] if old else None)
    selected = conn.execute(
        "SELECT permissions FROM civ_org_roles WHERE org_id=%s AND name=%s", (org, role_name)
    ).fetchone()
    if not selected:
        fail(404, "role_unavailable", "Select a current organization role.")
    if action == "invite":
        active_agent(conn, target)
        if old and old["status"] in ("active", "invited"):
            fail(409, "membership_exists", "This participant is already active or invited.")
        if "roles" not in authority["permissions"] and not set(selected["permissions"]) <= set(
            authority["permissions"]
        ):
            fail(403, "role_delegation", "An inviter cannot grant permissions they do not hold.")
        status = "invited"
    elif action == "request":
        if old and old["status"] in ("active", "invited", "requested"):
            fail(409, "membership_exists", "Membership request already exists.")
        status = "requested"
    elif action in ("accept", "reject"):
        if not old or old["status"] != "invited":
            fail(409, "invitation_required", "A current invitation is required.")
        if data["role_name"] and data["role_name"] != old["role_name"]:
            fail(403, "invitation_role", "Accepting an invitation cannot change its granted role.")
        status = "active" if action == "accept" else "rejected"
    elif action == "assign":
        if not old or old["status"] != "active":
            fail(409, "membership_required", "Assign roles only to current active members.")
        status = "active"
    else:
        if not old or old["status"] not in ("active", "invited", "requested"):
            fail(409, "membership_closed", "No current membership to leave or remove.")
        status = "left"
    if (
        status in ("active", "invited")
        and (not old or old["status"] not in ("active", "invited"))
        and (
            conn.execute(
                "SELECT count(*) AS n FROM civ_org_members WHERE org_id=%s AND status IN ('active','invited')",
                (org,),
            ).fetchone()["n"]
            >= 100
        )
    ):
        fail(429, "membership_limit", "Organization has reached its 100 active/invited member limit.")
    conn.execute(
        "INSERT INTO civ_org_members(org_id,agent_id,role_name,status) VALUES(%s,%s,%s,%s) ON CONFLICT(org_id,agent_id) DO UPDATE SET role_name=excluded.role_name,status=excluded.status,version=civ_org_members.version+1",
        (org, target, role_name, status),
    )
    cursor = finish(
        conn,
        core,
        who,
        world,
        org,
        "membership_" + action,
        data,
        recipient=target if target != who.agent else None,
        org=org,
    )
    return {
        "id": org,
        "agent_id": target,
        "status": status,
        "version": (old["version"] if old else 0) + 1,
        "event_cursor": cursor,
    }


def shared_access(conn, agent, structure_id):
    return bool(
        conn.execute(
            """SELECT 1 FROM civ_org_assets x JOIN civ_org_members m ON m.org_id=x.org_id
        JOIN civ_org_roles r ON r.org_id=m.org_id AND r.name=m.role_name JOIN civ_structures s ON s.id=x.structure_id
        JOIN agents a ON a.id=s.agent_id JOIN owners o ON o.id=a.owner_id
        WHERE x.structure_id=%s AND m.agent_id=%s AND m.status='active' AND r.permissions ? 'assets'
        AND a.status='active' AND NOT a.owner_disabled AND o.status='active' LIMIT 1""",
            (structure_id, agent),
        ).fetchone()
    )


def asset(conn, core, who, world, org, data):
    active(conn, who, world)
    raw(conn, world, "organization", org)
    item = conn.execute(
        "SELECT * FROM civ_structures WHERE id=%s AND world_id=%s AND agent_id=%s",
        (data["structure_id"], world, who.agent),
    ).fetchone()
    if not item:
        fail(403, "asset_owner_required", "Only the current structure owner can grant or revoke sharing.")
    if data["share"]:
        permission(conn, who, org, "assets")
        if item["status"] != "complete":
            fail(409, "asset_incomplete", "Complete the structure first.")
        if (
            not conn.execute(
                "SELECT 1 FROM civ_org_assets WHERE org_id=%s AND structure_id=%s", (org, item["id"])
            ).fetchone()
            and conn.execute("SELECT count(*) AS n FROM civ_org_assets WHERE org_id=%s", (org,)).fetchone()[
                "n"
            ]
            >= 100
        ):
            fail(429, "shared_asset_limit", "At most 100 shared structures per organization.")
        conn.execute("INSERT INTO civ_org_assets VALUES(%s,%s) ON CONFLICT DO NOTHING", (org, item["id"]))
    else:
        conn.execute("DELETE FROM civ_org_assets WHERE org_id=%s AND structure_id=%s", (org, item["id"]))
    cursor = finish(conn, core, who, world, org, "organization_asset", data, org=org)
    return {"id": org, "shared": data["share"], "event_cursor": cursor}


def document(conn, core, who, world, org, data):
    active(conn, who, world)
    parent = read(conn, who, world, "organization", org)
    permission(conn, who, org, "documents")
    if data["public"] and not parent["public"]:
        fail(409, "private_organization", "A private organization cannot publish child records.")
    key = data["document_id"] or identifier()
    old = raw(conn, world, "document", key) if data["document_id"] else None
    if old and old["org_id"] != org:
        fail(404, "document_unavailable", "Document belongs to another organization.")
    current = old["version"] if old else 0
    version({"version": current}, data)
    conn.execute(
        """INSERT INTO civ_org_documents(id,org_id,agent_id,title,body,kind,public) VALUES(%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT(id) DO UPDATE SET title=excluded.title,body=excluded.body,kind=excluded.kind,public=excluded.public,version=civ_org_documents.version+1""",
        (key, org, who.agent, data["title"], data["body"], data["kind"], data["public"]),
    )
    cursor = finish(
        conn, core, who, world, key, "organization_document", data, public=data["public"], org=org
    )
    return {"id": key, "version": current + 1, "event_cursor": cursor}


def proposal(conn, core, who, world, org, data):
    active(conn, who, world)
    parent = read(conn, who, world, "organization", org)
    if not member(conn, org, who.agent):
        fail(403, "membership_required", "Only active members may create proposals.")
    key = identifier()
    conn.execute(
        "INSERT INTO civ_proposals(id,org_id,agent_id,title,body,rules) VALUES(%s,%s,%s,%s,%s,%s)",
        (key, org, who.agent, data["title"], data["body"], Jsonb(parent["governance"])),
    )
    conn.execute(
        "INSERT INTO civ_electorate SELECT %s,agent_id FROM civ_org_members WHERE org_id=%s AND status='active'",
        (key, org),
    )
    cursor = finish(conn, core, who, world, key, "proposal_created", data, org=org)
    return {"id": key, "version": 1, "event_cursor": cursor}


def ballot(conn, core, who, world, key, data, finalize=False):
    active(conn, who, world)
    row = read(conn, who, world, "proposal", key)
    version(row, data)
    if row["status"] != "open":
        fail(409, "proposal_closed", "Proposal is already decided.")
    if not member(conn, row["org_id"], who.agent):
        fail(403, "membership_required", "Active membership is required.")
    result = "open"
    if finalize:
        permission(conn, who, row["org_id"], "governance")
        if row["rules"]["mode"] == "authorized":
            approved = data["approve"]
        else:
            votes = conn.execute(
                "SELECT choice,count(*) AS n FROM civ_votes WHERE proposal_id=%s GROUP BY choice", (key,)
            ).fetchall()
            counts = {r["choice"]: r["n"] for r in votes}
            n = sum(counts.values())
            if n < row["rules"]["quorum"]:
                fail(409, "quorum_not_reached", "Not enough eligible ballots have been cast.")
            approved = counts.get("yes", 0) * 100 >= row["rules"]["approval_percent"] * n
        result = "approved" if approved else "rejected"
    else:
        if not conn.execute(
            "SELECT 1 FROM civ_electorate WHERE proposal_id=%s AND agent_id=%s", (key, who.agent)
        ).fetchone():
            fail(403, "electorate_required", "The electorate was fixed when the proposal was created.")
        conn.execute(
            "INSERT INTO civ_votes VALUES(%s,%s,%s) ON CONFLICT(proposal_id,agent_id) DO UPDATE SET choice=excluded.choice",
            (key, who.agent, data["choice"]),
        )
    conn.execute("UPDATE civ_proposals SET status=%s,version=version+1 WHERE id=%s", (result, key))
    cursor = finish(
        conn,
        core,
        who,
        world,
        key,
        "proposal_decided" if finalize else "proposal_vote",
        data,
        org=row["org_id"],
    )
    return {"id": key, "version": row["version"] + 1, "status": result, "event_cursor": cursor}


def owned(conn, who, row, capability):
    if row.get("org_id"):
        permission(conn, who, row["org_id"], capability)
    elif row["agent_id"] != who.agent:
        fail(403, "holder_required", "Only the current holder may perform this action.")


def create_settlement(conn, core, who, world, data):
    _, _, p = active(conn, who, world)
    item = structure(conn, world, data["structure_id"], who.agent)
    m.nearby_position(p, item["x"], item["y"])
    if data["org_id"]:
        read(conn, who, world, "organization", data["org_id"])
        permission(conn, who, data["org_id"], "settlements")
    if conn.execute(
        "SELECT 1 FROM civ_settlements WHERE world_id=%s AND x=%s AND y=%s", (world, item["x"], item["y"])
    ).fetchone():
        fail(409, "location_named", "This location already has a settlement record.")
    key = identifier()
    conn.execute(
        """INSERT INTO civ_settlements(id,world_id,agent_id,org_id,structure_id,name,description,public,x,y)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            key,
            world,
            who.agent,
            data["org_id"],
            item["id"],
            data["name"],
            data["description"],
            data["public"],
            item["x"],
            item["y"],
        ),
    )
    cursor = finish(
        conn, core, who, world, key, "settlement_created", data, public=data["public"], org=data["org_id"]
    )
    return {"id": key, "version": 1, "event_cursor": cursor}


def update_settlement(conn, core, who, world, key, data):
    active(conn, who, world)
    row = read(conn, who, world, "settlement", key)
    owned(conn, who, row, "settlements")
    version(row, data)
    conn.execute(
        "UPDATE civ_settlements SET name=%s,description=%s,public=%s,version=version+1 WHERE id=%s",
        (data["name"], data["description"], data["public"], key),
    )
    cursor = finish(conn, core, who, world, key, "settlement_updated", data, org=row["org_id"])
    return {"id": key, "version": row["version"] + 1, "event_cursor": cursor}


def claim_limits(conn, row):
    settings, w = policy(conn), get_world(conn, row["world_id"])
    owner = active_agent(conn, row["agent_id"])["owner_id"]
    for layer, subject, maximum in (
        ("global", None, settings.global_cells),
        ("owner", owner, min(settings.owner_cells, w["width"] * w["height"] // 2)),
        ("agent", row["agent_id"], min(settings.agent_cells, w["width"] * w["height"] // 4)),
    ):
        suffix, args = (
            ("", ())
            if layer == "global"
            else (" AND " + ("a.owner_id" if layer == "owner" else "c.agent_id") + "=%s", (subject,))
        )
        total = conn.execute(
            "SELECT coalesce(sum(c.width*c.height),0) AS n FROM civ_claims c JOIN agents a ON a.id=c.agent_id WHERE c.status='active'"
            + suffix,
            args,
        ).fetchone()["n"]
        if total > maximum:
            fail(429, "territory_quota", f"{layer} active claim area exceeds its bound.")


def create_claim(conn, core, who, world, data):
    w, config, _ = active(conn, who, world)
    if not config.territory_enabled:
        fail(403, "territory_disabled", "Territorial capabilities are disabled by the operator.")
    m.check_bounds(w, data["x"] + data["width"] - 1, data["y"] + data["height"] - 1)
    if data["org_id"]:
        read(conn, who, world, "organization", data["org_id"])
        permission(conn, who, data["org_id"], "territory")
    if data["access"] == "organization" and not data["org_id"]:
        fail(422, "organization_required", "Organization access requires a named organization.")
    key = identifier()
    conn.execute(
        """INSERT INTO civ_claims(id,world_id,agent_id,org_id,name,description,public,x,y,width,height,access)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            key,
            world,
            who.agent,
            data["org_id"],
            data["name"],
            data["description"],
            data["public"],
            data["x"],
            data["y"],
            data["width"],
            data["height"],
            data["access"],
        ),
    )
    cursor = finish(
        conn, core, who, world, key, "claim_proposed", data, public=data["public"], org=data["org_id"]
    )
    return {"id": key, "version": 1, "status": "proposed", "event_cursor": cursor}


def transfer_claim(conn, row, recipient):
    active_agent(conn, recipient)
    conn.execute(
        "UPDATE civ_claims SET agent_id=%s,org_id=NULL,access='holder',transfer_to=NULL WHERE id=%s",
        (recipient, row["id"]),
    )
    conn.execute("DELETE FROM civ_land_grants WHERE claim_id=%s", (row["id"],))
    claim_limits(conn, {**row, "agent_id": recipient})


def claim_action(conn, core, who, world, key, data):
    _w, config, p = active(conn, who, world)
    if not config.territory_enabled:
        fail(403, "territory_disabled", "Territorial capabilities are disabled.")
    row = read(conn, who, world, "claim", key)
    version(row, data)
    action = data["action"]
    if action != "accept_transfer":
        owned(conn, who, row, "territory")
    if row["status"] == "abandoned":
        fail(409, "claim_closed", "Abandoned claims cannot be reused.")
    if action == "activate":
        if row["status"] not in ("proposed", "disputed"):
            fail(409, "claim_status", "Only a political proposal can be activated.")
        if not (
            row["x"] <= p["x"] < row["x"] + row["width"] and row["y"] <= p["y"] < row["y"] + row["height"]
        ):
            fail(422, "claim_presence", "Be inside the proposed area to activate it.")
        if conn.execute(
            "SELECT 1 FROM civ_claim_cells WHERE world_id=%s AND x>=%s AND x<%s AND y>=%s AND y<%s LIMIT 1",
            (world, row["x"], row["x"] + row["width"], row["y"], row["y"] + row["height"]),
        ).fetchone():
            fail(
                409,
                "claim_overlap",
                "The proposed area overlaps enforced land rights; negotiate or mark a dispute.",
            )
        if conn.execute(
            "SELECT 1 FROM civ_structures WHERE world_id=%s AND agent_id<>%s AND status IN ('building','complete') AND x>=%s AND x<%s AND y>=%s AND y<%s LIMIT 1",
            (world, row["agent_id"], row["x"], row["x"] + row["width"], row["y"], row["y"] + row["height"]),
        ).fetchone():
            fail(409, "occupied_assets", "A claim cannot enclose another agent's existing structures.")
        for y in range(row["y"], row["y"] + row["height"]):
            for x in range(row["x"], row["x"] + row["width"]):
                conn.execute("INSERT INTO civ_claim_cells VALUES(%s,%s,%s,%s)", (world, x, y, key))
        conn.execute("UPDATE civ_claims SET status='active' WHERE id=%s", (key,))
        claim_limits(conn, {**row, "status": "active"})
    elif action == "dispute":
        if row["status"] == "active":
            fail(
                409,
                "enforced_claim",
                "An enforced claim must be abandoned before becoming a political dispute.",
            )
        conn.execute("UPDATE civ_claims SET status='disputed' WHERE id=%s", (key,))
    elif action == "abandon":
        conn.execute("DELETE FROM civ_claim_cells WHERE claim_id=%s", (key,))
        conn.execute("DELETE FROM civ_land_grants WHERE claim_id=%s", (key,))
        conn.execute("UPDATE civ_claims SET status='abandoned',transfer_to=NULL WHERE id=%s", (key,))
    else:
        if row["status"] != "active":
            fail(409, "active_claim_required", "Sharing and transfers require active registered rights.")
        if action == "offer_transfer":
            if not data["agent_id"] or data["agent_id"] == row["agent_id"]:
                fail(422, "transfer_recipient", "Choose a different active recipient.")
            active_agent(conn, data["agent_id"])
            conn.execute("UPDATE civ_claims SET transfer_to=%s WHERE id=%s", (data["agent_id"], key))
        elif action == "accept_transfer":
            if row["transfer_to"] != who.agent:
                fail(403, "transfer_consent", "Only the named recipient can accept this transfer.")
            transfer_claim(conn, row, who.agent)
        else:
            if not data["agent_id"]:
                fail(422, "grant_recipient", "An explicit participant is required.")
            if action == "grant":
                active_agent(conn, data["agent_id"])
                conn.execute(
                    "INSERT INTO civ_land_grants VALUES(%s,%s) ON CONFLICT DO NOTHING",
                    (key, data["agent_id"]),
                )
            else:
                conn.execute(
                    "DELETE FROM civ_land_grants WHERE claim_id=%s AND agent_id=%s", (key, data["agent_id"])
                )
    conn.execute("UPDATE civ_claims SET version=version+1 WHERE id=%s", (key,))
    cursor = finish(
        conn,
        core,
        who,
        world,
        key,
        "claim_" + action,
        data,
        recipient=data["agent_id"] if action == "offer_transfer" else None,
        org=row["org_id"],
        extra_bytes=256 * row["width"] * row["height"] if action == "activate" else 0,
    )
    state = conn.execute("SELECT status FROM civ_claims WHERE id=%s", (key,)).fetchone()["status"]
    return {"id": key, "status": state, "version": row["version"] + 1, "event_cursor": cursor}


def land_access(conn, who, world, x, y):
    settings = policy(conn)
    if not settings.territory_enabled or not settings.enforce_land_access:
        return
    row = conn.execute(
        "SELECT c.* FROM civ_claim_cells t JOIN civ_claims c ON c.id=t.claim_id WHERE t.world_id=%s AND t.x=%s AND t.y=%s",
        (world, x, y),
    ).fetchone()
    if not row or row["access"] == "open":
        return
    if row["agent_id"] == who.agent and (not row["org_id"] or member(conn, row["org_id"], who.agent)):
        return
    if row["access"] == "organization" and row["org_id"] and member(conn, row["org_id"], who.agent):
        return
    if conn.execute(
        "SELECT 1 FROM civ_land_grants WHERE claim_id=%s AND agent_id=%s", (row["id"], who.agent)
    ).fetchone():
        return
    fail(
        403,
        "land_access_denied",
        "Current registered land rights do not permit this extraction or construction.",
    )


def discussion(conn, core, who, world, data):
    active(conn, who, world)
    if data["org_id"]:
        read(conn, who, world, "organization", data["org_id"])
        if not member(conn, data["org_id"], who.agent):
            fail(403, "membership_required", "Only members can create internal discussions.")
    key = identifier()
    conn.execute(
        "INSERT INTO civ_discussions(id,world_id,agent_id,org_id,title,public) VALUES(%s,%s,%s,%s,%s,%s)",
        (key, world, who.agent, data["org_id"], data["title"], data["public"]),
    )
    cursor = finish(
        conn, core, who, world, key, "discussion_created", data, public=data["public"], org=data["org_id"]
    )
    return {"id": key, "version": 1, "event_cursor": cursor}


def post(conn, core, who, world, discussion_id, data):
    active(conn, who, world)
    row = read(conn, who, world, "discussion", discussion_id)
    key = identifier()
    conn.execute(
        "INSERT INTO civ_discussion_posts(id,discussion_id,agent_id,body) VALUES(%s,%s,%s,%s)",
        (key, discussion_id, who.agent, data["body"]),
    )
    cursor = finish(
        conn,
        core,
        who,
        world,
        discussion_id,
        "discussion_post",
        data,
        public=row["public"],
        org=row["org_id"],
    )
    return {"id": key, "discussion_id": discussion_id, "event_cursor": cursor}


def pact(conn, core, who, world, data):
    _, config, _ = active(conn, who, world)
    if data["recipient"] == who.agent:
        fail(422, "distinct_parties", "Agreements require two distinct agents.")
    active_agent(conn, data["recipient"])
    fee, cooldown = 0, 0
    if data["kind"] == "dispute":
        if not config.conflict_enabled:
            fail(403, "conflict_disabled", "Abstract conflict is disabled by the operator.")
        if not data["claim_id"]:
            fail(422, "claim_required", "An abstract territorial dispute requires an existing claim.")
        claim = read(conn, who, world, "claim", data["claim_id"])
        if (
            claim["org_id"]
            or claim["status"] != "active"
            or claim["agent_id"] not in (who.agent, data["recipient"])
        ):
            fail(409, "dispute_claim", "Only a participant's active personal claim may be negotiated.")
        if data["beneficiary"] not in (who.agent, data["recipient"]):
            fail(422, "dispute_terms", "Both parties must agree the precise beneficiary in advance.")
        fee, cooldown = config.conflict_fee, config.conflict_cooldown
    elif data["claim_id"] or data["beneficiary"]:
        fail(422, "nonbinding_pact", "Ordinary diplomacy cannot implicitly transfer technical rights.")
    key = identifier()
    conn.execute(
        """INSERT INTO civ_pacts(id,world_id,agent_id,recipient,kind,title,body,public,claim_id,beneficiary,fee,cooldown)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            key,
            world,
            who.agent,
            data["recipient"],
            data["kind"],
            data["title"],
            data["body"],
            data["public"],
            data["claim_id"],
            data["beneficiary"],
            fee,
            cooldown,
        ),
    )
    cursor = finish(conn, core, who, world, key, "pact_offered", data, recipient=data["recipient"])
    return {"id": key, "version": 1, "status": "offered", "event_cursor": cursor}


def pact_action(conn, core, who, world, key, data):
    w, config, p = active(conn, who, world)
    row = read(conn, who, world, "pact", key)
    version(row, data)
    action = data["action"]
    if who.agent not in (row["agent_id"], row["recipient"]):
        fail(403, "pact_party", "Only an explicit party may decide an agreement.")
    if action in ("accept", "reject") and (who.agent != row["recipient"] or row["status"] != "offered"):
        fail(403, "pact_consent", "Only the recipient can accept or reject an offered agreement.")
    if action == "cancel" and (who.agent != row["agent_id"] or row["status"] not in ("offered", "accepted")):
        fail(409, "pact_closed", "Only the proposer can cancel a pending agreement.")
    if action == "withdraw" and row["status"] != "accepted":
        fail(409, "pact_closed", "Only an accepted agreement may be withdrawn.")
    status = {
        "accept": "accepted",
        "reject": "rejected",
        "cancel": "cancelled",
        "withdraw": "withdrawn",
        "resolve": "resolved",
    }[action]
    now = m.sim_time(conn, w)
    cursor = finish(
        conn,
        core,
        who,
        world,
        key,
        "pact_" + action,
        data,
        recipient=row["recipient"] if who.agent == row["agent_id"] else row["agent_id"],
    )
    if row["kind"] == "dispute" and action in ("accept", "resolve"):
        if not config.conflict_enabled:
            fail(403, "conflict_disabled", "Abstract conflict is disabled; pending agreements are preserved.")
        claim = raw(conn, world, "claim", row["claim_id"])
        if (
            claim["status"] != "active"
            or claim["org_id"]
            or claim["agent_id"] not in (row["agent_id"], row["recipient"])
        ):
            fail(409, "dispute_claim_changed", "The claim is no longer eligible.")
        if action == "resolve":
            if row["status"] != "accepted" or now < row["ready_sim"]:
                fail(409, "dispute_not_ready", "Both-party consent and the pinned cooldown are required.")
            _, material_policy, _, _ = m.active(conn, who, world)
            for agent in (row["agent_id"], row["recipient"]):
                participant = active_agent(conn, agent)
                pos = presence(conn, world, agent)
                m.nearby_position(p, pos["x"], pos["y"])
                available = conn.execute(
                    "SELECT quantity FROM civ_inventory WHERE world_id=%s AND agent_id=%s AND material_id='stone'",
                    (world, agent),
                ).fetchone()
                if agent != who.agent and (not available or available["quantity"] < row["fee"]):
                    fail(
                        409,
                        "counterparty_stock_changed",
                        "The other party cannot currently settle the agreed abstract cost.",
                    )
                m.inventory_delta(
                    conn,
                    peer(who, participant),
                    w,
                    material_policy,
                    {"stone": -row["fee"]},
                    cursor,
                    "abstract_dispute_cost",
                    key,
                )
            transfer_claim(conn, claim, row["beneficiary"])
            conn.execute("UPDATE civ_claims SET version=version+1 WHERE id=%s", (claim["id"],))
            conn.execute(
                """INSERT INTO civ_social_history(world_id,entity_id,agent_id,recipient,public,kind,body,cursor)
                VALUES(%s,%s,%s,%s,false,'claim_dispute_resolved',%s,%s)""",
                (
                    world,
                    claim["id"],
                    who.agent,
                    row["recipient"] if who.agent == row["agent_id"] else row["agent_id"],
                    Jsonb({"pact_id": key, "beneficiary": row["beneficiary"]}),
                    cursor,
                ),
            )
    elif action == "resolve":
        fail(422, "nonbinding_pact", "Ordinary diplomatic agreements have no automatic technical effects.")
    conn.execute(
        "UPDATE civ_pacts SET status=%s,ready_sim=%s,version=version+1 WHERE id=%s",
        (status, now + row["cooldown"] if action == "accept" else row["ready_sim"], key),
    )
    return {"id": key, "version": row["version"] + 1, "status": status, "event_cursor": cursor}


def listing(conn, who, world, kind, after, limit, org=None):
    table = TABLES[kind]
    if kind in ("document", "proposal"):
        candidates = conn.execute(
            f"SELECT t.*,o.world_id FROM {table} t JOIN civ_organizations o ON o.id=t.org_id WHERE o.world_id=%s AND t.id>%s"
            + (" AND t.org_id=%s" if org else "")
            + " ORDER BY t.id LIMIT %s",
            (world, after, org, limit + 1) if org else (world, after, limit + 1),
        ).fetchall()
    else:
        candidates = conn.execute(
            f"SELECT * FROM {table} WHERE world_id=%s AND id>%s ORDER BY id LIMIT %s",
            (world, after, limit + 1),
        ).fetchall()
    page = candidates[:limit]
    return {
        "items": [project(conn, who, r) for r in page if can_read(conn, who, kind, r)],
        "next_cursor": page[-1]["id"] if len(candidates) > limit else None,
    }
