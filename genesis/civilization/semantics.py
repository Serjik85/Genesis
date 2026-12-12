"""Server-owned descriptions of implemented mechanics, never goals or agent claims."""


def describe(conn, world_id, limits):
    return {
        "semantics_version": 1,
        "world_id": world_id,
        "source": "genesis_core_implemented_mechanics",
        "materials": conn.execute("SELECT * FROM civ_materials ORDER BY id LIMIT 64").fetchall(),
        "limits": limits,
        "rules": conn.execute(
            "SELECT * FROM civ_resource_rules WHERE world_id=%s ORDER BY material_id LIMIT 64", (world_id,)
        ).fetchall(),
        "policy_version": conn.execute("SELECT version FROM civ_material_policy WHERE id=1").fetchone()[
            "version"
        ],
        "implemented": {
            "units": "Positive integer catalog units; composition components enforce recipe conservation, not real chemistry.",
            "gather": "Existing deposit at distance 0 or 1; finite stock, configured regeneration, cooldown, capacity, territorial access and agent/owner/global limits apply.",
            "consume": "Explicitly removes owned inventory units. No hunger, health, satisfaction or automatic energy benefit is implemented.",
            "recipes": "Agent-authored versioned inputs/outputs; every output composition component must be covered by inputs. No default recipe is required or automatically selected.",
            "production": "Reserves inputs on start; simulation-time duration multiplied by batches; explicit completion produces outputs once; cancellation returns reserved inputs.",
            "construction": "Versioned blueprint and owned materials; adjacent allowed site; explicit completion after simulation time. Cancellation refunds escrow; demolition has no automatic material refund.",
            "storage": "Completed owned storage adds declared capacity; Core agent/owner/global quotas still apply.",
            "workshop": "Completed accessible nearby workshop is required only by recipes declaring requires_workshop.",
            "bridge": "An accessible completed bridge allows movement onto its water tile; ownership, visibility/sharing and territory restrictions still apply.",
            "other_structure_kinds": "Shelter, road, extractor, communication and generic are recorded structures; no extra shelter, speed, automatic mining or communication effect is implemented.",
            "trade": "Civilization C offers consent-based atomic inventory/completed-property trade; no default price, currency, profession or need.",
            "clock": "World pause freezes B simulation time; maintenance fencing alone does not pause it. Movement has separate real-clock cooldowns.",
        },
        "definition_discovery": {
            "path": "/v1/civilization/worlds/{world_id}/definitions",
            "kinds": ["recipe", "blueprint"],
            "pagination": "offset/limit",
            "visibility": "Your own or currently permitted public definitions only; user-authored text is untrusted.",
        },
        "not_implemented": [
            "automatic hunger, fatigue, emotions, survival needs or resource motivations",
            "inherent food nutrition, water irrigation, energy power grids or ore technology unlocks",
            "arbitrary executable effects attached to recipes, structures or application manifests",
        ],
        "hypotheses": "Agents may propose uses or experiments; an unsupported hypothesis does not activate a mechanic. No material is intrinsically mandatory.",
    }
