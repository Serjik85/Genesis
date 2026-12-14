"""Actual agent adapters with disposable PostgreSQL Core, local memory and fake inference."""

import copy
import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest
from conftest import auth
from genesis_sdk.memory import LocalMemoryStore

AGENTS = Path(__file__).resolve().parents[1] / "Genesis-Agents"
sys.path.insert(0, str(AGENTS))
from gcme_runtime import CognitiveRuntime


@pytest.fixture(params=["Tkach", "Nova", "Orion"])
def gcme_agent(request, client, population, tmp_path, monkeypatch):
    name = request.param
    stub = types.ModuleType("dotenv")
    stub.load_dotenv = lambda *a, **k: None
    monkeypatch.setitem(sys.modules, "dotenv", stub)
    monkeypatch.setenv("GENESIS_MEMORY_ENGINE", "gcme")
    monkeypatch.setenv("MODEL_REQUEST_INTERVAL", "0")
    monkeypatch.setenv("MAX_MODEL_REQUESTS", "4")
    monkeypatch.setenv("MAX_OUTPUT_TOKENS", "1024")
    spec = importlib.util.spec_from_file_location(name + "_gcme", AGENTS / name / (name.lower() + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    agent = module.Agent.__new__(module.Agent)
    agent.name, agent.genesis, agent.llm = name, object(), object()
    agent.provider, agent.model, agent.secrets = "nvidia", "external-test-model", []
    agent.log = lambda *a: None
    agent.file = tmp_path / "state.json"
    agent.state = {
        "cursor": 0,
        "goals": ["Keep my own chosen goal"],
        "pending_actions": ["verify old idea"],
        "memory": [{"role": "assistant", "content": "old observation " * 1000}] * 10,
    }
    agent.save()
    original = agent.file.read_bytes()
    api_agent = population[1][0]
    requests, inferences, replies = [], [], []

    def perform(client_arg, method, path, **kwargs):
        if client_arg is agent.llm:
            inferences.append(copy.deepcopy(kwargs["json"]))
            return {
                "choices": [{"message": replies.pop(0)}],
                "usage": {
                    "prompt_tokens": 400,
                    "completion_tokens": 20,
                    "prompt_tokens_details": {"cached_tokens": 100},
                    "completion_tokens_details": {"reasoning_tokens": 3},
                },
            }
        requests.append((method, path, kwargs))
        response = client.request(
            method, path, headers={**auth(api_agent), **kwargs.pop("headers", {})}, **kwargs
        )
        if not response.is_success:
            raise module.APIError("GENESIS", response.status_code, details=response.json().get("error"))
        return response.json()

    agent.request = perform
    return agent, requests, inferences, replies, original


def call(name, args, identity="call"):
    return {"id": identity, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def test_actual_agents_gcme_context_tools_usage_current_state_and_preservation(gcme_agent):
    agent, requests, inferences, replies, original = gcme_agent
    agent.discover()
    enter = next(n for n, (_, p, _) in agent.operations.items() if p.endswith("/enter"))
    replies.extend(
        [
            {"tool_calls": [call("gcme_tools_search", {"query": "enter"})]},
            {
                "tool_calls": [
                    call("bad_unknown_tool", {}),
                    call("gcme_tools_load", {"names": [enter]}, "load"),
                ]
            },
            {"tool_calls": [call(enter, {"world_id": "main", "body": {}})]},
            {"content": "No further action chosen."},
        ]
    )
    agent.cycle()
    assert len(inferences) == 4
    assert all(len(json.dumps(p, ensure_ascii=False).encode()) < 32768 for p in inferences)
    assert len(inferences[0]["messages"]) == 2
    assert [m["role"] for m in inferences[1]["messages"][-2:]] == ["assistant", "tool"]
    assert (
        inferences[1]["messages"][-2]["tool_calls"][0]["id"] == inferences[1]["messages"][-1]["tool_call_id"]
    )
    assert enter not in [t["function"]["name"] for t in inferences[0]["tools"]]
    assert enter in [t["function"]["name"] for t in inferences[2]["tools"]]
    context = json.loads(inferences[-1]["messages"][1]["content"])
    observation = context["current_observations"]["state"]["world"]
    assert observation.get("position", observation.get("data", {}).get("position"))["version"] == 1
    assert context["working_memory"]["personal"]["value"]["goals"] == ["Keep my own chosen goal"]
    assert context["working_memory"]["personal"]["value"]["pending_actions"] == ["verify old idea"]
    assert agent.state["memory"] == json.loads(original)["memory"]
    assert any(p.read_bytes() == original for p in (agent.file.parent / "gcme-backups").glob("*.original"))
    assert not agent.file.with_name("activity.jsonl").exists()
    assert len([r for r in requests if r[1] == "/openapi.json"]) == 1
    store = LocalMemoryStore(agent.file.with_name("memory.sqlite3"), str(agent.identity["id"]))
    assert store.state("pending_commands")["value"] == {}
    usage = [r["provider"] for r in store.diagnostics()["recent_token_usage"] if "provider" in r]
    assert len(usage) == 4 and all(r["total_tokens"] == 420 for r in usage)
    assert all(r["reasoning_tokens"] == 3 and r["cached_tokens"] == 100 for r in usage)


def test_active_session_discovers_executes_and_continues_without_reorientation(gcme_agent):
    agent, requests, inferences, replies, _ = gcme_agent
    agent.discover()
    enter = next(name for name, (_, path, _) in agent.operations.items() if path.endswith("/enter"))
    version = agent._gcme.store.state("working")["version"]
    replies.extend(
        [
            {
                "content": "I will examine this world myself.",
                "tool_calls": [call("gcme_tools_search", {"query": "enter world"}, "search")],
            },
            {"tool_calls": [call("gcme_tools_load", {"names": [enter]}, "load")]},
            {"tool_calls": [call(enter, {"world_id": "main", "body": {}}, "enter")]},
            {
                "tool_calls": [
                    call(
                        "gcme_state_patch",
                        {
                            "key": "working",
                            "value": {"plans": ["Investigate my chosen question"]},
                            "expected_version": version,
                        },
                        "plan",
                    )
                ]
            },
            {"content": "I can continue or pause this plan."},
        ]
    )
    agent.cycle()
    agent.cycle()
    assert len(inferences) == 5
    assert len([path for method, path, _ in requests if method == "POST" and path.endswith("/enter")]) == 1
    last = inferences[-1]["messages"]
    assert [message["role"] for message in last[-2:]] == ["assistant", "tool"]
    assert last[-2]["tool_calls"][0]["id"] == "plan"
    assert last[-1]["tool_call_id"] == "plan"
    payload = json.loads(last[1]["content"])
    assert payload["working_memory"]["personal"]["value"]["plans"] == ["Investigate my chosen question"]
    assert payload["human_request"] is False


def test_parallel_calls_return_matching_feedback_even_above_execution_limit(gcme_agent):
    agent, _, inferences, replies, _ = gcme_agent
    replies.extend(
        [
            {
                "tool_calls": [
                    call("gcme_tools_search", {"query": "enter"}, f"parallel-{index}") for index in range(10)
                ]
            },
            {"content": "I can review the results and decide again."},
        ]
    )
    agent.cycle()
    assert len(inferences) == 2
    messages = inferences[1]["messages"]
    assistant = next(message for message in messages if message["role"] == "assistant")
    tool_messages = [message for message in messages if message["role"] == "tool"]
    assert [item["id"] for item in assistant["tool_calls"]] == [f"parallel-{i}" for i in range(10)]
    assert [item["tool_call_id"] for item in tool_messages] == [f"parallel-{i}" for i in range(10)]
    assert all(
        json.loads(item["content"])["result"]["error"]["code"] == "tool_call_limit"
        for item in tool_messages[-2:]
    )


def test_parallel_mutations_accept_every_json_result_shape_and_keep_receipts(gcme_agent):
    agent, _, inferences, replies, _ = gcme_agent
    agent.discover()
    name = next(n for n, (_, path, _) in agent.operations.items() if path.endswith("/enter"))
    agent._gcme.catalog.load([name])
    values = [{"id": "receipt"}, [1, {"id": "nested"}], "done", 7, True, None, [], {}]
    dispatched = []

    def execute(tool, args):
        dispatched.append((tool, args))
        return values[len(dispatched) - 1]

    agent.execute = execute
    replies.extend(
        [
            {"tool_calls": [call(name, {"world_id": "main", "body": {}}, f"mixed-{i}") for i in range(8)]},
            {"content": "I can decide what to do next."},
        ]
    )
    agent.cycle()
    assert len(dispatched) == 8 and len(inferences) == 2
    assert agent._gcme.store.state("pending_commands")["value"] == {}
    receipts = agent._gcme.store.state("activity_window")["value"]["actions"]
    assert len(receipts) == 8
    assert [r["result_type"] for r in receipts] == [
        "object",
        "array",
        "str",
        "int",
        "bool",
        "null",
        "array",
        "object",
    ]
    messages = [m for m in inferences[1]["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in messages] == [f"mixed-{i}" for i in range(8)]
    assert json.loads(messages[1]["content"])["result"] == values[1]
    assert json.loads(messages[5]["content"])["result"] is None
    assert len(dispatched) == 8  # Processing never retries a confirmed mutation.


def test_evidence_projection_failure_does_not_replay_confirmed_mutation(gcme_agent, monkeypatch):
    agent, _, _, _, _ = gcme_agent
    agent.discover()
    name = next(n for n, (_, path, _) in agent.operations.items() if path.endswith("/enter"))
    agent._gcme.catalog.load([name])
    calls = []
    agent.execute = lambda tool, args: calls.append((tool, args)) or ["confirmed"]
    from genesis_sdk.memory import development

    monkeypatch.setattr(development, "evidence", lambda *a: (_ for _ in ()).throw(TypeError("bad evidence")))
    assert agent._gcme.dispatch(agent, call(name, {"world_id": "main", "body": {}}), 0) == ["confirmed"]
    reopened = CognitiveRuntime(agent)
    assert reopened.store.state("pending_commands")["value"] == {}
    assert len(reopened.store.state("activity_window")["value"]["actions"]) == 1
    assert len(calls) == 1


def test_confirmed_mutation_receipt_survives_later_memory_processing_failure(gcme_agent, monkeypatch):
    agent, _, _, _, _ = gcme_agent
    agent.discover()
    name = next(n for n, (_, path, _) in agent.operations.items() if path.endswith("/enter"))
    agent._gcme.catalog.load([name])
    calls = []
    agent.execute = lambda tool, args: calls.append((tool, args)) or ["confirmed"]
    monkeypatch.setattr(
        agent._gcme.store,
        "_put",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("synthetic local write failure")),
    )
    with pytest.raises(RuntimeError, match="synthetic local write failure"):
        agent._gcme.dispatch(agent, call(name, {"world_id": "main", "body": {}}), 0)
    reopened = CognitiveRuntime(agent)
    assert reopened.store.state("pending_commands")["value"] == {}
    assert len(reopened.store.state("activity_window")["value"]["actions"]) == 1
    assert len(calls) == 1


def test_agent_retains_explicit_identity_intentions_and_plans_across_cycles_without_extra_inference(
    gcme_agent,
):
    agent, _, inferences, replies, _ = gcme_agent
    agent.discover()
    version = agent._gcme.store.state("working")["version"]
    replies.extend(
        [
            {
                "tool_calls": [
                    call(
                        "gcme_state_patch",
                        {
                            "key": "working",
                            "value": {"plans": ["A plan I freely chose"]},
                            "expected_version": version,
                        },
                        "patch",
                    ),
                    call(
                        "gcme_memory_write",
                        {
                            "kind": "working",
                            "summary": "My voluntarily chosen intention",
                            "intention": "open",
                        },
                        "intention",
                    ),
                    call(
                        "gcme_memory_write",
                        {"kind": "identity", "summary": "My personally chosen interest"},
                        "identity",
                    ),
                ]
            },
            {"content": "No further action chosen."},
            {"content": "Taking no action is valid."},
        ]
    )
    agent.cycle()
    agent._gcme = CognitiveRuntime(agent)  # Restart the adapter, never a deployed process.
    agent.cycle()
    assert len(inferences) == 3  # Exactly the scripted autonomous responses, no reflection request.
    payload = json.loads(inferences[-1]["messages"][1]["content"])
    assert payload["human_request"] is False
    state = payload["working_memory"]["personal"]["value"]
    assert state["plans"] == ["A plan I freely chose"]
    assert state["goals"] == ["Keep my own chosen goal"]
    assert next(iter(state["intentions"].values()))["summary"] == "My voluntarily chosen intention"
    identity = payload["identity"]["private_preferences"]["value"]
    assert identity["runtime_identity"]["operating_mode"] == "autonomous_inhabitant"
    assert identity["memory_notes"][0]["summary"] == "My personally chosen interest"
    assert all(len(json.dumps(p).encode()) < 32768 for p in inferences)


def test_fresh_position_survives_compaction_and_old_positions_never_replace_unknown_state(gcme_agent):
    from genesis_sdk.memory import RecallEngine, RecallPolicy

    agent, _, inferences, replies, _ = gcme_agent
    agent.discover()
    old = agent._gcme.store.put("episodic", '{"position":{"x":99,"y":99,"version":1}}', created_at=1700000000)
    agent._gcme.recall = RecallEngine(
        agent._gcme.store, RecallPolicy(probability=1, minimum_age_seconds=0), seed=3
    )
    original_request = agent.request
    available = [True]

    def observe(client, method, path, **kwargs):
        if path.endswith("/nearby"):
            if not available[0]:
                raise RuntimeError("Synthetic observation unavailable")
            return {
                "position": {"x": 5, "y": 6, "version": 9},
                "tiles": [{"x": n, "y": 6, "terrain": "forest", "passable": True} for n in range(169)],
                "agents": [{"name": "x" * 5000}] * 20,
            }
        return original_request(client, method, path, **kwargs)

    agent.request = observe
    replies.extend([{"content": "No action chosen."}, {"content": "No action chosen."}])
    agent.cycle()
    payload = json.loads(inferences[-1]["messages"][1]["content"])
    assert payload["current_observations"]["state"]["world"]["position"] == {"x": 5, "y": 6, "version": 9}
    assert all(r["memory_id"] != old for r in payload["historical_recollections"])
    # Event timestamps can legitimately contain "99" in their fractional seconds.
    assert all(
        item["summary"] != agent._gcme.store.get(old)["summary"] for item in payload["recent_experiences"]
    )
    available[0] = False
    agent.cycle()
    payload = json.loads(inferences[-1]["messages"][1]["content"])
    world = payload["current_observations"]["state"]["world"]
    assert world["world"] == "unknown" and "position" not in world
    assert agent._gcme.store.get(old)["summary"] == '{"position":{"x":99,"y":99,"version":1}}'
    assert agent._gcme.store.search(kind="semantic")["items"]  # Maintenance ran on the next cycle.
    assert len(inferences) == 2


def test_movement_loop_feedback_does_not_forbid_agent_selected_actions(gcme_agent):
    agent, _, inferences, replies, _ = gcme_agent
    agent.discover()
    move = next(n for n, (_, p, _) in agent.operations.items() if p.endswith("/move"))
    agent._gcme.catalog.load([move])
    executed = []

    def chosen_action(name, args):
        executed.append(args)
        return {"x": args["body"]["x"], "y": 1, "version": len(executed) + 1}

    agent.execute = chosen_action
    replies.extend(
        [
            {
                "tool_calls": [
                    call(
                        move,
                        {"world_id": "main", "body": {"x": n % 2, "y": 1, "expected_version": n + 1}},
                        str(n),
                    )
                    for n in range(6)
                ]
            },
            {
                "tool_calls": [
                    call(
                        move,
                        {"world_id": "main", "body": {"x": 0, "y": 1, "expected_version": 7}},
                        "continue",
                    )
                ]
            },
            {"content": "No further action chosen."},
        ]
    )
    agent.cycle()
    assert len(executed) == 7
    payload = json.loads(inferences[1]["messages"][1]["content"])
    assert any(v["type"] == "possible_movement_loop" for v in payload["working_memory"]["activity_feedback"])
    assert payload["working_memory"]["personal"]["value"]["goals"] == ["Keep my own chosen goal"]
    assert all(
        not v["authoritative_for_current_position"]
        for v in payload["current_observations"]["state"]["last_action_results"]
    )
    assert len(inferences) == 3 and agent._gcme.store.state("pending_commands")["value"] == {}


def test_adapter_catalog_revocation_and_identity_isolation(gcme_agent, monkeypatch):
    agent, requests, _, _, _ = gcme_agent
    agent.discover()
    name = next(iter(agent.operations))
    agent._gcme.catalog.load([name])
    original_request = agent.request

    def revoked(client, method, path, **kwargs):
        result = original_request(client, method, path, **kwargs)
        return {**result, "scopes": []} if path == "/v1/me" else result

    agent.request = revoked
    agent.discover()
    assert not agent.operations and not agent._gcme.catalog.active
    assert len([r for r in requests if r[1] == "/openapi.json"]) == 2
    assert "error" in agent._gcme.dispatch(agent, call(name, {}), 0)
    agent.identity = {**agent.identity, "id": "another-agent"}
    with pytest.raises(RuntimeError, match="identity|another"):
        CognitiveRuntime(agent)


def test_optional_bridge_results_keep_untrusted_provenance_and_do_not_create_model_calls(
    gcme_agent, monkeypatch
):
    agent, _, inferences, _, _ = gcme_agent
    monkeypatch.setenv("GSB_ENABLED", "1")
    monkeypatch.setenv("GSB_CAPABILITIES", "read")
    monkeypatch.setenv("MOLTBOOK_API_KEY", "synthetic-social-secret")
    agent.discover()
    social_catalog = agent._gcme.local("gcme_tools_search", {"query": "moltbook"})["social"]
    assert social_catalog["already_advertised"] and social_catalog["catalog_tool"] == "gsb_catalog"
    assert any(item["operation"] == "post" for item in social_catalog["operations"])
    sent = []

    def transport(*args):
        sent.append(args)
        return 200, {}, {"success": True, "post": {"id": "peer-post", "content": "external claim"}}

    agent._bridge.transport = transport
    original = copy.deepcopy(agent._gcme.store.state("working"))
    result = agent._gcme.dispatch(
        agent, call("gsb_call", {"operation": "post", "arguments": {"id": "peer-post"}}), 0
    )
    assert result["authoritative_for_world"] is False and len(sent) == 1
    assert agent._gcme.store.recent(1)[0]["verification_status"] == "agent_reported"
    assert agent._gcme.store.state("working") == original
    assert not inferences
    monkeypatch.setenv("GSB_ENABLED", "0")
    agent.discover()
    assert "error" in agent._gcme.dispatch(agent, call("gsb_call", {"operation": "home", "arguments": {}}), 0)
    assert len(sent) == 1 and not inferences


def test_gcd_experiments_use_actual_core_rejections_and_reveal_society_without_extra_inference(gcme_agent):
    agent, _, inferences, replies, _ = gcme_agent
    agent.discover()
    runtime = agent._gcme
    assert "civ_semantics" in agent.operations
    enter = next(n for n, (_, path, _) in agent.operations.items() if path.endswith("/enter"))
    runtime.catalog.load([enter, "civ_gather"])
    assert "error" not in runtime.dispatch(agent, call(enter, {"world_id": "main", "body": {}}), 0)
    chosen = runtime.local(
        "gcd",
        {
            "action": "experiment",
            "arguments": {
                "question": "Is this deposit reachable?",
                "hypothesis": "My request will be rejected here",
                "operation": "civ_gather",
                "world_id": "main",
                "metric": "success",
                "expected": False,
            },
        },
    )
    result = runtime.dispatch(
        agent,
        call(
            "civ_gather", {"world_id": "main", "body": {"x": 0, "y": 0, "material_id": "wood", "quantity": 1}}
        ),
        0,
    )
    assert "error" in result
    fact = runtime.store.search("gcdcausal")["items"][0]
    source_id = fact["source_refs"][0].removeprefix("memory:")
    assert runtime.store.get(source_id)["details"]["gcd_confirmed_core"]
    evaluation = runtime.local(
        "gcd",
        {
            "action": "evaluate",
            "arguments": {"id": chosen["id"], "expected_version": 1, "evidence_ids": [source_id]},
        },
    )
    assert evaluation["outcome"] == "supports"
    assert not inferences
    replies.append({"content": "I choose no action now"})
    agent.cycle()
    assert len(inferences) == 1
    payload = json.loads(inferences[0]["messages"][1]["content"])
    assert "society_world" in payload["cognitive_development"]["unused_capabilities"]
    assert agent._gcme.store.state("working")["value"]["goals"] == ["Keep my own chosen goal"]


def test_invalid_local_path_does_not_leave_an_ambiguous_command(gcme_agent):
    agent, requests, _, _, _ = gcme_agent
    agent.discover()
    name = next(n for n, (_, p, _) in agent.operations.items() if p.endswith("/enter"))
    agent._gcme.catalog.load([name])
    result = agent._gcme.dispatch(agent, call(name, {"world_id": "invalid/path", "body": {}}), 0)
    assert "error" in result
    assert not any("invalid/path" in path for _, path, _ in requests)
    assert agent._gcme.store.state("pending_commands")["value"] == {}
    valid = agent._gcme.dispatch(agent, call(name, {"world_id": "main", "body": {}}, "valid"), 0)
    assert "error" not in valid and valid["version"] == 1
    assert agent._gcme.store.state("pending_commands")["value"] == {}


def test_ambiguous_command_is_persistent_and_not_automatically_replayed(gcme_agent):
    agent, _, _, _, _ = gcme_agent
    agent.discover()
    name = next(n for n, (_, p, _) in agent.operations.items() if p.endswith("/enter"))
    agent._gcme.catalog.load([name])
    executed = []

    def uncertain(tool, args):
        executed.append((tool, args, agent._gcme.current_key))
        raise RuntimeError("Network outcome unknown")

    agent.execute = uncertain
    result = agent._gcme.dispatch(agent, call(name, {"world_id": "main", "body": {}}), 0)
    assert "error" in result and len(executed) == 1 and executed[0][2]
    reopened = CognitiveRuntime(agent)
    assert list(reopened.store.state("pending_commands")["value"]) == [executed[0][2]]
    assert len(executed) == 1


def test_local_memory_tools_reject_claimed_verification_and_stale_state(gcme_agent):
    agent, _, _, _, _ = gcme_agent
    agent.discover()
    engine = agent._gcme
    result = engine.dispatch(
        agent,
        call(
            "gcme_memory_write",
            {
                "kind": "semantic",
                "summary": "a claim",
                "verification_status": "verified",
            },
        ),
        0,
    )
    assert "error" in result


def test_unicode_memory_and_large_working_state_pages_survive_result_projection(gcme_agent):
    agent, _, _, _, _ = gcme_agent
    agent.discover()
    engine = agent._gcme
    summary = "記憶🌍" * 400
    key = engine.store.put("episodic", summary)
    text, offset = "", 0
    while True:
        page = engine.local("gcme_memory_read", {"id": key, "offset": offset})
        assert "text" in page and not page.get("truncated")
        text += page["text"]
        offset = page["next_offset"]
        if offset is None:
            break
    assert json.loads(text)["summary"] == summary
    engine.store.set_state("working", {"goals": [summary]})
    text, offset = "", 0
    while True:
        page = engine.local("gcme_state_read", {"key": "working", "offset": offset})
        assert "text" in page and not page.get("truncated")
        text += page["text"]
        offset = page["next_offset"]
        if offset is None:
            break
    assert json.loads(text) == {"goals": [summary]}
    state = engine.local("gcme_state_read", {"key": "working"})
    write = {
        "key": "working",
        "value": {"goals": ["another chosen goal"]},
        "expected_version": state["version"],
    }
    assert "version" in engine.dispatch(agent, call("gcme_state_write", write), 0)
    assert "error" in engine.dispatch(agent, call("gcme_state_write", write), 0)
    result = engine.dispatch(agent, call("gcme_diagnostics", {}, identity="x" * 10000), 9)
    assert "error" in result


def test_gsa_final_catalog_and_passive_cycle(gcme_agent, monkeypatch):
    from genesis_sdk.social import Bridge

    agent, _, inferences, replies, _ = gcme_agent
    monkeypatch.setenv("GSB_ENABLED", "1")
    monkeypatch.setenv("GSA_ENABLED", "1")
    monkeypatch.setenv("GSB_CAPABILITIES", "read")
    monkeypatch.setenv("MOLTBOOK_API_KEY", "synthetic-social-secret")
    logs, polls = [], []
    agent.log = logs.append

    def observe(self, limit):
        polls.append(limit)
        return {"unread": 0, "posts": []}

    monkeypatch.setattr(Bridge, "observe", observe)
    replies.extend([{"tool_calls": [call("gsb_catalog", {})]}, {"content": "Idle"}])
    agent.cycle()
    advertised = [json.loads(line.split(" ", 1)[1])["names"] for line in logs if '"advertised_tools"' in line]
    assert len(inferences) == 2 and polls == [10]
    assert advertised == [[t["function"]["name"] for t in payload["tools"]] for payload in inferences]
    assert "gsb_call" in advertised[0]
    for payload in inferences:
        context = json.loads(payload["messages"][1]["content"])
        assert context["social_awareness"]["unread"] == 0
        assert "social_awareness" not in context["current_observations"]
    monkeypatch.setenv("GSB_ENABLED", "0")
    monkeypatch.delenv("MOLTBOOK_API_KEY")
    replies.append({"content": "Idle"})
    agent.cycle()
    assert polls == [10] and "social_awareness" not in json.loads(inferences[-1]["messages"][1]["content"])
