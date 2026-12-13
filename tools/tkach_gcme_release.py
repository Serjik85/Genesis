"""Build independent Tkach/Nova/Orion bundles; offline preflight and consistent private backup.

No command starts an agent, loads .env, contacts a model/server, or deploys a release.
"""

import argparse
import ast
import hashlib
import importlib
import json
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

HELPERS = ("agent_runtime.py", "agent_tools.py", "gcme_runtime.py", "agent_session.py")
COMMON_FILES = ("pyproject.toml", "uv.lock")
PRIVATE = (".env", "state.json", "activity.jsonl")


def files_for(agent):
    if agent not in ("Tkach", "Nova", "Orion"):
        raise ValueError("Agent must be Tkach, Nova or Orion")
    files = (agent.lower() + ".py", *COMMON_FILES)
    return (*files, ".env.example") if agent == "Orion" else files


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def readonly(path):
    if not path.is_file():
        raise FileNotFoundError("Existing memory.sqlite3 is required; refusing to initialize a new memory")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, isolation_level=None)


def memory_fingerprint(conn):
    conn.execute("BEGIN")
    try:
        if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity check failed")
        if conn.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise ValueError("Unsupported GCME schema; no migration is performed")
        identity = conn.execute("SELECT value FROM meta WHERE key='agent_id'").fetchone()[0]
        hasher = hashlib.sha256()
        for line in conn.iterdump():
            hasher.update(line.encode())
            hasher.update(b"\n")
        return {"agent_id": identity, "logical_sha256": hasher.hexdigest()}
    finally:
        conn.execute("ROLLBACK")


def journal_fingerprint(path):
    with closing(readonly(path)) as conn:
        conn.execute("BEGIN")
        if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("Runtime journal integrity check failed")
        hasher = hashlib.sha256()
        for line in conn.iterdump():
            hasher.update(line.encode("utf-8"))
            hasher.update(b"\n")
        return hasher.hexdigest()


def verify_journal(app, saved, journal=None):
    source = Path(journal) if journal else Path(saved.get("journal_path") or app / "runtime.sqlite3")
    if "journal" not in saved:
        if source.exists():
            raise ValueError("Legacy baseline lacks journal evidence; take a new consistent checkpoint")
        return
    actual = journal_fingerprint(source) if source.exists() else None
    if actual != saved["journal"]:
        raise ValueError("Runtime journal presence/content differs from the stopped-agent backup")


