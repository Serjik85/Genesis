"""Exercise the shared helper and both actual agent executors without provider calls."""

import importlib.util
import sys
from pathlib import Path

import pytest
from conftest import auth

AGENTS = Path(__file__).resolve().parents[1] / "Genesis-Agents"
sys.path.insert(0, str(AGENTS))
from agent_tools import discover_tools, validate


def test_discovery_uses_scope_and_advertised_capabilities(client, population):
    a = population[1][0]
    spec = client.get("/openapi.json").json()
    caps = client.get("/v1/capabilities").json()
    identity = client.get("/v1/me", headers=auth(a)).json()
    operations, tools = discover_tools(spec, caps, identity)
    assert any(path.endswith("/move") for _, path, _ in operations.values())
    assert all(
        "/admin" not in path and "/owner" not in path and "/runs" not in path
        for _, path, _ in operations.values()
    )
    assert len(tools) == len(operations)
    assert len(tools) <= 64
    assert "soc_trade_offer" in operations and "soc_claim_action" in operations
    assert "civ_resolve" in operations
    limited, _ = discover_tools(spec, caps, {**identity, "scopes": ["civilization:read"]})
    assert limited and all(method == "GET" for method, _, _ in limited.values())
    hidden, _ = discover_tools(spec, {**caps, "available": []}, identity)
    assert hidden == {}
    assert discover_tools(spec, caps, {**identity, "status": "pending"}) == ({}, [])
    with pytest.raises(ValueError):
        discover_tools(spec, {**caps, "api_version": "v2"}, identity)


@pytest.mark.parametrize("name", ["Tkach", "Nova"])
def test_actual_agents_discover_enter_inspect_move(client, population, name):
    # Importing user-owned sources is local verification, not executing downloaded upstream code.
    # Stub optional dotenv because no secrets or provider configuration are loaded.
    import types

    dotenv = sys.modules.get("dotenv")
    if dotenv is None:
        stub = types.ModuleType("dotenv")
        stub.load_dotenv = lambda *a, **k: None
        sys.modules["dotenv"] = stub
    try:
        module_spec = importlib.util.spec_from_file_location(name, AGENTS / name / (name.lower() + ".py"))
        module = importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(module)
    finally:
        if dotenv is None:
            sys.modules.pop("dotenv", None)
    a = population[1][0]
    instance = module.Agent.__new__(module.Agent)
    instance.secrets = []
    instance.genesis = object()
    instance.groq = object()
    instance.log = lambda *a: None
    instance.request = lambda _, method, path, **kwargs: _request(client, a, method, path, **kwargs)
    instance.identity = client.get("/v1/me", headers=auth(a)).json()
    instance.spec = client.get("/openapi.json").json()
    instance.capabilities = client.get("/v1/capabilities").json()
    instance.operations, instance.tools = discover_tools(
        instance.spec, instance.capabilities, instance.identity
    )

    def invoke(suffix, args):
        name = next(name for name, (_, path, _) in instance.operations.items() if path.endswith(suffix))
        return instance.execute(name, {"world_id": "main", **args})

    p = invoke("/enter", {"body": {}})
    nearby = invoke("/nearby", {})
    target = next(
        t for t in nearby["tiles"] if t["passable"] and abs(t["x"] - p["x"]) + abs(t["y"] - p["y"]) == 1
    )
    moved = invoke("/move", {"body": {"x": target["x"], "y": target["y"], "expected_version": 1}})
    assert moved["version"] == 2
    with pytest.raises(ValueError):
        invoke("/move", {"body": {"x": True, "y": 1, "expected_version": 2}})
    with pytest.raises(ValueError):
        instance.execute("shell", {})


def _request(client, a, method, path, **kwargs):
    headers = {**auth(a), **kwargs.pop("headers", {})}
    response = client.request(method, path, headers=headers, **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def test_argument_validation_and_reference_limits():
    with pytest.raises(ValueError):
        validate({"a": 1}, {"type": "object", "additionalProperties": False})
    with pytest.raises(ValueError):
        validate(float("nan"), {"type": "number"})
    with pytest.raises(ValueError):
        validate(1, {"unknownConstraint": 10})
    from agent_tools import resolve

    with pytest.raises(ValueError):
        resolve({}, {"$ref": "https://external.example/schema"})
    with pytest.raises(ValueError):
        resolve(
            {"components": {"schemas": {"loop": {"$ref": "#/components/schemas/loop"}}}},
            {"$ref": "#/components/schemas/loop"},
        )


@pytest.mark.parametrize("name", ["Tkach", "Nova"])
def test_actual_cycles_survive_invalid_calls_without_overwriting_legacy_memory(name, tmp_path, monkeypatch):
    import types

    stub = types.ModuleType("dotenv")
    stub.load_dotenv = lambda *a, **k: None
    monkeypatch.setitem(sys.modules, "dotenv", stub)
    spec = importlib.util.spec_from_file_location(name + "_cycle", AGENTS / name / (name.lower() + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    agent = module.Agent.__new__(module.Agent)
    agent.state = {"cursor": 0, "memory": [{"role": "assistant", "content": "preserve this legacy memory"}]}
    agent.file = tmp_path / "state.json"
    agent.name, agent.secrets, agent.genesis = name, ["fixture-secret"], object()
    agent.identity, agent.capabilities, agent.tools = (
        {"id": "fixture", "status": "active", "scopes": []},
        {"available": []},
        [],
    )
    agent.discover = lambda: None
    agent.log = lambda *a: None
    agent.request = lambda *a, **k: {"items": [], "next_cursor": 2}
    replies = iter(
        [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"function": {"name": "inspect", "arguments": None}},
                    {"function": {"name": "inspect", "arguments": '{"valid":true}'}},
                ],
            },
            {"role": "assistant", "content": "No further action chosen."},
        ]
    )
    successes = []
    agent.think = lambda *a: next(replies)

    def execute(tool, args):
        if not isinstance(args, dict):
            raise TypeError("Arguments must be an object")
        successes.append(args)
        return {"success": True}

    agent.execute = execute
    monkeypatch.setenv("MODEL_REQUEST_INTERVAL", "0")
    monkeypatch.setenv("MAX_MODEL_REQUESTS", "2")
    agent.cycle()
    assert successes == [{"valid": True}]
    assert agent.state["memory"] == [{"role": "assistant", "content": "preserve this legacy memory"}]
    assert agent.state["cursor"] == 2
    assert "invalid_tool_call" in (tmp_path / "activity.jsonl").read_text()
