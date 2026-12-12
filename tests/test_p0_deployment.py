"""Targeted P0 regressions. Real PG backup/restore; Docker guards use hostile fixtures."""

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from psycopg import sql

from tools.container_checks import check_rendered, diagnostic, owned_volume
from tools.production_inspect import collect, project_report
from tools.rollout_check import connection, snapshot, verify

PROJECT = "genesis-smoke-" + "a" * 16
VOLUMES = [PROJECT + "-world", PROJECT + "-backups"]
SCRIPT = Path("deploy/coolify/backup.sh").resolve()


def rendered():
    return {
        "name": PROJECT,
        "volumes": {
            "world": {"external": True, "name": VOLUMES[0]},
            "backups": {"external": True, "name": VOLUMES[1]},
        },
        "networks": {
            "default": {"name": PROJECT + "_default"},
            "backend": {"name": PROJECT + "_backend", "internal": True},
        },
        "services": {
            "core": {},
            "gateway": {"ports": [{"host_ip": "127.0.0.1", "target": 8080, "published": ""}]},
            "db": {
                "volumes": [
                    {"type": "volume", "source": "world", "target": "/var/lib/postgresql/data"},
                    {"type": "volume", "source": "backups", "target": "/backups"},
                    {
                        "type": "bind",
                        "source": str(SCRIPT),
                        "target": "/opt/genesis/backup.sh",
                        "read_only": True,
                    },
                ]
            },
        },
    }


@pytest.mark.parametrize(
    "attack",
    ["production_volume", "shared_network", "host_network", "docker_socket", "public_port", "missing_mount"],
)
def test_rendered_guards_refuse_production_or_host_resources(attack):
    config = rendered()
    assert check_rendered(config, PROJECT, VOLUMES, SCRIPT)
    if attack == "production_volume":
        config["volumes"]["world"]["name"] = "genesis_world_data"
    elif attack == "shared_network":
        config["networks"]["default"] = {"name": "coolify", "external": True}
    elif attack == "host_network":
        config["services"]["core"]["network_mode"] = "host"
    elif attack == "docker_socket":
        config["services"]["db"]["volumes"].append(
            {
                "type": "bind",
                "source": "/var/run/docker.sock",
                "target": "/var/run/docker.sock",
                "read_only": True,
            }
        )
    elif attack == "public_port":
        config["services"]["gateway"]["ports"][0]["host_ip"] = "0.0.0.0"
    else:
        config["services"]["db"]["volumes"].pop(0)
    with pytest.raises(ValueError):
        check_rendered(config, PROJECT, VOLUMES, SCRIPT)


def test_validation_failure_never_starts_or_cleans_any_containers(monkeypatch):
    from tools import coolify_smoke

    calls = []

    def run(command, **kwargs):
        calls.append(command)
        output = "unix:///var/run/docker.sock"
        if "config" in command:
            config = rendered()
            project = command[command.index("--project-name") + 1]
            config["name"] = project
            config["volumes"]["world"]["name"] = "genesis_world_data"
            output = json.dumps(config)
        return subprocess.CompletedProcess(command, 0, output, "")

    monkeypatch.setattr(coolify_smoke.subprocess, "run", run)
    monkeypatch.setattr(sys, "argv", ["smoke"])
    with pytest.raises(ValueError):
        coolify_smoke.main()
    assert not any(token in call for call in calls for token in ("create", "up", "down", "rm", "build"))


def test_cleanup_refuses_production_preexisting_and_relabelled_volumes():
    row = {"Name": VOLUMES[0], "Labels": {"genesis.disposable": PROJECT}}
    assert owned_volume(VOLUMES[0], PROJECT, set(VOLUMES), row)
    assert not owned_volume(
        "genesis_world_data",
        PROJECT,
        {"genesis_world_data"},
        {"Name": "genesis_world_data", "Labels": row["Labels"]},
    )
    assert not owned_volume(VOLUMES[0], PROJECT, set(), row)
    row["Labels"] = {"genesis.disposable": "another-project"}
    assert not owned_volume(VOLUMES[0], PROJECT, set(VOLUMES), row)


