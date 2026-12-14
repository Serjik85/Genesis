"""D integration: synthetic Core, fake model transport and private temporary state."""

import importlib.util
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from conftest import auth
from genesis_sdk.runtime import Journal, UncertainAction

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Genesis-Agents"))
from agent_session import (
    CycleDeferred,
    begin_cycle,
    budget_readiness,
    completion,
    endpoint,
    guarded_core_write,
    prepare,
    reserve_wire,
    social_call,
    social_tools,
)


@pytest.fixture(params=["Tkach", "Nova"])
def d_agent(request, tmp_path, monkeypatch):
    name = request.param
    stub = types.ModuleType("dotenv")
    stub.load_dotenv = lambda *a, **k: None
    monkeypatch.setitem(sys.modules, "dotenv", stub)
    path = Path(__file__).resolve().parents[1] / "Genesis-Agents" / name / (name.lower() + ".py")
    spec = importlib.util.spec_from_file_location(name + "_d", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    agent = module.Agent.__new__(module.Agent)
    agent.file = tmp_path / "state.json"
    agent.name, agent.secrets = name, ["fixture-core-secret", "fixture-llm-secret"]
    agent.state = {
        "cursor": 1,
        "memory": [{"role": "assistant", "content": "original memory"}],
        "goals": ["original intention"],
    }
    agent.identity = {"id": "test-agent", "owner_id": "test-owner", "status": "active", "scopes": []}
    agent.genesis, agent.llm, agent.provider = object(), object(), "nvidia"
    agent.max_retries = 2
    agent.log = lambda *args: None
    agent.tools = []
    agent.save()
    begin_cycle(agent)
    prepare(agent)
    return agent, module


@pytest.mark.parametrize(
    "value",
    [
        "http://remote.example/v1",
        "https://key@provider.example",
        "https://provider.example?key=x",
        "file:///private",
        "https://provider.example/#fragment",
    ],
)
def test_secret_bearing_or_insecure_provider_addresses_are_rejected(value):
    with pytest.raises(ValueError):
        endpoint(value)
    assert endpoint("https://provider.example/v1/") == "https://provider.example/v1"


def test_model_retries_are_charged_and_bounded_before_each_actual_wire_attempt(d_agent, monkeypatch):
    agent, _ = d_agent
    monkeypatch.setenv("MAX_MODEL_REQUESTS", "2")
    monkeypatch.setenv("TOKEN_BUDGET", "10000")
    sent = []

    def failed(request):
        sent.append(request)
        raise httpx.ConnectError("synthetic failure")

    with httpx.Client(transport=httpx.MockTransport(failed)) as client:
        agent.llm = client
        monkeypatch.setattr("time.sleep", lambda *a: None)
        with pytest.raises(CycleDeferred):
            agent.request(
                client,
                "POST",
                "https://provider.example/chat/completions",
                json={"messages": [], "max_tokens": 30},
            )
    assert len(sent) == 2
    assert agent._wire_counts["model"] == 2
    assert agent._wire_counts["tokens"] > 60
    # Daily reservations survive process/retry boundaries.
    with agent._journal.transaction() as conn:
        assert (
            conn.execute(
                "SELECT value FROM counters WHERE subject='agent:test-agent' AND kind='model:requests'"
            ).fetchone()[0]
            == 2
        )


def test_empty_successful_core_response_is_json_null(d_agent):
    agent, _ = d_agent
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(204))) as client:
        agent.genesis = client
        assert agent.request(client, "GET", "https://core.example/empty") is None


def test_token_limit_prevents_network_work_without_changing_original_memory(d_agent, monkeypatch):
    agent, _ = d_agent
    original = json.loads(agent.file.read_text())
    monkeypatch.setenv("TOKEN_BUDGET", "10")
    with pytest.raises(CycleDeferred):
        reserve_wire(agent, agent.llm, {"json": {"messages": ["large context"], "max_tokens": 20}})
    assert json.loads(agent.file.read_text()) == original


def test_request_and_token_daily_reservations_are_atomic(d_agent, monkeypatch):
    agent, _ = d_agent
    monkeypatch.setenv("DAILY_MODEL_TOKENS_AGENT", "1")
    from genesis_sdk.runtime import LocalLimit

    with pytest.raises(LocalLimit):
        reserve_wire(agent, agent.llm, {"json": {"messages": [], "max_tokens": 30}})
    with agent._journal.transaction() as conn:
        assert conn.execute("SELECT count(*) FROM counters WHERE kind='model:requests'").fetchone()[0] == 0
    assert agent._wire_counts["model"] == 0