def build(repo, output, agent="Tkach"):
    selected = files_for(agent)
    if output.exists():
        raise FileExistsError("Release directory must be new")
    output.mkdir(parents=True)
    runtime = output / "_runtime"
    runtime.mkdir()
    for name in selected:
        shutil.copy2(repo / "Genesis-Agents" / agent / name, output / name)
    for name in HELPERS:
        shutil.copy2(repo / "Genesis-Agents" / name, runtime / name)
    sdk = repo / "sdk" / "src" / "genesis_sdk"
    for source in sdk.rglob("*.py"):
        target = runtime / "genesis_sdk" / source.relative_to(sdk)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    shutil.copy2(Path(__file__), output / "maintenance.py")
    shutil.copy2(repo / "tools" / "migrate_social_journal.py", output / "migrate_social_journal.py")
    shutil.copy2(repo / "tools" / "observatory_relay.py", output / "observatory_relay.py")
    hashes = {p.relative_to(output).as_posix(): digest(p) for p in sorted(output.rglob("*")) if p.is_file()}
    sdk_hashes = {k: v for k, v in hashes.items() if k.startswith("_runtime/genesis_sdk/")}
    sdk_digest = hashlib.sha256(json.dumps(sdk_hashes, sort_keys=True).encode()).hexdigest()
    (output / "manifest.json").write_text(
        json.dumps({"agent": agent, "sdk_sha256": sdk_digest, "files": hashes}, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        "agent": agent,
        "sdk_sha256": sdk_digest,
        "release_files": len(hashes),
        "private_data_included": False,
    }


def archive(release, output):
    """Pack only verified, manifest-listed files; never include private state or bytecode."""
    if output.exists():
        raise FileExistsError("Release archive must be new")
    manifest_path = release / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files_for(manifest["agent"])
    for name, expected in manifest["files"].items():
        path = (release / name).resolve()
        if (
            not path.is_relative_to(release.resolve())
            or path.suffix == ".pyc"
            or "__pycache__" in path.parts
            or digest(path) != expected
        ):
            raise ValueError("Release contains an unexpected or modified file")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name in sorted(manifest["files"]):
            bundle.write(release / name, name)
        bundle.write(manifest_path, "manifest.json")
    return {"agent": manifest["agent"], "archive_sha256": digest(output)}


def check(
    release,
    app=None,
    baseline=None,
    journal=None,
    social_journal=None,
    registration_file=None,
    observatory_outbox=None,
):
    if baseline and not app:
        raise ValueError("A baseline comparison requires --app")
    if sys.version_info[:2] < (3, 13):
        raise RuntimeError("Run preflight with Python 3.13 or newer")
    manifest = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
    if any(p.suffix == ".pyc" or "__pycache__" in p.parts for p in release.rglob("*")):
        raise ValueError("Release contains Python bytecode")
    selected = files_for(manifest.get("agent", "Tkach"))
    if not set(selected).issubset(manifest["files"]):
        raise ValueError("Release manifest lacks the selected agent entrypoint or lockfile")
    for name, expected in manifest["files"].items():
        path = (release / name).resolve()
        if not path.is_relative_to(release.resolve()) or digest(path) != expected:
            raise ValueError("Release checksum mismatch")
        if path.suffix == ".py":
            source = path.read_text(encoding="utf-8")
            ast.parse(source, filename=name, feature_version=(3, 13))
            compile(source, name, "exec")
    for module in ("httpx", "dotenv", "ssl", "sqlite3"):
        importlib.import_module(module)
    runtime = release / "_runtime"
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(runtime))
    for module in ("agent_runtime", "agent_tools", "gcme_runtime"):
        importlib.import_module(module)
    sdk = importlib.import_module("genesis_sdk")
    if not Path(sdk.__file__).resolve().is_relative_to(runtime.resolve()):
        raise RuntimeError("An older installed SDK shadows the release SDK")
    from genesis_sdk.memory import LocalMemoryStore
    from genesis_sdk.memory.cognition import CognitiveContinuity

    with tempfile.TemporaryDirectory(prefix="tkach-preflight-") as temp:
        store = LocalMemoryStore(Path(temp) / "synthetic.sqlite3", "preflight-only")
        CognitiveContinuity(store).ensure("Synthetic")
        assert store.state("identity")["value"]["runtime_identity"]["agent_id"] == "preflight-only"
    if app:
        memory = app / "memory.sqlite3"
        if memory.exists():
            with closing(readonly(memory)) as conn:
                actual = memory_fingerprint(conn)
        elif manifest.get("agent") == "Nova" and baseline:
            actual = None  # Verified Legacy-only baseline, never initialize GCME here.
        else:
            raise FileNotFoundError("Existing GCME memory is required for this preflight")
        if baseline:
            saved = json.loads((baseline / "backup.json").read_text(encoding="utf-8"))
            if actual != saved["memory"]:
                raise ValueError("Memory identity/content differs from the stopped-agent backup")
            for name, expected in saved["private_files"].items():
                if digest(app / name) != expected:
                    raise ValueError("Private state/config differs from backup")
            verify_journal(app, saved, journal)
            if "social_journal" in saved:
                social_source = (
                    Path(social_journal)
                    if social_journal
                    else Path(saved.get("social_journal_path") or app / "social.sqlite3")
                )
                social_actual = journal_fingerprint(social_source) if social_source.exists() else None
                if social_actual != saved["social_journal"]:
                    raise ValueError("Standalone social journal differs from stopped-agent backup")
            if "observatory_outbox" in saved:
                observed = (
                    Path(observatory_outbox)
                    if observatory_outbox
                    else Path(saved.get("observatory_outbox_path") or app / "observatory.sqlite3")
                )
                actual_outbox = journal_fingerprint(observed) if observed.exists() else None
                if actual_outbox != saved["observatory_outbox"]:
                    raise ValueError("Observatory outbox differs from stopped-agent backup")
            for name, expected in saved.get("social_source_files", {}).items():
                path = (app / name).resolve()
                if not path.is_relative_to(app.resolve()) or digest(path) != expected:
                    raise ValueError("Standalone social source differs from stopped-agent backup")
            if saved.get("registration"):
                path = Path(registration_file) if registration_file else Path(saved["registration"]["source"])
                if digest(path) != saved["registration"]["sha256"]:
                    raise ValueError("Private social registration differs from stopped-agent backup")
    return {
        "python": sys.version.split()[0],
        "sqlite": sqlite3.sqlite_version,
        "release_checksums": "ok",
        "imports": "ok",
        "memory": "unchanged" if baseline else "not_compared",
    }


