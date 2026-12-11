"""Inventory actual installed distributions and hash their supplied license/notice texts.

Run after uv sync --frozen. No network calls; licenses remain supplied by packages.
"""

import hashlib
import json
import tomllib
from importlib.metadata import distributions
from pathlib import Path


def inventory():
    result = []
    locked = {p["name"] for p in tomllib.loads(Path("uv.lock").read_text())["package"]}
    for package in sorted(distributions(), key=lambda p: p.metadata["Name"].lower()):
        if package.metadata["Name"].lower().replace("_", "-") not in locked:
            continue
        texts = []
        for file in package.files or []:
            if any(word in file.name.lower() for word in ("license", "copying", "notice")):
                path = Path(package.locate_file(file))
                if path.is_file():
                    content = path.read_bytes()
                    texts.append(
                        {
                            "path": str(file).replace("\\", "/"),
                            "sha256": hashlib.sha256(content).hexdigest(),
                            "text": content.decode("utf-8", errors="replace"),
                        }
                    )
        result.append(
            {
                "name": package.metadata["Name"],
                "version": package.version,
                "license_expression": package.metadata.get("License-Expression"),
                "legacy_license": package.metadata.get("License"),
                "project_urls": package.metadata.get_all("Project-URL", []),
                "license_files": texts,
            }
        )
    return result


if __name__ == "__main__":
    Path("docs/DEPENDENCY_LICENSES.json").write_text(
        json.dumps(inventory(), indent=2, ensure_ascii=False), encoding="utf-8"
    )
