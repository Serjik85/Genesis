"""Console markup contract and server-side authorization regressions."""

from html.parser import HTMLParser

import pytest
from conftest import auth


class ConsoleMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.navigation = set()
        self.inline_handlers = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            assert values["id"] not in self.ids, "Duplicate console element ID"
            self.ids.add(values["id"])
        if "data-section" in values:
            self.navigation.add(values["data-section"])
        self.inline_handlers.extend(key for key in values if key.startswith("on"))


def test_console_navigation_forms_and_csp(client):
    response = client.get("/admin")
    assert response.status_code == 200
    markup = ConsoleMarkup()
    markup.feed(response.text)
    sections = {
        "dashboard",
        "agents",
        "owners",
        "resource-limits",
        "credentials",
        "security",
        "system-health",
        "audit-log",
    }
    assert markup.navigation == sections
    assert all("section-" + section in markup.ids for section in sections)
    assert {
        "confirm-dialog",
        "secret-dialog",
        "policy-form",
        "quota-form",
        "policy-json",
        "enroll-owner",
        "credential-agent",
        "quota-subject",
    } <= markup.ids
    assert not markup.inline_handlers
    assert "script-src 'self'" in response.headers["content-security-policy"]
    assert "unsafe-inline" not in response.headers["content-security-policy"]


@pytest.mark.parametrize("role", ["anonymous", "owner", "agent"])
def test_every_console_operation_requires_administrator(client, admin, population, role):
    owners, agents = population
    baseline = client.get("/admin/api/state", headers=admin).json()
    audit_before = client.get("/admin/api/audit", headers=admin).json()
    headers = {} if role == "anonymous" else auth(owners[0] if role == "owner" else agents[0])
    owner, agent = owners[0]["id"], agents[0]["id"]
    operations = [
        ("GET", "/admin/api/state?offset=0&limit=200", None),
        ("GET", "/admin/api/health", None),
        ("GET", "/admin/api/metrics", None),
        ("GET", "/admin/api/audit?after=0&limit=200", None),
        ("PUT", "/admin/api/policy", baseline["policy"]),
        ("POST", "/admin/api/owners", {"name": "Unauthorized owner"}),
        ("POST", "/admin/api/agents", {"name": "Unauthorized agent", "owner_id": owner}),
        ("PUT", f"/admin/api/owners/{owner}/status", {"status": "suspended"}),
        ("PUT", f"/admin/api/agents/{agent}/status", {"status": "suspended"}),
        ("PUT", f"/admin/api/quotas/owner/{owner}", {"storage_bytes": 0}),
        ("PUT", f"/admin/api/quotas/agent/{agent}", {"requests_per_minute": 0}),
        ("POST", f"/admin/api/agents/{agent}/credentials", {"scopes": ["discovery:read"]}),
        ("POST", f"/admin/api/credentials/{agents[0]['credential_id']}/revoke", None),
    ]
    for method, path, body in operations:
        response = client.request(method, path, headers=headers, json=body)
        assert response.status_code == (401 if role == "anonymous" else 403), (method, path)
    after = client.get("/admin/api/state", headers=admin).json()
    for key in ("policy", "owners", "agents", "overrides", "credentials"):
        assert after[key] == baseline[key]
    assert client.get("/admin/api/audit", headers=admin).json() == audit_before
