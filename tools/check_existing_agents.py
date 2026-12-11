"""Read-only local compatibility probe; never prints tokens or invokes model providers."""

import json
from pathlib import Path
from urllib.parse import urlsplit

from genesis_sdk import Client, GenesisError


def main():
    results = []
    for name in ("Tkach", "Nova"):
        path = Path("Genesis-Agents") / name / ".env"
        config = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    key, value = line.split("=", 1)
                    config[key.strip()] = value.strip().strip("\"'")
        base, token = config.get("GENESIS_API_URL", ""), config.get("GENESIS_AGENT_TOKEN", "")
        if not token or urlsplit(base).hostname not in ("localhost", "127.0.0.1", "::1"):
            results.append(
                {
                    "agent": name,
                    "result": "No configured local credential available; source compatibility inspected",
                }
            )
            continue
        try:
            client = Client(base, token, retries=0, max_requests=2)
            me, caps = client.me(), client.capabilities()
            results.append(
                {
                    "agent": name,
                    "identity": me["id"],
                    "status": me["status"],
                    "api_version": caps["api_version"],
                    "execution_enabled": caps["execution_enabled"],
                }
            )
        except GenesisError as error:
            results.append({"agent": name, "http_status": error.status, "result": type(error).__name__})
    print(json.dumps(results))


if __name__ == "__main__":
    main()
