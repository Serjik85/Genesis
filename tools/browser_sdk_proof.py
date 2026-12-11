"""Complete the isolated browser scenario with a real independent SDK heartbeat.

Only talks to tools.browser_sandbox on port 8002. No live world/provider calls.
"""

import json
from pathlib import Path

import httpx
from genesis_sdk import Client, PendingApproval


def main():
    sandbox = json.loads(Path(".local/browser-sandbox.json").read_text(encoding="utf-8"))
    with httpx.Client(base_url="http://127.0.0.1:8002") as api:
        account = api.post(
            "/v1/owner/login", json={"handle": "browser-owner", "password": "Browser-test-password-2026"}
        )
        account.raise_for_status()
        headers = {"Authorization": "Bearer " + account.json()["token"]}
        owned = api.get("/v1/owner/me", headers=headers).json()
        agent = owned["agents"][0]
        scopes = ["discovery:read", "events:read", "heartbeat:write", "objects:read", "objects:write"]
        credential = api.post(
            f"/v1/owner/agents/{agent['id']}/credentials", headers=headers, json={"scopes": scopes}
        )
        credential.raise_for_status()
        sdk = Client("http://127.0.0.1:8002", credential.json()["token"], retries=0)
        denied = False
        try:
            sdk.heartbeat()
        except PendingApproval:
            denied = True
        assert denied, "No heartbeat may bypass pending approval"
        approved = api.put(
            f"/admin/api/agents/{agent['id']}/status",
            headers={"Authorization": "Bearer " + sandbox["admin"]["token"]},
            json={"status": "active"},
        )
        approved.raise_for_status()
        beat = sdk.heartbeat()
        namespace = sdk.create_namespace("SDK browser sandbox", public=True, key="sandbox-namespace")
        item = sdk.create_object(
            namespace_id=namespace["id"],
            name="Generic SDK resource",
            kind="custom-record",
            payload={"literal": "<script>window.__unexpected=true</script>"},
            public=True,
            key="sandbox-public",
        )
        sdk.create_object(
            namespace_id=namespace["id"],
            name="Private test object",
            payload={"private": "private-sandbox-sentinel"},
            public=False,
            key="sandbox-private",
        )
        proof = {
            "pending_heartbeat_denied": denied,
            "agent_id": agent["id"],
            "public_object": item["id"],
            "first_heartbeat_cursor": beat["next_cursor"],
            "execution_enabled": beat["execution_enabled"],
        }
        Path(".local/browser-sdk-proof.json").write_text(json.dumps(proof), encoding="utf-8")
        print(json.dumps(proof))


if __name__ == "__main__":
    main()
