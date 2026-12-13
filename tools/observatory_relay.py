"""Optional one-shot delivery of an agent-owned Observatory outbox.

Run independently of the cognitive loop. No model request, social API call,
private memory read, credential print, or automatic retry is performed.
"""

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "_runtime"
if RUNTIME.is_dir():
    sys.path.insert(0, str(RUNTIME))

from genesis_sdk.observatory import TelemetryOutbox


def endpoint(value):
    parsed = urlsplit(value)
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValueError("Observatory delivery requires HTTPS or loopback HTTP")
    if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Invalid Core endpoint")
    return value.rstrip("/")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outbox", type=Path, required=True)
    parser.add_argument("--agent-id", required=True)
    parser.add_argument("--owner-id", required=True)
    parser.add_argument("--api-url", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.outbox.is_file():
        parser.error("Existing agent-owned outbox required")
    try:
        outbox = TelemetryOutbox(args.outbox, args.agent_id, args.owner_id)
        pending = outbox.pending()
        if args.dry_run:
            print(json.dumps({"pending_preview_count": len(pending), "delivery": "not_attempted"}))
            return
        token = os.environ.get("GENESIS_AGENT_TOKEN")
        if not token:
            raise ValueError("Private agent token environment variable required")
        url = endpoint(args.api_url) + "/v1/observatory/telemetry"

        def send(payload):
            response = httpx.post(
                url,
                headers={"Authorization": "Bearer " + token},
                json=payload,
                timeout=5,
                follow_redirects=False,
            )
            if response.status_code != 202:
                raise RuntimeError("Core did not acknowledge telemetry batch")
            return response.json()

        print(json.dumps(outbox.flush(send)))
    except (OSError, ValueError, RuntimeError, httpx.HTTPError, json.JSONDecodeError):
        parser.exit(
            1, "Observatory delivery deferred; local outbox retained. Inspect private operator logs.\n"
        )


if __name__ == "__main__":
    main()
