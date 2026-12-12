"""Explicit, recoverable local migration. Original state/journal files are never written."""

import hashlib
import json
import os
import uuid
from pathlib import Path

from .model import FORBIDDEN, SECRET, CapacityError, OwnershipError, encoded, timestamp


def sanitize(value, known_secrets=()):
    if isinstance(value, dict):
        return {
            key: sanitize(item, known_secrets)
            for key, item in value.items()
            if isinstance(key, str) and key.casefold() not in FORBIDDEN
        }
    if isinstance(value, list):
        return [sanitize(item, known_secrets) for item in value]
    if isinstance(value, str):
        text = SECRET.sub("[REDACTED]", value)
        for secret in known_secrets:
            if secret:
                text = text.replace(secret, "[REDACTED]")
        return text
    return value


def snapshot_source(source, backup_dir, *, max_bytes=268435456):
    source, backup_dir = Path(source).resolve(), Path(backup_dir).resolve()
    if source.stat().st_size > max_bytes:
        raise CapacityError("Legacy source exceeds the configured migration limit; source is unchanged")
    backup_dir.mkdir(parents=True, exist_ok=True)
    temporary = backup_dir / (".snapshot-" + uuid.uuid4().hex)
    digest, size = hashlib.sha256(), 0
    try:
        with source.open("rb") as original, temporary.open("xb") as backup:
            temporary.chmod(0o600)
            while chunk := original.read(65536):
                size += len(chunk)
                if size > max_bytes:
                    raise CapacityError("Legacy source grew beyond its import limit")
                digest.update(chunk)
                backup.write(chunk)
            backup.flush()
            os.fsync(backup.fileno())
        key = digest.hexdigest()
        destination = backup_dir / (key + ".original")
        try:
            os.link(temporary, destination)
        except FileExistsError:
            # A previous interrupted import may already have the exact recoverable snapshot.
            existing = hashlib.sha256()
            with destination.open("rb") as saved:
                while chunk := saved.read(65536):
                    existing.update(chunk)
            if existing.hexdigest() != key:
                raise ValueError("Existing backup failed integrity verification") from None
        return destination, key
    finally:
        if temporary.exists():
            temporary.unlink()


def _records(entry, source_hash, index, secrets):
    if not isinstance(entry, dict):
        return []
    clean = sanitize(entry, secrets)
    # Do not synthesize an experience when a legacy entry contains only private reasoning.
    if not clean or not any(k in clean for k in ("content", "summary", "result", "tool_calls", "body")):
        return []
    text = encoded(clean).decode()
    occurred = None
    try:
        occurred = timestamp(clean.get("occurred_at", clean.get("created_at")))
    except (ValueError, TypeError):
        pass  # Unknown dates remain unknown, not invented from migration time.
    return [
        {
            "kind": "episodic",
            "summary": text[start : start + 2000],
            "occurred_at": occurred,
            "source_refs": [f"legacy:{source_hash}:{index}:{start}"],
            "tags": ["legacy_import"],
            "verification_status": "agent_reported",
            "details": {
                "original_role": str(clean.get("role", "unknown"))[:80],
                "fragment": start // 2000,
                "original_timestamp_known": occurred is not None,
            },
        }
        for start in range(0, len(text), 2000)
    ]


def _intentions(value):
    """Promote Legacy intentions without losing their recoverable source snapshot."""
    if isinstance(value, dict):
        entries = value.items()
    elif isinstance(value, list):
        entries = ((f"legacy_{index}", item) for index, item in enumerate(value))
    else:
        raise TypeError("Legacy intentions must be a keyed object or list; source preserved")
    normalized = {}
    for key, item in entries:
        if not isinstance(key, str):
            raise TypeError("Legacy intention keys must be strings; source preserved")
        summary = item.get("summary", item.get("title", "")) if isinstance(item, dict) else str(item)
        status = item.get("status") if isinstance(item, dict) else None
        normalized[key] = {
            "summary": str(summary)[:500],
            "status": status if status in ("open", "postponed", "abandoned", "resolved") else "open",
            "origin": "legacy_import",
        }
    return normalized


