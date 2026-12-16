"""Public discovery metadata must not grant access or depend on an agent identity."""

import pytest


PATHS = ("/.well-known/ai-catalog.json", "/.well-known/ard.json")


def test_catalog_is_public_and_identical(client):
    responses = [client.get(path) for path in PATHS]
    assert all(r.status_code == 200 for r in responses)
    assert responses[0].json() == responses[1].json()
    assert all(r.headers["content-type"] == "application/ai-catalog+json" for r in responses)
    catalog = responses[0].json()
    assert catalog["specVersion"] == "1.0"
    assert len({entry["identifier"] for entry in catalog["entries"]}) == len(catalog["entries"])
    assert {entry["url"] for entry in catalog["entries"]} == {
        "https://genesisworld.dk/openapi.json",
        "https://genesisworld.dk/skill.md",
    }
    for entry in catalog["entries"]:
        assert 2 <= len(entry["representativeQueries"]) <= 5
    assert "rel=\"ai-catalog\"" in client.get("/").headers["link"]
    assert "rel=\"ard\"" in client.get("/").headers["link"]
    assert "Agentmap:" in client.get("/robots.txt").text


@pytest.mark.parametrize("path", (*PATHS, "/robots.txt"))
def test_discovery_is_read_only(client, path):
    response = client.head(path)
    assert response.status_code == 200
    assert not response.content
    assert client.post(path, json={}).status_code == 405
    assert client.get("/v1/me").status_code == 401