def test_rendered_environment_refuses_nonfixture_database_or_shared_secrets():
    config = rendered()
    expected = {name: {} for name in config["services"]}
    assert check_rendered(config, PROJECT, VOLUMES, SCRIPT, expected)
    config["services"]["core"]["environment"] = {
        "GENESIS_DATABASE_URL": "postgresql://private@production/live"
    }
    with pytest.raises(ValueError, match="Non-fixture"):
        check_rendered(config, PROJECT, VOLUMES, SCRIPT, expected)
    config = rendered()
    config["secrets"] = {"shared": {"file": "/private/operator.env"}}
    with pytest.raises(ValueError, match="secret/config"):
        check_rendered(config, PROJECT, VOLUMES, SCRIPT)


def test_error_diagnostics_keep_real_cause_but_remove_credentials():
    secret = "synthetic-password?+quoted"
    text = (
        "nginx: [emerg] cannot create directory /tmp/proxy\nexternal volume absent\npostgresql://user:otherpass@db/world\nAuthorization: Bearer private-token\ngn_syntheticcredential\nPASSWORD '"
        + secret
        + "'\n"
        + json.dumps(secret)
    )
    safe = diagnostic(text, [secret])
    assert "cannot create directory /tmp/proxy" in safe and "external volume absent" in safe
    assert all(
        value not in safe for value in (secret, "otherpass", "private-token", "gn_syntheticcredential")
    )