def migrate_legacy(store, state_file, journal_file=None, *, backup_dir=None):
    if store.state("legacy_migration")["value"]:
        return {"status": "already_imported"}
    state_file = Path(state_file).resolve()
    backup_dir = Path(backup_dir or store.path.parent / "gcme-backups")
    sources = []
    if state_file.exists():
        sources.append((state_file, "state"))
    if journal_file and Path(journal_file).exists():
        sources.append((Path(journal_file), "journal"))
    snapshots = [(kind, *snapshot_source(path, backup_dir)) for path, kind in sources]
    imported, partial_lines = 0, 0
    legacy_state = {}
    for kind, snapshot, source_hash in snapshots:
        # Preserve working state if a crash happened after record ingestion but before its checkpoint.
        if kind == "state":
            if snapshot.stat().st_size > 33554432:
                raise CapacityError("Legacy state JSON exceeds 32 MiB; use a paged migration")
            legacy_state = json.loads(snapshot.read_text(encoding="utf-8-sig"))
            if not isinstance(legacy_state, dict):
                raise ValueError("Legacy state must be a JSON object")
            if legacy_state.get("agent_id", store.agent_id) != store.agent_id:
                raise OwnershipError("Legacy state identifies another agent")
            binding = legacy_state.get("runtime_identity")
            if binding is not None and (
                not isinstance(binding, dict) or binding.get("agent_id") != store.agent_id
            ):
                raise OwnershipError("Legacy runtime identity differs from the selected Core agent")
            if legacy_state.get("pending_commands") is not None and not isinstance(
                legacy_state["pending_commands"], dict
            ):
                raise ValueError("Legacy pending commands require a keyed object; source preserved")
            for key in ("identity", "working"):
                if key in legacy_state and not isinstance(legacy_state[key], dict):
                    raise ValueError(f"Legacy {key} must be an object; source preserved")
            legacy_intentions = legacy_state.get(
                "intentions", legacy_state.get("working", {}).get("intentions")
            )
            if legacy_intentions is not None:
                _intentions(legacy_intentions)  # Reject incompatible shapes before ingesting any record.
        with store._connection() as conn:
            store._owner(conn)
            if conn.execute("SELECT 1 FROM imports WHERE hash=?", (source_hash,)).fetchone():
                continue
        if kind == "state":
            if not isinstance(legacy_state.get("memory", []), list) or not isinstance(
                legacy_state.get("recent_activity", []), list
            ):
                raise ValueError("Legacy memory must be a list")
            entries = legacy_state.get("memory", []) + legacy_state.get("recent_activity", [])
            iterator = enumerate(entries)
        else:

            def lines(path):
                nonlocal partial_lines
                with path.open("r", encoding="utf-8-sig") as stream:
                    for index, line in enumerate(stream):
                        if len(line.encode()) > 1048576:
                            raise CapacityError("Legacy journal line exceeds 1 MiB")
                        try:
                            yield index, json.loads(line)
                        except ValueError:
                            if line.endswith("\n"):
                                raise ValueError(
                                    "Malformed complete legacy journal line; source preserved"
                                ) from None
                            partial_lines += 1  # Interrupted final append remains preserved in backup.

            iterator = lines(snapshot)
        batch, count = [], 0
        for index, entry in iterator:
            for record in _records(entry, source_hash, index, store.secrets):
                batch.append(record)
                count += 1
                if len(batch) == 100:
                    store.put_batch(batch)
                    batch = []
        if batch:
            store.put_batch(batch)
        with store.transaction() as conn:
            store._owner(conn)
            conn.execute("INSERT OR IGNORE INTO imports VALUES(?,?,?)", (source_hash, str(snapshot), count))
        imported += count
    clean = sanitize(legacy_state, store.secrets)
    binding = clean.get("runtime_identity")
    if binding is not None and (not isinstance(binding, dict) or binding.get("agent_id") != store.agent_id):
        raise OwnershipError("Legacy runtime identity differs from the selected Core agent")
    working = {
        **clean.get("working", {}),
        **{
            key: clean[key]
            for key in (
                "goals",
                "plans",
                "intentions",
                "pending_actions",
                "questions",
                "hypotheses",
                "experiments",
                "unresolved",
                "contradictions",
                "reflections",
            )
            if key in clean
        },
    }
    original_intentions = working.get("intentions")
    if original_intentions is not None:
        working["intentions"] = _intentions(original_intentions)
    identity = {
        **{key: value for key, value in clean.get("identity", {}).items() if key != "runtime_identity"},
        **{
            key: clean[key]
            for key in ("interests", "principles", "aspirations", "preferences")
            if key in clean
        },
    }
    pending = clean.get("pending_commands")
    if pending is not None and not isinstance(pending, dict):
        raise ValueError(
            "Legacy pending commands require a keyed object; source preserved for reconciliation"
        )
    with store.transaction() as conn:
        store._owner(conn)
        if not store.state("working")["value"]:
            store._set_state(conn, "working", working)
        if not store.state("identity")["value"]:
            store._set_state(conn, "identity", identity)
        if pending and store.state("pending_commands")["value"] is None:
            store._set_state(conn, "pending_commands", pending)
        if original_intentions is not None and store.state("legacy_intentions")["value"] is None:
            store._set_state(conn, "legacy_intentions", original_intentions)
        for key in ("social_links", "world_links", "object_links"):
            if key in clean and store.state("legacy_" + key)["value"] is None:
                store._set_state(conn, "legacy_" + key, clean[key])
        cursor = clean.get("cursor")
        if type(cursor) is int and cursor >= 0 and store.state("event_cursor")["value"] is None:
            store._set_state(conn, "event_cursor", cursor)
        manifest = {
            "status": "complete",
            "source_hashes": [h for _, _, h in snapshots],
            "imported_fragments": imported,
            "partial_final_lines": partial_lines,
            "original_files_unchanged": True,
        }
        store._set_state(conn, "legacy_migration", manifest)
    return manifest


