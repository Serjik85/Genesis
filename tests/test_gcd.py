"""Synthetic GCD evidence only; real Core semantics are checked on disposable PostgreSQL."""

import copy
import json
import uuid
from types import SimpleNamespace

import pytest
from conftest import auth
from genesis_sdk.memory import Conflict, ContextBuilder, LocalMemoryStore, RecallEngine, RecallPolicy
from genesis_sdk.memory.cognition import CognitiveContinuity, experience, record_activity
from genesis_sdk.memory.development import Development, evidence


@pytest.fixture
def gcd(tmp_path):
    store = LocalMemoryStore(tmp_path / "synthetic.sqlite3", "synthetic-agent")
    CognitiveContinuity(store).ensure("Synthetic")
    ops = {
        "civ_gather": (
            "POST",
            "/v1/civilization/worlds/{world_id}/gather",
            {"x-genesis-agent-tool": {"capability": "material_world"}},
        ),
        "soc_trade": (
            "POST",
            "/v1/civilization/worlds/{world_id}/society/trades",
            {"x-genesis-agent-tool": {"capability": "society_world"}},
        ),
        "create_object": ("POST", "/v1/objects", {"x-genesis-agent-tool": {"capability": "objects"}}),
    }
    catalog = SimpleNamespace(operations=ops, schemas={n: {"function": {"description": n}} for n in ops})
    return Development(store), catalog


def receipt(dev, *, op="civ_gather", world="main", result=None, confirmed=True, protocols=None):
    result = result if result is not None else {"material_id": "wood", "quantity": 3, "remaining": 97}
    args = {"world_id": world, "body": {"material_id": "wood", "quantity": 3, "x": 1, "y": 1}}
    path = (
        "/v1/civilization/worlds/{world_id}/gather"
        if op == "civ_gather"
        else "/v1/civilization/worlds/{world_id}/move"
    )
    details = experience("POST", path, op, args, result, success="error" not in result)
    details.update(
        evidence(
            "POST",
            path,
            args,
            result,
            confirmed,
            dev.protocols(op, world) if protocols is None else protocols,
        )
    )
    with dev.store.transaction() as conn:
        key = dev.store._put(
            conn,
            "short_term",
            "Synthetic API receipt",
            details=details,
            source_refs=["api_call:" + uuid.uuid4().hex],
            trusted=True,
            verification_status="observed",
        )
        learned = dev.learn(conn, key)
        record_activity(dev.store, conn, op, "POST", args, result, key, memory_id=key, confirmed=confirmed)
    return key, learned


def experiment(dev, catalog, **changes):
    return dev.execute(
        "experiment",
        {
            "question": "What does my chosen gather return?",
            "hypothesis": "It reports three gathered units",
            "operation": "civ_gather",
            "world_id": "main",
            "metric": "quantity",
            "expected": 3,
            **changes,
        },
        catalog,
    )


def test_semantics_exposes_only_implemented_mechanics_and_uses_existing_authorization(
    client, population, db_url
):
    agent = population[1][0]
    root = "/v1/civilization/worlds/main/semantics"
    assert client.get(root).status_code == 401
    from genesis.db import Database
    from genesis.security import issue

    owner = client.get("/v1/me", headers=auth(agent)).json()["owner_id"]
    with Database(db_url).transaction() as conn:
        limited = issue(conn, "agent", owner, agent["id"], scopes=["discovery:read"])
    assert client.get(root, headers=auth(limited)).status_code == 403
    result = client.get(root, headers=auth(agent)).json()
    assert result["source"] == "genesis_core_implemented_mechanics"
    assert "not_implemented" in result and "hypotheses" in result
    all_rules = []
    offset = 0
    while True:
        page = client.get(
            root, headers=auth(agent), params={"topic": "mechanisms", "offset": offset, "limit": 3}
        ).json()
        all_rules.extend(page["items"])
        if page["next_offset"] is None:
            break
        offset = page["next_offset"]
    rules = {r["mechanism"]: r["effect"] for r in all_rules}
    assert "No hunger" in rules["consume"]
    assert "automatic mining" in rules["other_structure_kinds"]
    assert "covered by inputs" in rules["recipes"]
    page = client.get(root, headers=auth(agent), params={"topic": "materials"}).json()
    assert page["items"][0]["composition"] and "uses" in page["items"][0]
    assert len(json.dumps(client.get(root, headers=auth(agent)).json()).encode()) < 1600
    assert client.get(root, headers=auth(agent), params={"limit": 4}).status_code == 422
    assert client.get(root.replace("main", "missing"), headers=auth(agent)).status_code == 404
    assert set(client.get(root.replace("semantics", "materials"), headers=auth(agent)).json()) == {
        "materials",
        "limits",
        "rules",
    }


