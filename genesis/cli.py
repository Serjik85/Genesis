"""Local operator bootstrap: no public admin enrollment or default password."""

import argparse
import json

from genesis.config import Settings
from genesis.db import Database, audit, locked_policy
from genesis.security import issue


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["create-admin"])
    parser.parse_args()
    with Database(Settings.from_env().database_url).transaction() as conn:
        locked_policy(conn)
        result = issue(conn, "admin", scopes=["operator"])
        audit(
            conn, "local-bootstrap", "administrator.create", result["credential_id"], None, {"role": "admin"}
        )
    print(json.dumps(result))  # Intentional one-time secret delivery to the local operator.


if __name__ == "__main__":
    main()