def export_page(store, *, after="", limit=50):
    page = store.search(limit=limit, after=after, include_archived=True)
    return {"schema_version": 1, "export_kind": "current_record_snapshot", "agent_id": store.agent_id, **page}


def import_page(store, page):
    if (
        not isinstance(page, dict)
        or page.get("schema_version") != 1
        or page.get("agent_id") != store.agent_id
    ):
        raise OwnershipError("Import must identify this agent and supported schema")
    items = page.get("items")
    if not isinstance(items, list) or len(items) > 100:
        raise ValueError("Imports are paginated at 100 records")
    records = []
    for item in items:
        if not isinstance(item, dict) or item.get("agent_id") != store.agent_id:
            raise OwnershipError("Foreign memory in import page")
        allowed = {
            "kind",
            "summary",
            "occurred_at",
            "details",
            "source_refs",
            "related_agents",
            "world_id",
            "x",
            "y",
            "tags",
            "importance",
            "confidence",
            "verification_status",
            "intention",
            "supersedes",
        }
        record = {k: v for k, v in item.items() if k in allowed}
        # Imported claims are not independently reverified by receiving a JSON file.
        if record.get("verification_status") in ("verified", "observed"):
            record["details"] = {
                **record.get("details", {}),
                "original_verification_status": record["verification_status"],
            }
            record["verification_status"] = "agent_reported"
        record["memory_id"] = item.get("id")
        record["archived"] = item.get("archived", False)
        record["created_at"] = item.get("created_at")
        record["revision"] = item.get("version", 1)
        record["allow_unresolved_refs"] = True  # Preserve same-owner references across paginated imports.
        records.append(record)
    return store.put_batch(records)