def test_budget_check_is_offline_and_reports_default_24h_shortfall(d_agent, monkeypatch, capsys):
    _, module = d_agent
    monkeypatch.setattr("sys.argv", ["agent", "--budget-check"])
    monkeypatch.setattr(module, "Agent", lambda: pytest.fail("Offline check must not instantiate a client"))
    module.main()
    value = json.loads(capsys.readouterr().out)
    assert value["cycles_per_day"] == 720 and not value["supports_24h_upper_bound"]
    assert value["automatic_limit_increase"] is False
    for kind, needed in (("MODEL_REQUESTS", 2880), ("CORE_REQUESTS", 72000), ("MODEL_TOKENS", 46080000)):
        for scope in ("AGENT", "OWNER", "GLOBAL"):
            monkeypatch.setenv("DAILY_" + kind + "_" + scope, str(needed))
    assert budget_readiness()["supports_24h_upper_bound"]


def test_legacy_unknown_command_is_saved_before_dispatch_and_never_automatically_replayed(d_agent):
    agent, module = d_agent
    keys = []

    def ambiguous(key):
        saved = json.loads(agent.file.read_text())
        assert saved["pending_commands"][key]["arguments"] == {"body": {"name": "chosen creation"}}
        keys.append(key)
        raise module.APIError("GENESIS", 503)

    with pytest.raises(module.APIError):
        guarded_core_write(agent, "create", {"body": {"name": "chosen creation"}}, ambiguous)
    assert len(agent._journal.pending("genesis")) == 1
    agent._journal = Journal(agent._journal.path, "test-agent", "test-owner")
    with pytest.raises(UncertainAction):
        guarded_core_write(agent, "different", {}, ambiguous)
    assert len(keys) == 1 and agent.state["goals"] == ["original intention"]


def test_known_rejection_clears_pending_without_modifying_memory(d_agent):
    agent, module = d_agent

    def rejected(key):
        raise module.APIError("GENESIS", 422)

    with pytest.raises(module.APIError):
        guarded_core_write(agent, "invalid", {}, rejected)
    assert not agent._journal.pending("genesis") and agent.state["pending_commands"] == {}
    assert agent.state["memory"] == [{"role": "assistant", "content": "original memory"}]


def test_legitimate_repeated_core_commands_are_not_social_spam(d_agent):
    agent, _ = d_agent
    keys = []

    def confirmed(key):
        keys.append(key)
        return {"success": True}

    for _ in range(2):
        guarded_core_write(agent, "chosen_transfer", {"quantity": 1}, confirmed)
    assert len(set(keys)) == 2 and not agent._journal.pending("genesis")


def test_local_preflight_refusal_does_not_leave_an_unknown_mutation(d_agent):
    agent, _ = d_agent

    def before_transport(key):
        raise CycleDeferred("No request sent")

    with pytest.raises(CycleDeferred):
        guarded_core_write(agent, "command", {}, before_transport)
    assert agent.state["pending_commands"] == {} and not agent._journal.pending("genesis")


def test_opt_in_and_revocation_require_no_network_or_model_request(d_agent, monkeypatch):
    agent, _ = d_agent
    assert social_tools(agent) == []
    monkeypatch.setenv("GSB_ENABLED", "1")
    monkeypatch.setenv("MOLTBOOK_API_KEY", "fixture-social-key")
    prepare(agent)
    assert len(social_tools(agent)) == 2
    assert "fixture-social-key" in agent.secrets
    result = social_call(agent, "gsb_catalog", {})
    assert result["direct_messages"]["status"] == "unavailable"
    assert "publish" not in result["operations"]
    monkeypatch.setenv("GSB_ENABLED", "0")
    prepare(agent)
    assert not social_tools(agent)
    with pytest.raises(ValueError):
        social_call(agent, "gsb_call", {"operation": "home", "arguments": {}})


def test_owner_identity_cannot_silently_change_for_an_existing_journal(d_agent):
    agent, _ = d_agent
    agent.identity["owner_id"] = "different-owner"
    with pytest.raises(RuntimeError):
        prepare(agent)


def test_restart_refuses_a_foreign_identity_before_reusing_private_state(d_agent):
    agent, _ = d_agent
    saved = agent.file.read_bytes()
    agent._journal = None
    agent.identity["id"] = "foreign-agent"
    with pytest.raises(RuntimeError, match="Persisted client identity"):
        prepare(agent)
    assert agent.file.read_bytes() == saved


