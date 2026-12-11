import pytest

from tkach import ALLOWED, Agent


def test_admin_excluded():
    assert not any('admin' in p or 'runs' in p for p in ALLOWED)


def test_unknown_tool_denied():
    agent = Agent.__new__(Agent)
    agent.operations = {}
    with pytest.raises(ValueError):
        agent.execute('shell', {'command': 'whoami'})


def test_path_escape_denied():
    agent = Agent.__new__(Agent)
    agent.operations = {'read': ('GET', '/v1/objects/{key}', {
        'parameters': [{'name': 'key', 'in': 'path'}]})}
    with pytest.raises(ValueError):
        agent.execute('read', {'key': '../admin'})


def test_secret_redaction():
    agent = Agent.__new__(Agent)
    agent.secrets = ['secret-token']
    assert 'secret-token' not in agent.clean({'data': 'secret-token'})
