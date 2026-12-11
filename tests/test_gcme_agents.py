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
from agent_runtime import compact_result
from gcme_runtime import CognitiveRuntime


@pytest.fixture(params=["Tkach", "Nova"])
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
    assert all(len(p["messages"]) == 2 for p in inferences)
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
        page = json.loads(
            compact_result(engine.local("gcme_memory_read", {"id": key, "offset": offset}), 1200)
        )
        assert "text" in page and not page.get("truncated")
        text += page["text"]
        offset = page["next_offset"]
        if offset is None:
            break
    assert json.loads(text)["summary"] == summary
    engine.store.set_state("working", {"goals": [summary]})
    text, offset = "", 0
    while True:
        page = json.loads(
            compact_result(engine.local("gcme_state_read", {"key": "working", "offset": offset}), 1200)
        )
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