@pytest.mark.parametrize(
    "value",
    [{}, {"choices": []}, {"choices": [{"message": "bad"}]}, {"choices": [{"message": {"content": 7}}]}],
)
def test_malformed_provider_envelope_defers_without_dispatch(value):
    with pytest.raises(CycleDeferred):
        completion(value)


def test_structured_provider_content_preserves_tool_ids_and_ignores_reasoning():
    message = completion(
        {
            "choices": [
                {
                    "message": {
                        "content": [{"type": "text", "text": "First "}, {"type": "text", "text": "second"}],
                        "reasoning_content": "private provider reasoning",
                        "tool_calls": [
                            {
                                "id": "call-a",
                                "type": "function",
                                "function": {"name": "one", "arguments": "{}"},
                            },
                            {
                                "id": "call-b",
                                "type": "function",
                                "function": {"name": "two", "arguments": "{}"},
                            },
                        ],
                    }
                }
            ]
        }
    )
    assert message["content"] == "First second"
    assert [call["id"] for call in message["tool_calls"]] == ["call-a", "call-b"]


def test_mixed_mistral_chunks_keep_tool_calls_without_persisting_thoughts():
    result = completion(
        {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "content": [
                            {"type": "think", "text": "hidden"},
                            {"type": "text", "text": "Inspecting evidence"},
                        ],
                        "tool_calls": [
                            {
                                "id": "mistral-call",
                                "type": "function",
                                "function": {"name": "probe", "arguments": "{}"},
                            }
                        ],
                    },
                }
            ]
        }
    )
    assert result["content"] == "Inspecting evidence"
    assert result["_content_omitted_types"] == ["think"]
    assert result["tool_calls"][0]["id"] == "mistral-call"
    with pytest.raises(CycleDeferred):
        completion({"choices": [{"finish_reason": "length", "message": {"content": "partial"}}]})


def test_identity_verification_is_required_before_any_model_attempt(tmp_path):
    agent = SimpleNamespace(llm=object())
    with pytest.raises(CycleDeferred):
        reserve_wire(agent, agent.llm, {})


def test_legacy_schema_cache_preserves_fresh_scope_checks(client, population, d_agent, monkeypatch):
    agent, _ = d_agent
    actor = population[1][0]
    agent._journal = None
    # This fixture now adopts the synthetic Core actor for the first time.
    agent.state.pop("runtime_identity")
    seen = []

    def request(_, method, path, **kwargs):
        seen.append(path)
        return client.request(method, path, headers=auth(actor), **kwargs).json()

    agent.request = request
    monkeypatch.setenv("GENESIS_MEMORY_ENGINE", "legacy")
    agent.discover()
    agent.discover()
    assert seen.count("/openapi.json") == 1
    assert seen.count("/v1/me") == 2
    assert seen.count("/v1/capabilities") == 2
    assert agent.operations


def test_social_telemetry_distinguishes_pending_failed_and_confirmed(d_agent, monkeypatch):
    agent, _ = d_agent
    monkeypatch.setenv("GSB_ENABLED", "1")
    monkeypatch.setenv("GSB_CAPABILITIES", "read,publish,comment")
    monkeypatch.setenv("MOLTBOOK_API_KEY", "fixture-social-key")
    prepare(agent)
    events = []
    monkeypatch.setattr(
        "agent_session.record_observatory", lambda _, kind, **meta: events.append((kind, meta))
    )
    responses = iter(
        [
            (200, {}, {"your_account": {}}),
            (403, {}, {}),
            (201, {}, {"post": {"id": "p", "verification_status": "pending"}}),
            (201, {}, {"comment": {"id": "c"}}),
        ]
    )
    agent._bridge.transport = lambda *args: next(responses)

    def invoke(operation, **args):
        social_call(agent, "gsb_call", {"operation": operation, "arguments": args})

    invoke("home")
    with pytest.raises(RuntimeError):
        invoke("feed")
    invoke("publish", submolt_name="general", title="test", content="synthetic text")
    invoke("comment", id="p", content="synthetic comment")
    assert [kind for kind, _ in events] == [
        "social_feed_read",
        "social_operation_failed",
        "social_publication_attempt",
        "social_verification_pending",
        "social_publication_attempt",
        "social_comment_published",
    ]
    assert events[1][1]["success"] is False and "synthetic" not in str(events)
