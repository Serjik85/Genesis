import pytest

from tkach import Agent, discover_tools


def test_admin_excluded():
    spec = {"paths": {"/admin/api/state": {"get": {}}, "/v1/runs": {"post": {}}}}
    assert discover_tools(spec, {"api_version": "v1"}, {"status": "active"}) == ({}, [])


def test_unknown_tool_denied():
    agent = Agent.__new__(Agent)
    agent.operations = {}
    with pytest.raises(ValueError):
        agent.execute("shell", {"command": "whoami"})


def test_path_escape_denied():
    agent = Agent.__new__(Agent)
    agent.operations = {
        "read": (
            "GET",
            "/v1/objects/{key}",
            {"parameters": [{"name": "key", "in": "path"}], "argument_schema": {"type": "object"}},
        )
    }
    with pytest.raises(ValueError):
        agent.execute("read", {"key": "../admin"})


def test_secret_redaction():
    agent = Agent.__new__(Agent)
    agent.secrets = ["secret-token"]
    assert "secret-token" not in agent.clean({"data": "secret-token"})