def backup(
    app,
    output,
    journal=None,
    agent="Tkach",
    social_journal=None,
    registration_file=None,
    observatory_outbox=None,
):
    selected = files_for(agent)
    if output.exists() or output.resolve().is_relative_to(app.resolve()):
        raise ValueError("Use a new private backup directory outside the agent directory")
    output.mkdir(parents=True, mode=0o700)
    source = app / "memory.sqlite3"
    if source.exists():
        with closing(readonly(source)) as conn, closing(sqlite3.connect(output / "memory.sqlite3")) as target:
            # Connection.backup includes committed WAL data; never copy only the main file.
            conn.backup(target)
        with closing(readonly(output / "memory.sqlite3")) as conn:
            identity = memory_fingerprint(conn)
    elif agent == "Nova" and (app / "state.json").is_file():
        identity = None  # Existing Legacy source is copied byte-for-byte below.
    else:
        raise FileNotFoundError("Existing GCME memory or Nova Legacy state.json is required")
    journal_path = Path(journal).resolve() if journal else app / "runtime.sqlite3"
    if journal_path.exists():
        with (
            closing(readonly(journal_path)) as conn,
            closing(sqlite3.connect(output / "runtime.sqlite3")) as target,
        ):
            conn.backup(target)
        with closing(readonly(output / "runtime.sqlite3")) as conn:
            if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Runtime journal backup integrity check failed")
    journal_hash = journal_fingerprint(output / "runtime.sqlite3") if journal_path.exists() else None
    social_path = Path(social_journal).resolve() if social_journal else app / "social.sqlite3"
    social_hash = None
    if social_path.exists():
        with (
            closing(readonly(social_path)) as conn,
            closing(sqlite3.connect(output / "social.sqlite3")) as target,
        ):
            conn.backup(target)
        social_hash = journal_fingerprint(output / "social.sqlite3")
    outbox_path = Path(observatory_outbox).resolve() if observatory_outbox else app / "observatory.sqlite3"
    outbox_hash = None
    if outbox_path.exists():
        with closing(readonly(outbox_path)) as conn:
            binding = conn.execute("SELECT agent_id,owner_id,version FROM meta").fetchall()
            if (
                len(binding) != 1
                or binding[0][2] != 1
                or (identity and binding[0][0] != identity["agent_id"])
            ):
                raise ValueError("Observatory outbox identity/version does not match the agent")
        with (
            closing(readonly(outbox_path)) as conn,
            closing(sqlite3.connect(output / "observatory.sqlite3")) as target,
        ):
            conn.backup(target)
        outbox_hash = journal_fingerprint(output / "observatory.sqlite3")
    registration = None
    if registration_file:
        source_registration = Path(registration_file).resolve()
        if not source_registration.is_file():
            raise FileNotFoundError("Existing private registration file required")
        shutil.copy2(source_registration, output / "moltbook-registration.json")
        registration = {"source": str(source_registration), "sha256": digest(source_registration)}
    private_files = {}
    for name in (*selected, *PRIVATE):
        path = app / name
        if path.is_file():
            shutil.copy2(path, output / name)
            if name in PRIVATE:
                private_files[name] = digest(path)
    social_source_files = {}
    standalone = app / "legacy_social.py"
    if standalone.is_file():
        if standalone.is_symlink():
            raise ValueError("Standalone social source must not be a symlink")
        shutil.copy2(standalone, output / standalone.name)
        social_source_files[standalone.name] = digest(standalone)
    social_sdk = app / "social_sdk"
    if social_sdk.is_dir():
        if social_sdk.is_symlink() or any(path.is_symlink() for path in social_sdk.rglob("*")):
            raise ValueError("Standalone social SDK must not contain symlinks")
        shutil.copytree(social_sdk, output / "social_sdk")
        social_source_files.update(
            {
                path.relative_to(app).as_posix(): digest(path)
                for path in social_sdk.rglob("*")
                if path.is_file()
            }
        )
    runtime = app / "_runtime"
    if runtime.is_symlink():
        old_runtime = str(runtime.resolve(strict=True))
        runtime_kind = "symlink"
    elif runtime.is_dir():
        shutil.copytree(runtime, output / "runtime-code")
        old_runtime, runtime_kind = None, "directory"
    elif runtime.exists():
        raise ValueError("Unsupported _runtime layout; no source files were changed")
    else:
        old_runtime, runtime_kind = None, "absent"
    if (app / "gcme-backups").is_dir():
        shutil.copytree(app / "gcme-backups", output / "gcme-backups")
    (output / "backup.json").write_text(
        json.dumps(
            {
                "agent": agent,
                "memory": identity,
                "private_files": private_files,
                "old_runtime": old_runtime,
                "old_runtime_kind": runtime_kind,
                "journal": journal_hash,
                "journal_path": str(journal_path.resolve()),
                "social_journal": social_hash,
                "social_journal_path": str(social_path.resolve()),
                "observatory_outbox": outbox_hash,
                "observatory_outbox_path": str(outbox_path.resolve()),
                "social_source_files": social_source_files,
                "registration": registration,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    for path in output.rglob("*"):
        path.chmod(0o700 if path.is_dir() else 0o600)
    return {"backup": "ok", "identity_history_intentions": "included", "secrets": "private_backup_only"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("build")
    make.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    make.add_argument("--output", type=Path, required=True)
    make.add_argument("--agent", choices=("Tkach", "Nova", "Orion"), default="Tkach")
    pack = sub.add_parser("archive")
    pack.add_argument("--release", type=Path, required=True)
    pack.add_argument("--output", type=Path, required=True)
    verify = sub.add_parser("check")
    verify.add_argument("--release", type=Path, required=True)
    verify.add_argument("--app", type=Path)
    verify.add_argument("--baseline", type=Path)
    verify.add_argument(
        "--journal", type=Path, help="Explicit custom/shared runtime journal; all writers must be stopped"
    )
    verify.add_argument("--social-journal", type=Path, help="Existing standalone Nova social journal")
    verify.add_argument("--registration-file", type=Path, help="Existing private Moltbook registration JSON")
    verify.add_argument("--observatory-outbox", type=Path, help="Explicit custom agent telemetry outbox")
    save = sub.add_parser("backup")
    save.add_argument("--app", type=Path, required=True)
    save.add_argument("--output", type=Path, required=True)
    save.add_argument("--agent", choices=("Tkach", "Nova", "Orion"), default="Tkach")
    save.add_argument(
        "--journal", type=Path, help="Explicit custom/shared runtime journal; never inferred from .env"
    )
    save.add_argument("--social-journal", type=Path, help="Existing standalone Nova social journal")
    save.add_argument("--registration-file", type=Path, help="Existing private Moltbook registration JSON")
    save.add_argument("--observatory-outbox", type=Path, help="Explicit custom agent telemetry outbox")
    args = parser.parse_args()
    if args.command == "build":
        result = build(args.repo, args.output, args.agent)
    elif args.command == "archive":
        result = archive(args.release, args.output)
    elif args.command == "check":
        result = check(
            args.release,
            args.app,
            args.baseline,
            args.journal,
            args.social_journal,
            args.registration_file,
            args.observatory_outbox,
        )
    else:
        result = backup(
            args.app,
            args.output,
            args.journal,
            args.agent,
            args.social_journal,
            args.registration_file,
            args.observatory_outbox,
        )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