def test_readonly_inventory_omits_secret_values_commands_and_unsafe_labels():
    image = "sha256:" + "b" * 64
    c = {
        "Id": "ab16" * 16,
        "Image": image,
        "Config": {
            "Env": [
                "GENESIS_DATABASE_URL=postgresql://private:fixture-password@db/genesis_live",
                "LLM_API_KEY=fixture-llm-secret",
                "PATH=/bin",
                "PG_MAJOR=16",
                "SERVICE_FQDN_GATEWAY=api.genesisworld.dk",
            ],
            "Cmd": ["never-print-command-secret"],
            "Labels": {
                "com.docker.compose.project": "operator-project",
                "com.docker.compose.service": "core",
                "traefik.http.routers.app.rule": "Host(`api.genesisworld.dk`) && PathPrefix(`/v1`) && Header(`Authorization`, `Bearer label-secret`)",
                "traefik.http.middlewares.auth.basicauth.users": "private:credential-hash",
            },
        },
        "NetworkSettings": {
            "Networks": {"shared": {}, "backend": {}},
            "Ports": {"8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "18000"}]},
        },
        "Mounts": [
            {
                "Type": "volume",
                "Name": "genesis_world_data",
                "Destination": "/var/lib/postgresql/data",
                "RW": True,
            }
        ],
    }
    images = {
        image: {
            "Id": image,
            "Config": {
                "Labels": {
                    "org.opencontainers.image.revision": "d" * 40,
                    "org.opencontainers.image.source": "https://user:source-secret@example.invalid/private",
                }
            },
        }
    }
    nets = {"backend": {"Internal": True, "Driver": "bridge"}}
    report = project_report([c], images, nets)
    text = json.dumps(report)
    for secret in (
        "fixture-password",
        "fixture-llm-secret",
        "label-secret",
        "credential-hash",
        "never-print-command-secret",
        "source-secret",
    ):
        assert secret not in text
    assert report["services"][0]["environment_names"] == [
        "GENESIS_DATABASE_URL",
        "LLM_API_KEY",
        "PATH",
        "PG_MAJOR",
        "SERVICE_FQDN_GATEWAY",
    ]
    assert report["services"][0]["container_id"] == c["Id"]
    assert "api.genesisworld.dk" in text and "genesis_world_data" in text
    calls = []

    def run(command):
        calls.append(command)
        if command[1] == "ps":
            return c["Id"]
        if command[1] == "inspect":
            return json.dumps([c])
        if command[1] == "image":
            return json.dumps([images[image]])
        return json.dumps([{"Name": "backend", **nets["backend"]}, {"Name": "shared", "Internal": False}])

    assert collect("operator-project", run)["services"]
    assert all(call[1] in ("ps", "inspect", "image", "network") for call in calls)
    assert not any(
        token in call for call in calls for token in ("exec", "logs", "history", "run", "up", "rm")
    )
    assert c["Config"]["Env"][0].endswith("genesis_live")  # fixture/source not mutated


def backup_env(db_url, directory):
    values = psycopg.conninfo.conninfo_to_dict(db_url)
    env = dict(os.environ)
    for key, name in (("host", "PGHOST"), ("port", "PGPORT"), ("user", "PGUSER"), ("password", "PGPASSWORD")):
        env[name] = values.get(key, "")
    env.update(
        POSTGRES_USER=values["user"],
        POSTGRES_DB="postgres",
        GENESIS_BACKUP_DATABASE=values["dbname"],
        GENESIS_BACKUP_EXPECTED_DATABASE=values["dbname"],
        GENESIS_BACKUP_DIRECTORY=directory.as_posix(),
        GENESIS_BACKUP_HOST=values["host"],
        GENESIS_BACKUP_PORT=values["port"],
        PGDATABASE="postgres",
        PGSERVICE="never_use_injected_service",
    )
    return env


def run_backup(env):
    bash = (
        str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe")
        if os.name == "nt"
        else shutil.which("sh")
    )
    result = subprocess.run(
        [bash, SCRIPT.as_posix()], env=env, capture_output=True, text=True, timeout=60, check=False
    )
    return result


@pytest.mark.parametrize("failure", ["unset", "wrong_expected", "missing_database", "connection_string"])
def test_backup_refuses_implicit_fallback_before_dump(client, db_url, tmp_path, failure):
    env = backup_env(db_url, tmp_path)
    if failure == "unset":
        env.pop("GENESIS_BACKUP_DATABASE")
    elif failure == "wrong_expected":
        env["GENESIS_BACKUP_EXPECTED_DATABASE"] = "wrong_target"
    elif failure == "missing_database":
        env["GENESIS_BACKUP_DATABASE"] = env["GENESIS_BACKUP_EXPECTED_DATABASE"] = (
            "missing_" + secrets.token_hex(8)
        )
    else:
        env["GENESIS_BACKUP_DATABASE"] = env["GENESIS_BACKUP_EXPECTED_DATABASE"] = (
            "postgresql://user:never-disclose-this@db/other"
        )
    result = run_backup(env)
    assert result.returncode != 0 and not list(tmp_path.iterdir())
    assert "never-disclose-this" not in result.stderr


def test_explicit_nondefault_backup_preserves_entire_world_on_native_restore(
    client, population, db_url, tmp_path
):
    from conftest import auth
    from test_society import building, org

    for agent in population[1]:
        assert (
            client.post(
                "/v1/civilization/worlds/main/enter", headers=auth(agent, "p0-enter"), json={}
            ).status_code
            == 200
        )
    building(client, db_url, population[1][0])
    org(client, population[1][0])
    with connection(db_url) as conn:
        before = snapshot(conn)
        assert before["tables"]["civ_structures"]["rows"] and before["tables"]["civ_inventory"]["rows"]
    env = backup_env(db_url, tmp_path)
    result = run_backup(env)
    assert result.returncode == 0, "Backup script failed on disposable PG16"
    dumps = list(tmp_path.glob("*.dump"))
    assert len(dumps) == 1 and not list(tmp_path.glob("*.partial"))
    saved = dumps[0]
    assert (
        Path(str(saved) + ".sha256").read_text().split()[0] == hashlib.sha256(saved.read_bytes()).hexdigest()
    )
    target = "genesis_restore_" + secrets.token_hex(8)
    parsed = urlsplit(db_url)
    restore_url = urlunsplit((parsed.scheme, parsed.netloc, "/" + target, parsed.query, ""))
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(target)))
    try:
        env.pop("PGSERVICE", None)
        restored = subprocess.run(
            [
                shutil.which("pg_restore"),
                "--exit-on-error",
                "--single-transaction",
                "--no-owner",
                "--no-acl",
                "--dbname",
                target,
                str(saved),
            ],
            env=env,
            capture_output=True,
            check=False,
        )
        assert restored.returncode == 0, "Isolated native restore failed"
        with connection(restore_url) as conn:
            assert verify(conn, before)["preserved"]
    finally:
        with psycopg.connect(db_url, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(target)))
