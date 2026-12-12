"""Local disposable-container guards and redacted diagnostics; no Docker calls on import."""

import json
import re
from pathlib import Path
from urllib.parse import quote


def diagnostic(text, secrets=()):
    value = str(text)
    variants = set()
    for secret in secrets:
        if secret:
            variants.update((secret, quote(secret, safe=""), json.dumps(secret)[1:-1]))
    for secret in sorted(variants, key=len, reverse=True):
        value = value.replace(secret, "[REDACTED]")
    value = re.sub(r"(?i)postgres(?:ql)?://[^\s'\"]+", "[REDACTED_DSN]", value)
    value = re.sub(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s'\"]*@[^\s'\"]+", "[REDACTED_URL]", value)
    value = re.sub(r"(?i)(authorization\s*[:=]\s*)[^\r\n]+", r"\1[REDACTED]", value)
    value = re.sub(r"\bgn_[A-Za-z0-9_-]+", "[REDACTED_TOKEN]", value)
    value = re.sub(r"(?i)Bearer\s+[^\s'\"]+", "Bearer [REDACTED]", value)
    value = re.sub(
        r"(?i)(password|secret|token|api[_-]?key)(\s*[:=]\s*|\s+)(['\"])[^'\"\r\n]*\3",
        r"\1=[REDACTED]",
        value,
    )
    return value[-8000:]


def check_rendered(config, project, volumes, backup_script, expected_environment=None):
    """Refuse existing resources/host access before any container is created."""
    if not re.fullmatch(r"genesis-smoke-[0-9a-f]{16}", project):
        raise ValueError("Invalid disposable project name")
    wanted = {"world": project + "-world", "backups": project + "-backups"}
    if config.get("secrets") or config.get("configs"):
        raise ValueError("External secret/config resources refused")
    if set(volumes) != set(wanted.values()) or config.get("name") != project:
        raise ValueError("Disposable project/volume binding mismatch")
    if set(config.get("volumes", {})) != set(wanted):
        raise ValueError("Unexpected volume definitions")
    for key, name in wanted.items():
        row = config["volumes"][key]
        if row.get("name") != name or row.get("external") is not True:
            raise ValueError("Rendered volumes must use only this test's explicit external names")
    for key, network in config.get("networks", {}).items():
        if network.get("external") or network.get("name") != project + "_" + key:
            raise ValueError("External/shared test network refused")
    services = config.get("services", {})
    if not {"db", "core", "gateway"} <= set(services) <= {"db", "core", "gateway", "migrate"}:
        raise ValueError("Unexpected test services")
    if expected_environment is not None:
        if set(services) != set(expected_environment):
            raise ValueError("Missing operation-profile services in frozen test configuration")
        for name, environment in expected_environment.items():
            if (services[name].get("environment") or {}) != environment:
                raise ValueError("Non-fixture service environment/database binding refused")
    expected_mounts = {"/var/lib/postgresql/data": "world", "/backups": "backups"}
    found = {}
    for name, service in services.items():
        if any(
            service.get(k)
            for k in (
                "privileged",
                "container_name",
                "network_mode",
                "pid",
                "ipc",
                "external_links",
                "volumes_from",
                "devices",
            )
        ):
            raise ValueError("Host/shared container access refused")
        for mount in service.get("volumes", []):
            if name != "db":
                raise ValueError("Unexpected service mount")
            if mount.get("type") == "volume" and expected_mounts.get(mount.get("target")) == mount.get(
                "source"
            ):
                found[mount["target"]] = mount["source"]
            elif (
                mount.get("type") == "bind"
                and mount.get("read_only")
                and mount.get("target") == "/opt/genesis/backup.sh"
                and Path(mount["source"]).resolve() == Path(backup_script).resolve()
            ):
                continue
            else:
                raise ValueError("Unexpected bind/volume mapping")
        for port in service.get("ports", []):
            if (
                name != "gateway"
                or port.get("host_ip") != "127.0.0.1"
                or port.get("target") != 8080
                or str(port.get("published", "")) not in ("", "0")
            ):
                raise ValueError("Non-loopback or persistent test port refused")
    if found != expected_mounts:
        raise ValueError("Missing isolated DB/backup mappings")
    return True


def owned_volume(name, project, created, inspect):
    """Cleanup can remove only volumes created by this invocation and still labelled ours."""
    return (
        re.fullmatch(r"genesis-smoke-[0-9a-f]{16}", project) is not None
        and name in created
        and name in {project + "-world", project + "-backups"}
        and inspect.get("Name") == name
        and (inspect.get("Labels") or {}).get("genesis.disposable") == project
    )
