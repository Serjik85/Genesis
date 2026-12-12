"""Build a Tkach-only source bundle; offline preflight and consistent private backup.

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
from contextlib import closing
from pathlib import Path

HELPERS = ("agent_runtime.py", "agent_tools.py", "gcme_runtime.py", "agent_session.py")
FILES = ("tkach.py", "pyproject.toml", "uv.lock")
PRIVATE = (".env", "state.json", "activity.jsonl")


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


def build(repo, output):
    if output.exists():
        raise FileExistsError("Release directory must be new")
    output.mkdir(parents=True)
    runtime = output / "_runtime"
    runtime.mkdir()
    for name in FILES:
        shutil.copy2(repo / "Genesis-Agents" / "Tkach" / name, output / name)
    for name in HELPERS:
        shutil.copy2(repo / "Genesis-Agents" / name, runtime / name)
    sdk = repo / "sdk" / "src" / "genesis_sdk"
    for source in sdk.rglob("*.py"):
        target = runtime / "genesis_sdk" / source.relative_to(sdk)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    shutil.copy2(Path(__file__), output / "maintenance.py")
    hashes = {p.relative_to(output).as_posix(): digest(p) for p in sorted(output.rglob("*")) if p.is_file()}
    (output / "manifest.json").write_text(json.dumps({"files": hashes}, indent=2) + "\n", encoding="utf-8")
    return {"release_files": len(hashes), "private_data_included": False}


def check(release, app=None, baseline=None, journal=None):
    if baseline and not app:
        raise ValueError("A baseline comparison requires --app")
    if sys.version_info[:2] < (3, 13):
        raise RuntimeError("Run preflight with Python 3.13 or newer")
    manifest = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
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
        with closing(readonly(app / "memory.sqlite3")) as conn:
            actual = memory_fingerprint(conn)
        if baseline:
            saved = json.loads((baseline / "backup.json").read_text(encoding="utf-8"))
            if actual != saved["memory"]:
                raise ValueError("Memory identity/content differs from the stopped-agent backup")
            for name, expected in saved["private_files"].items():
                if digest(app / name) != expected:
                    raise ValueError("Private state/config differs from backup")
            verify_journal(app, saved, journal)
    return {
        "python": sys.version.split()[0],
        "sqlite": sqlite3.sqlite_version,
        "release_checksums": "ok",
        "imports": "ok",
        "memory": "unchanged" if baseline else "not_compared",
    }


def backup(app, output, journal=None):
    if output.exists() or output.resolve().is_relative_to(app.resolve()):
        raise ValueError("Use a new private backup directory outside the agent directory")
    output.mkdir(parents=True, mode=0o700)
    source = app / "memory.sqlite3"
    with closing(readonly(source)) as conn, closing(sqlite3.connect(output / "memory.sqlite3")) as target:
        # Connection.backup includes committed WAL data; never copy only the main file.
        conn.backup(target)
    with closing(readonly(output / "memory.sqlite3")) as conn:
        identity = memory_fingerprint(conn)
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
    private_files = {}
    for name in (*FILES, *PRIVATE):
        path = app / name
        if path.is_file():
            shutil.copy2(path, output / name)
            if name in PRIVATE:
                private_files[name] = digest(path)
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
                "memory": identity,
                "private_files": private_files,
                "old_runtime": old_runtime,
                "old_runtime_kind": runtime_kind,
                "journal": journal_hash,
                "journal_path": str(journal_path.resolve()),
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
    verify = sub.add_parser("check")
    verify.add_argument("--release", type=Path, required=True)
    verify.add_argument("--app", type=Path)
    verify.add_argument("--baseline", type=Path)
    verify.add_argument(
        "--journal", type=Path, help="Explicit custom/shared runtime journal; all writers must be stopped"
    )
    save = sub.add_parser("backup")
    save.add_argument("--app", type=Path, required=True)
    save.add_argument("--output", type=Path, required=True)
    save.add_argument(
        "--journal", type=Path, help="Explicit custom/shared runtime journal; never inferred from .env"
    )
    args = parser.parse_args()
    if args.command == "build":
        result = build(args.repo, args.output)
    elif args.command == "check":
        result = check(args.release, args.app, args.baseline, args.journal)
    else:
        result = backup(args.app, args.output, args.journal)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
