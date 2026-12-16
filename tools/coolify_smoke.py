"""Disposable Compose/NGINX/PG16 rehearsal. Never uses operator settings or existing volumes.

Requires a local Docker Engine and Compose v2; builds the gateway, uses genesis:test
from CI (or --core-image), and removes only its own random project/volumes/image.
"""

import argparse
import concurrent.futures
import http.client
import json
import os
import secrets
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from tools.container_checks import check_rendered, diagnostic, owned_volume
from tools.production_inspect import collect

ROOT = Path(__file__).resolve().parents[1]


def request(base, path, token=None, body=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    data = None if body is None else json.dumps(body).encode()
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base + path, data=data, headers=headers)
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=30) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, error.read(), dict(error.headers)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-image", default="genesis:test")
    args = parser.parse_args()
    project = "genesis-smoke-" + secrets.token_hex(8)
    volumes = [project + "-world", project + "-backups"]
    env = dict(os.environ)
    migration_password, runtime_password = secrets.token_hex(24), secrets.token_hex(24)
    env.update(
        GENESIS_CORE_IMAGE=args.core_image,
        GENESIS_GATEWAY_IMAGE=project + ":gateway",
        GENESIS_NGINX_IMAGE="nginx:stable-alpine",
        GENESIS_POSTGRES_IMAGE="postgres:16",
        GENESIS_DB_BOOTSTRAP_PASSWORD=secrets.token_hex(24),
        GENESIS_DATABASE_URL=f"postgresql://genesis_runtime:{runtime_password}@db:5432/genesis_live",
        GENESIS_MIGRATION_DATABASE_URL=f"postgresql://genesis_migrator:{migration_password}@db:5432/genesis_live",
        GENESIS_BACKUP_DATABASE="genesis_live",
        GENESIS_BACKUP_EXPECTED_DATABASE="genesis_live",
        GENESIS_PG_VOLUME=volumes[0],
        GENESIS_BACKUP_VOLUME=volumes[1],
    )

    private = [v for v in env.values() if len(v) >= 4] + [runtime_password, migration_password]

    def run(command, data=None, required=True):
        result = subprocess.run(
            command, input=data, text=True, capture_output=True, env=env, timeout=240, check=False
        )
        if required and result.returncode:
            details = diagnostic(result.stderr + "\n" + result.stdout, private)
            raise RuntimeError(f"Docker operation failed (exit {result.returncode}):\n{details}")
        return result.stdout.strip()

    selected_context = env.get("DOCKER_CONTEXT")
    inspect_context = ["docker", "context", "inspect"]
    if selected_context:
        inspect_context.append(selected_context)
    inspect_context.extend(["--format", "{{.Endpoints.docker.Host}}"])
    endpoint = run(inspect_context) if selected_context else env.get("DOCKER_HOST") or run(inspect_context)
    if not endpoint.startswith(("unix://", "npipe://")):
        raise RuntimeError("Use a disposable local Docker engine; remote/TCP contexts are refused")
    # Pin every command, including cleanup, to exactly the checked local endpoint.
    env.pop("DOCKER_CONTEXT", None)
    env["DOCKER_HOST"] = endpoint

    with tempfile.TemporaryDirectory(prefix=project) as folder:
        override = Path(folder) / "ports.json"
        override.write_text(
            json.dumps(
                {
                    "services": {"gateway": {"ports": ["127.0.0.1::8080"]}},
                    "volumes": {
                        "world": {"external": True, "name": volumes[0]},
                        "backups": {"external": True, "name": volumes[1]},
                    },
                }
            )
        )
        empty_env = Path(folder) / "empty.env"
        empty_env.write_text("")
        compose = [
            "docker",
            "compose",
            "--env-file",
            str(empty_env),
            "--project-name",
            project,
            "--project-directory",
            str(ROOT / "deploy/coolify"),
            "-f",
            str(ROOT / "deploy/coolify/compose.yaml"),
            "-f",
            str(override),
        ]

        def dc(*command, data=None, required=True):
            return run([*compose, *command], data, required)

        def psql(text):
            return dc(
                "exec",
                "-T",
                "db",
                "psql",
                "-X",
                "-v",
                "ON_ERROR_STOP=on",
                "-v",
                "runtime_role=genesis_runtime",
                "-v",
                "migration_role=genesis_migrator",
                "-U",
                "genesis_bootstrap",
                "-d",
                "genesis_live",
                data=text,
            )

        validated, touched = False, False
        created = set()
        try:
            rendered = json.loads(dc("--profile", "operations", "config", "--format", "json"))
            expected_environment = {
                "gateway": {},
                "core": {"GENESIS_DATABASE_URL": env["GENESIS_DATABASE_URL"]},
                "migrate": {"GENESIS_DATABASE_URL": env["GENESIS_MIGRATION_DATABASE_URL"]},
                "db": {
                    "POSTGRES_DB": "genesis",
                    "POSTGRES_USER": "genesis_bootstrap",
                    "POSTGRES_PASSWORD": env["GENESIS_DB_BOOTSTRAP_PASSWORD"],
                    "POSTGRES_INITDB_ARGS": "--auth-host=scram-sha-256",
                    "GENESIS_BACKUP_DATABASE": "genesis_live",
                    "GENESIS_BACKUP_EXPECTED_DATABASE": "genesis_live",
                },
            }
            check_rendered(
                rendered, project, volumes, ROOT / "deploy/coolify/backup.sh", expected_environment
            )
            frozen = Path(folder) / "validated.json"
            frozen.write_text(json.dumps(rendered))
            frozen.chmod(0o600)
            # Subsequent operations never re-read a changed source or operator env_file.
            compose = compose[: compose.index("-f")] + ["-f", str(frozen)]
            validated = True
            for name in volumes:
                existing = run(["docker", "volume", "inspect", name], required=False)
                if existing and existing.strip() != "[]":
                    raise RuntimeError("Disposable volume already exists; refusing to adopt it")
                run(["docker", "volume", "create", "--label", "genesis.disposable=" + project, name])
                created.add(name)
                inspected = json.loads(run(["docker", "volume", "inspect", name]))
                if len(inspected) != 1 or not owned_volume(name, project, created, inspected[0]):
                    raise RuntimeError("Disposable volume ownership mismatch before container start")
            dc("build", "gateway")
            touched = True
            dc("run", "--rm", "--no-deps", "gateway", "-t")
            dc("up", "-d", "--no-build", "db")
            for attempt in range(60):
                ident = dc("ps", "-q", "db")
                state = run(["docker", "inspect", "--format", "{{.State.Health.Status}}", ident])
                if state == "healthy":
                    break
                if attempt == 59:
                    raise RuntimeError("Disposable PostgreSQL did not become ready")
                time.sleep(1)
            dc("exec", "-T", "db", "createdb", "-U", "genesis_bootstrap", "genesis_live")
            psql((ROOT / "deploy/coolify/create-roles.sql").read_text())
            psql(
                f"ALTER ROLE genesis_migrator PASSWORD '{migration_password}'; ALTER ROLE genesis_runtime PASSWORD '{runtime_password}';"
            )
            dc("run", "--rm", "--no-deps", "migrate")
            psql((ROOT / "deploy/coolify/runtime-grants.sql").read_text())
            dc("up", "-d", "--no-build", "core", "gateway")
            inventory = collect(project, run)
            assert {s["service"] for s in inventory["services"]} >= {"db", "core", "gateway"}
            assert runtime_password not in json.dumps(inventory)
            address = dc("port", "gateway", "8080")
            assert address.startswith("127.0.0.1:")
            base = "http://" + address
            for attempt in range(60):
                try:
                    if request(base, "/health/ready")[0] == 200:
                        break
                except OSError:
                    pass
                if attempt == 59:
                    raise RuntimeError("Disposable gateway did not become ready")
                time.sleep(1)
            dc("exec", "-T", "core", "python", "-m", "tools.public_release_check")
            for path in (
                "/",
                "/map",
                "/explore",
                "/docs",
                "/openapi.json",
                "/static/map.js",
                "/static/observatory.js",
                "/static/activity_report.js",
                "/v1/public/world",
                "/v1/public/civilization/worlds",
                "/v1/capabilities",
            ):
                assert request(base, path)[0] == 200, path
            for path in (
                "/admin",
                "/admin/api/state",
                "/portal",
                "/connect",
                "/static/admin.js",
                "/static/portal.js",
                "/static/portal.css",
                "/static/activity_reportXjs",
                "/static/activity_report.js.bak",
                "/v1/owner/observatory/report",
                "/v1/owner/register",
                "/v1/onboarding",
                "/v1/runs",
            ):
                assert request(base, path)[0] == 404, path
                assert request(base, path, body={})[0] == 404, path
            for path in ("/.well-known/ai-catalog.json", "/.well-known/ard.json"):
                status, body, _ = request(base, path)
                assert status == 200 and json.loads(body)["specVersion"] == "1.0"
                assert request(base, path, body={})[0] == 405
            assert request(base, "/robots.txt")[0] == 200
            assert request(base, "/robots.txt", body={})[0] == 405
            assert request(base, "/.well-known/unknown.json")[0] == 404
            assert request(base, "/static/activity_report.js", body={})[0] == 405
            for path in (
                "/admin%2fapi/state",
                "/v1/../admin",
                "/v1//owner/register",
                "/%61dmin",
                "/v1/owner;extra/register",
            ):
                assert request(base, path)[0] == 400, path
            assert request(base, "/v1/me")[0] == 401
            assert request(base, "/v1/public/world", body={})[0] == 405
            # React frontend production smoke test.
            import re

            status, body, _ = request(base, "/")
            assert status == 200
            html = body.decode("utf-8") if isinstance(body, bytes) else body

            assert 'id="root"' in html
            assert request(base, "/legacy")[0] == 200
            assert request(base, "/ui/favicon.svg")[0] == 200

            assets = re.findall(r'(?:src|href)="(/ui/assets/[^"]+)"', html)
            assert any(asset.endswith(".js") for asset in assets)
            assert any(asset.endswith(".css") for asset in assets)

            for asset in assets:
                assert request(base, asset)[0] == 200, asset

            assert request(base, "/ui/index.html")[0] == 404
            assert request(base, "/ui/favicon.svg", body={})[0] == 405

            # Seed an EXISTING synthetic agent privately, without opening registration.
            seed = """import json
from genesis.db import Database,locked_policy
from genesis.config import Settings,SCOPES
from genesis.security import identifier,issue
with Database(Settings.from_env().database_url).transaction() as c:
    locked_policy(c)
    owner,agent=identifier(),identifier()
    c.execute("INSERT INTO owners(id,name,status) VALUES(%s,'Synthetic owner','active')",(owner,))
    c.execute("INSERT INTO agents(id,owner_id,name,status,public) VALUES(%s,%s,'Synthetic agent','active',true)",(agent,owner))
    for kind,key in [('owner',owner),('agent',agent)]:
        c.execute('INSERT INTO usage(kind,subject) VALUES(%s,%s)',(kind,key))
    token=issue(c,'agent',owner,agent,sorted(SCOPES))['token']
print(json.dumps({'id':agent,'token':token}))
"""
            fixture = json.loads(dc("exec", "-T", "core", "python", "-", data=seed))
            private.append(fixture["token"])
            status, body, _ = request(base, "/v1/me", fixture["token"])
            assert status == 200 and json.loads(body)["id"] == fixture["id"]
            assert request(base, "/v1/heartbeat", fixture["token"], {})[0] == 200
            status, body, _ = request(base, "/v1/nonexistent", fixture["token"])
            assert status == 404 and json.loads(body)["error"]["code"] != "gateway_rejected"
            client = http.client.HTTPConnection(address, timeout=10)
            try:
                client.putrequest("POST", "/v1/heartbeat")
                client.putheader("Authorization", "Bearer " + fixture["token"])
                client.putheader("Content-Length", str(2 * 1024 * 1024 + 1))
                client.endheaders()
                assert client.getresponse().status == 413
            finally:
                client.close()
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
                statuses = list(pool.map(lambda _: request(base, "/v1/me", "gn_" + "x" * 43)[0], range(80)))
            assert 429 in statuses and set(statuses) <= {401, 429}
            # No more API writers: backup and verify a NEW native restored database.
            dc(
                "exec",
                "-T",
                "core",
                "python",
                "-m",
                "tools.rollout_check",
                "snapshot",
                "--file",
                "/tmp/checkpoint.json",
            )
            dc("exec", "-T", "db", "sh", "/opt/genesis/backup.sh")
            dc(
                "exec",
                "-T",
                "db",
                "sh",
                "-c",
                'set -eu; createdb -U genesis_bootstrap -O genesis_migrator restored_fixture; for dump in /backups/*.dump; do sha256sum -c "$dump.sha256"; pg_restore -U genesis_bootstrap --role=genesis_migrator --exit-on-error --single-transaction --no-owner --no-acl -d restored_fixture "$dump"; done',
            )
            # Restored ACLs are intentionally omitted; audit using the migration role.
            verify = """import json,os
from tools.rollout_check import connection,verify
url='postgresql://genesis_migrator:'+os.environ['SMOKE_MIGRATION_PASSWORD']+'@db:5432/restored_fixture'
with connection(url) as c:
    assert verify(c,json.load(open('/tmp/checkpoint.json')))['preserved']
"""
            # Synthetic secret is delivered as stdin code, never printed or taken from operator config.
            verify = (
                "import os\nos.environ['SMOKE_MIGRATION_PASSWORD']="
                + repr(migration_password)
                + "\n"
                + verify
            )
            dc("exec", "-T", "core", "python", "-", data=verify)
            print(
                "PASS: isolated Coolify Compose, nginx routes/auth/limits, restricted Core, PG16 backup/restore"
            )
        finally:
            if validated and touched:
                dc("down", required=False)
            for name in created:
                rows = json.loads(run(["docker", "volume", "inspect", name], required=False) or "[]")
                if len(rows) == 1 and owned_volume(name, project, created, rows[0]):
                    run(["docker", "volume", "rm", name], required=False)
            if validated and touched:
                run(["docker", "image", "rm", project + ":gateway"], required=False)


if __name__ == "__main__":
    main()