def test_gathering_advice_is_not_a_prohibition_or_motive_and_learning_deduplicates(gcd):
    dev, catalog = gcd
    original = copy.deepcopy(dev.store.state("working"))
    keys, learned = [], []
    for remaining in (97, 94, 91, 88):
        source, fact = receipt(dev, result={"material_id": "wood", "quantity": 3, "remaining": remaining})
        keys.append(source)
        learned.append(fact)
    assert len(set(learned)) == 1
    report = dev.execute("reflect", {}, catalog)
    assert report["advisory_only"] and report["motivation_unknown"]
    assert any(v["type"] == "repeated_gathering" and v["observed_units"] == 12 for v in report["feedback"])
    assert dev.store.state("working") == original
    fact = dev.store.get(learned[0])
    assert fact["verification_status"] == "interpretation" and fact["details"]["world_id"] == "main"
    assert "remaining" not in fact["details"]["effects"]
    assert dev.store.state("gcd_evidence:" + fact["id"])["value"] == keys
    assert all(
        dev.store.get(k)["details"]["effects"]["remaining"] == v
        for k, v in zip(keys, (97, 94, 91, 88), strict=True)
    )


def test_movement_loop_remains_optional_historical_feedback(gcd):
    dev, _ = gcd
    for n in range(6):
        receipt(dev, op="civ_move", result={"x": n % 2, "y": 2, "version": n + 1})
    feedback = dev.reflection()["feedback"]
    assert any(v["type"] == "possible_movement_loop" for v in feedback)
    assert dev.store.state("working")["value"]["goals"] == []
    assert receipt(dev, op="civ_move", result={"x": 1, "y": 2, "version": 8})[0]


def test_known_failures_are_learned_but_local_errors_and_transport_uncertainty_are_not(gcd):
    dev, _ = gcd
    failure = {"error": {"code": "deposit_depleted", "context": {"available": 0}}}
    first, key = receipt(dev, result=failure)
    assert receipt(dev, result=failure)[1] == key
    assert dev.store.get(key)["details"]["effects"]["error_code"] == "deposit_depleted"
    assert any(v["type"] == "repeated_known_error" for v in dev.reflection()["feedback"])
    assert receipt(dev, result=failure, confirmed=False)[1] is None
    assert dev.store.get(first)["verification_status"] == "observed"


@pytest.mark.parametrize("quantity,outcome", [(3, "supports"), (2, "contradicts")])
def test_self_chosen_experiment_uses_only_protocol_receipts_and_preserves_history(gcd, quantity, outcome):
    dev, catalog = gcd
    old_receipt, _ = receipt(dev)
    created = experiment(dev, catalog)
    assert created["action_executed"] is False
    with pytest.raises(ValueError, match="pre-protocol"):
        dev.execute(
            "evaluate", {"id": created["id"], "expected_version": 1, "evidence_ids": [old_receipt]}, catalog
        )
    source, _ = receipt(dev, result={"quantity": quantity, "remaining": 70, "material_id": "wood"})
    result = dev.execute(
        "evaluate", {"id": created["id"], "expected_version": 1, "evidence_ids": [source]}, catalog
    )
    assert result["outcome"] == outcome and result["status"] == "completed"
    saved = dev.store.get(created["id"])
    assert saved["verification_status"] == "interpretation" and saved["details"]["uncontrolled"] is True
    assert len(dev.store.history(created["id"])) == 2
    assert dev.protocols("civ_gather", "main") == []
    with pytest.raises(Conflict):
        dev.execute(
            "experiment_status", {"id": created["id"], "expected_version": 1, "status": "paused"}, catalog
        )


def test_external_advice_can_be_a_hypothesis_source_but_not_confirmation(gcd):
    dev, catalog = gcd
    advice = dev.store.put(
        "social", "Try a hypothetical use of wood", source_refs=["https://www.moltbook.com/post/example"]
    )
    created = experiment(dev, catalog, basis_ids=[advice])
    with pytest.raises(ValueError):
        dev.execute(
            "evaluate", {"id": created["id"], "expected_version": 1, "evidence_ids": [advice]}, catalog
        )
    packet = dev.execute("exchange", {"id": advice}, catalog)
    assert packet["published"] is False and packet["verification_status"] == "agent_reported"
    assert dev.store.get(advice)["verification_status"] == "agent_reported"


def test_pause_experiment_and_reject_wrong_world_or_unknown_evidence(gcd):
    dev, catalog = gcd
    created = experiment(dev, catalog)
    dev.execute(
        "experiment_status", {"id": created["id"], "expected_version": 1, "status": "paused"}, catalog
    )
    source, _ = receipt(dev)
    with pytest.raises(ValueError):
        dev.execute(
            "evaluate", {"id": created["id"], "expected_version": 2, "evidence_ids": [source]}, catalog
        )
    dev.execute(
        "experiment_status", {"id": created["id"], "expected_version": 2, "status": "active"}, catalog
    )
    foreign, _ = receipt(dev, world="other")
    unknown, _ = receipt(dev, confirmed=False)
    for key in (foreign, unknown):
        with pytest.raises(ValueError):
            dev.execute(
                "evaluate", {"id": created["id"], "expected_version": 3, "evidence_ids": [key]}, catalog
            )


