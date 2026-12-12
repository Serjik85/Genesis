"""Offline adoption of a stopped agent's standalone Moltbook journal; no network calls."""

import argparse
import json
import os
import sys
from pathlib import Path

RUNTIME = Path(__file__).resolve().parent / "_runtime"
if RUNTIME.is_dir():
    sys.path.insert(0, str(RUNTIME))

from genesis_sdk.social.migration import migrate_social_journal, plan_social_journal


def credential(path):
    if path:
        value = json.loads(Path(path).read_text(encoding="utf-8-sig"))["agent"]["api_key"]
    else:
        value = os.environ.get("MOLTBOOK_API_KEY")
    if not isinstance(value, str) or not value:
        raise ValueError("Existing private Moltbook credential required")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "apply"))
    parser.add_argument(
        "--source", required=True, type=Path, help="Stopped journal or consistent private backup"
    )
    parser.add_argument(
        "--target", required=True, type=Path, help="Common runtime journal; never GCME memory"
    )
    parser.add_argument("--agent-id", required=True)
    parser.add_argument("--owner-id", required=True)
    parser.add_argument(
        "--registration-file", type=Path, help="Existing private registration JSON; key is never printed"
    )
    parser.add_argument("--expected-source-sha256", help="Hash returned by an earlier read-only plan")
    parser.add_argument("--target-backup", type=Path, help="New private backup of the pre-merge target")
    args = parser.parse_args()
    key = credential(args.registration_file)
    if args.command == "plan":
        result = plan_social_journal(args.source, args.target, args.agent_id, args.owner_id, key)
    else:
        if not args.expected_source_sha256 or not args.target_backup:
            parser.error("apply requires --expected-source-sha256 and --target-backup")
        result = migrate_social_journal(
            args.source,
            args.target,
            args.agent_id,
            args.owner_id,
            key,
            expected_sha256=args.expected_source_sha256,
            target_backup=args.target_backup,
        )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
