"""Read-only Docker inventory for ONE explicit Compose project. No exec/logs/config changes.

Standalone Python 3 standard library only. Output is still private operational metadata.
No raw labels, environment values, command arguments, image history or file contents.
"""

import argparse
import ipaddress
import json
import re
import subprocess
from urllib.parse import urlsplit

NAME = re.compile(r"^[A-Za-z0-9_.-]{1,160}$")
ENV = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
SHA = re.compile(r"^(sha256:)?[0-9a-f]{7,64}$")


def project_report(containers, images, networks):
    report, secrets = [], set()
    benign = {
        "PATH",
        "HOME",
        "HOSTNAME",
        "LANG",
        "TZ",
        "PGDATA",
        "PG_MAJOR",
        "PG_VERSION",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "GENESIS_PG_VOLUME",
        "GENESIS_BACKUP_VOLUME",
        "GENESIS_BACKUP_DATABASE",
        "GENESIS_BACKUP_EXPECTED_DATABASE",
    }
    for container in containers:
        for item in container.get("Config", {}).get("Env") or []:
            key, sep, value = item.partition("=")
            if key.startswith(("SERVICE_FQDN_", "SERVICE_URL_", "COOLIFY_FQDN", "COOLIFY_URL")):
                try:
                    public = urlsplit(value if "://" in value else "https://" + value)
                    if public.hostname and not (
                        public.username or public.password or public.query or public.fragment
                    ):
                        continue
                except ValueError:
                    pass
            if sep and key not in benign and value:
                secrets.add(value)
                try:
                    password = urlsplit(value).password
                    if password:
                        secrets.add(password)
                except ValueError:
                    pass
    for c in containers:
        config, state = c.get("Config") or {}, c.get("NetworkSettings") or {}
        labels = config.get("Labels") or {}
        service = labels.get("com.docker.compose.service", "unknown")
        image_id = c.get("Image", "")
        image = images.get(image_id, {})
        image_labels = (image.get("Config") or {}).get("Labels") or {}
        revision = image_labels.get("org.opencontainers.image.revision") or labels.get(
            "org.opencontainers.image.revision"
        )
        routes = []
        for key, rule in labels.items():
            if re.fullmatch(r"traefik\.http\.routers\.[A-Za-z0-9_-]+\.rule", key):
                hosts = re.findall(r"Host\(`([a-zA-Z0-9.-]+)`\)", rule)
                paths = re.findall(r"(?:Path|PathPrefix)\(`(/[A-Za-z0-9_./*-]*)`\)", rule)
                routes.append({"hosts": hosts, "paths": paths, "other_conditions_omitted": True})
            elif re.fullmatch(r"caddy(?:_[0-9]+)?", key):
                hosts = []
                for token in rule.split():
                    try:
                        parsed = urlsplit(token if "://" in token else "https://" + token)
                        if parsed.hostname and re.fullmatch(r"[A-Za-z0-9.-]+", parsed.hostname):
                            hosts.append(parsed.hostname)
                    except ValueError:
                        continue
                routes.append({"hosts": hosts, "paths": [], "other_conditions_omitted": True})
        ports = []
        for target, mappings in (state.get("Ports") or {}).items():
            if not re.fullmatch(r"[0-9]{1,5}/(?:tcp|udp)", target):
                continue
            for binding in mappings or []:
                try:
                    host_ip = str(ipaddress.ip_address(binding["HostIp"]))
                    port = int(binding["HostPort"])
                except (KeyError, ValueError):
                    continue
                if 1 <= port <= 65535:
                    ports.append({"target": target, "host_ip": host_ip, "host_port": port})
        mounts = []
        for mount in c.get("Mounts") or []:
            if mount.get("Type") in {"volume", "bind", "tmpfs"}:
                mounts.append({k: mount.get(k) for k in ("Type", "Name", "Source", "Destination", "RW")})
        attached = []
        for name in state.get("Networks") or {}:
            if NAME.fullmatch(name):
                network = networks.get(name, {})
                attached.append(
                    {"name": name, "internal": network.get("Internal"), "driver": network.get("Driver")}
                )
        report.append(
            {
                "service": service if NAME.fullmatch(service) else "invalid_name_omitted",
                "container_id": c.get("Id", "") if SHA.fullmatch(c.get("Id", "")) else None,
                "image_id": image_id if SHA.fullmatch(image_id) else None,
                "revision": revision if isinstance(revision, str) and SHA.fullmatch(revision) else None,
                "environment_names": sorted(
                    {
                        v.partition("=")[0]
                        for v in config.get("Env") or []
                        if ENV.fullmatch(v.partition("=")[0])
                    }
                ),
                "networks": attached,
                "published_ports": ports,
                "public_route_labels": routes,
                "mounts": mounts,
            }
        )

    # Defence against a credential echoed into an otherwise permitted path/route label.
    def clean(item):
        if isinstance(item, str):
            if any(item == secret or len(secret) >= 4 and secret in item for secret in secrets):
                return "[REDACTED]"
            return item
        if isinstance(item, list):
            return [clean(v) for v in item]
        if isinstance(item, dict):
            return {k: clean(v) for k, v in item.items()}
        return item

    return clean(
        {
            "services": report,
            "limitations": "Docker metadata only; does not prove firewall, Cloudflare policy, effective secrets or image-layer contents",
        }
    )


def collect(project, run):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,127}", project):
        raise ValueError("An explicit valid Compose project is required")
    ids = run(
        ["docker", "ps", "--all", "--quiet", "--filter", "label=com.docker.compose.project=" + project]
    ).split()
    if not ids:
        return {"services": [], "project_found": False}
    if not all(re.fullmatch(r"[0-9a-f]{12,64}", item) for item in ids):
        raise ValueError("Invalid Docker identifiers")
    containers = json.loads(run(["docker", "inspect", *ids]))
    if any(
        (c.get("Config", {}).get("Labels") or {}).get("com.docker.compose.project") != project
        for c in containers
    ):
        raise ValueError("Unexpected project binding")
    image_ids = sorted({c["Image"] for c in containers})
    if not all(re.fullmatch(r"sha256:[0-9a-f]{64}", v) for v in image_ids):
        raise ValueError("Invalid image identifiers")
    images = {v["Id"]: v for v in json.loads(run(["docker", "image", "inspect", *image_ids]))}
    names = sorted(
        {name for c in containers for name in (c.get("NetworkSettings", {}).get("Networks") or {})}
    )
    if not all(NAME.fullmatch(v) for v in names):
        raise ValueError("Invalid network identifiers")
    networks = (
        {v["Name"]: v for v in json.loads(run(["docker", "network", "inspect", *names]))} if names else {}
    )
    return project_report(containers, images, networks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project", required=True, help="Exact Coolify Compose project name; no autodiscovery"
    )
    args = parser.parse_args()

    def run(command):
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
        if result.returncode:
            raise RuntimeError("Read-only Docker inspection failed; check private daemon access")
        return result.stdout

    try:
        print(json.dumps(collect(args.project, run), indent=2, ensure_ascii=False))
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
        parser.exit(1, "Read-only inventory failed; no Docker values or stderr disclosed\n")


if __name__ == "__main__":
    main()