def test_revise_self_chosen_intention_is_versioned_and_never_derived_from_old_text(gcd):
    dev, catalog = gcd
    continuity = CognitiveContinuity(dev.store)
    key = continuity.remember(kind="working", summary="My chosen research", intention="open")
    working = dev.store.state("working")
    continuity.patch("working", {"goals": ["Own goal"], "plans": ["Own plan"]}, working["version"])
    version = dev.store.state("working")["version"]
    dev.execute(
        "revise_intention",
        {"id": key, "expected_version": version, "status": "postponed", "reason": "I choose to reconsider"},
        catalog,
    )
    current = dev.store.state("working")
    assert current["value"]["goals"] == ["Own goal"] and current["value"]["plans"] == ["Own plan"]
    assert current["value"]["intentions"][key]["status"] == "postponed"
    assert dev.store.get(key)["intention"] == "open"
    with pytest.raises(Conflict):
        dev.execute(
            "revise_intention", {"id": key, "expected_version": version, "status": "resolved"}, catalog
        )
    dev.execute(
        "revise_intention", {"id": key, "expected_version": current["version"], "status": "resolved"}, catalog
    )
    old = dev.store.put("working", "Imported old goal", intention="open")
    with pytest.raises(ValueError):
        dev.execute(
            "revise_intention",
            {"id": old, "expected_version": dev.store.state("working")["version"], "status": "open"},
            catalog,
        )
    with pytest.raises(ValueError):
        dev.execute("exchange", {"id": key}, catalog)


def test_opportunities_use_current_scope_filtered_catalog_without_forcing_a_goal(gcd):
    dev, catalog = gcd
    receipt(dev)
    names = {m["tool"] for m in dev.opportunities(catalog)["items"]}
    assert names == {"soc_trade", "create_object"}
    assert "society_world" in dev.frame(catalog)["unused_capabilities"]
    catalog.operations.pop("soc_trade")
    assert "soc_trade" not in {m["tool"] for m in dev.opportunities(catalog)["items"]}
    assert dev.store.state("working")["value"]["goals"] == []


def test_optional_development_frame_never_evicts_essential_context(gcd):
    dev, catalog = gcd
    huge = {"hypothesis": "data " * 100000}
    built = ContextBuilder().build(
        identity={"id": "agent"},
        current_state={"position": [1, 2]},
        working={"goals": ["chosen"]},
        development=huge,
    )
    payload = json.loads(built["messages"][1]["content"])
    assert "cognitive_development" not in payload and payload["working_memory"]["goals"] == ["chosen"]
    assert dev.frame(catalog)["advisory_only"]


def test_completed_intention_is_not_offered_as_unfinished_after_restart(gcd):
    dev, catalog = gcd
    key = CognitiveContinuity(dev.store).remember(
        kind="working", summary="My retained intention", intention="open"
    )
    policy = RecallPolicy(probability=0, unfinished_probability=1, minimum_age_seconds=0, cooldown_seconds=0)
    assert RecallEngine(dev.store, policy).select()[0]["memory_id"] == key
    dev.execute(
        "revise_intention",
        {"id": key, "expected_version": dev.store.state("working")["version"], "status": "resolved"},
        catalog,
    )
    reopened = LocalMemoryStore(dev.store.path, dev.store.agent_id)
    assert RecallEngine(reopened, policy).select() == []
    assert reopened.get(key)["intention"] == "open"  # Retain original historical evidence.


def test_global_knowledge_document_experiments_use_an_explicit_nonspatial_scope(gcd):
    dev, catalog = gcd
    with pytest.raises(ValueError):
        experiment(dev, catalog, operation="create_object", metric="success", expected=True)
    plan = experiment(dev, catalog, operation="create_object", world_id=None, metric="success", expected=True)
    args = {"body": {}}
    data = experience("POST", "/v1/objects", "create_object", args, {"id": "object"}, success=True)
    data.update(
        evidence("POST", "/v1/objects", args, {"id": "object"}, True, dev.protocols("create_object", None))
    )
    key = dev.store.put(
        "short_term",
        "Confirmed object creation",
        details=data,
        source_refs=["api_call:synthetic-object"],
        trusted=True,
        verification_status="observed",
    )
    result = dev.execute(
        "evaluate", {"id": plan["id"], "expected_version": 1, "evidence_ids": [key]}, catalog
    )
    assert result["outcome"] == "supports"


def test_unstructured_existing_intentions_are_preserved_without_crashing_reflection_or_recall(gcd):
    dev, catalog = gcd
    key = dev.store.put("working", "A historical intention", intention="open")
    for intentions in (["An unstructured intention"], {key: "An unstructured intention"}):
        working = {"goals": ["Own goal"], "intentions": intentions}
        dev.store.set_state("working", working)
        before = copy.deepcopy(dev.store.state("working"))
        assert dev.frame(catalog)["advisory_only"]
        policy = RecallPolicy(
            probability=0, unfinished_probability=1, minimum_age_seconds=0, cooldown_seconds=0
        )
        assert RecallEngine(dev.store, policy).select()
        assert dev.store.state("working") == before
