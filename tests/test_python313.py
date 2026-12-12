"""Guard the release baseline against accidentally introducing newer syntax."""

import ast
import os
from pathlib import Path


def test_core_migrations_sdk_and_existing_agents_parse_as_python313():
    root = Path(__file__).resolve().parents[1]
    checked = 0
    for package in ("genesis", "migrations", "sdk/src", "Genesis-Agents"):
        for folder, directories, files in os.walk(root / package):
            directories[:] = [
                name for name in directories if not name.startswith(".") and name != "__pycache__"
            ]
            for name in files:
                if name.endswith(".py"):
                    path = Path(folder) / name
                    ast.parse(
                        path.read_text(encoding="utf-8-sig"), filename=str(path), feature_version=(3, 13)
                    )
                    checked += 1
    assert checked > 30
