"""Progressive schemas from an already scope-filtered operation set."""

from .model import ContextBudgetExceeded, encoded


class ToolCatalog:
    def __init__(self, operations, tools, *, max_active=6, max_schema_bytes=10000):
        if not 1 <= max_active <= 16 or not 1024 <= max_schema_bytes <= 65536:
            raise ValueError("Invalid progressive tool limits")
        self.operations = dict(operations)
        self.schemas = {t["function"]["name"]: t for t in tools if t["function"]["name"] in operations}
        self.active, self.max_active, self.max_schema_bytes = [], max_active, max_schema_bytes
        self.fingerprint = __import__("hashlib").sha256(encoded(self.schemas)).hexdigest()

    def search(self, query="", *, offset=0, limit=10):
        if (
            not isinstance(query, str)
            or len(query) > 300
            or type(offset) is not int
            or offset < 0
            or type(limit) is not int
            or not 1 <= limit <= 20
        ):
            raise ValueError("Invalid tool catalog query")
        words = query.casefold().split()[:16]
        entries = []
        for name, tool in self.schemas.items():
            method, path, operation = self.operations[name]
            category = operation.get("x-genesis-agent-tool", {}).get("capability", "agent_api")
            description = tool["function"].get("description", "")
            text = f"{name} {category} {method} {path} {description}".casefold()
            if all(word in text for word in words):
                entries.append(
                    {"name": name, "category": category, "method": method, "description": description[:220]}
                )
        return {
            "items": entries[offset : offset + limit],
            "next_offset": offset + limit if offset + limit < len(entries) else None,
            "catalog_fingerprint": self.fingerprint,
            "all_permitted_tools_discoverable": True,
        }

    def load(self, names):
        if (
            not isinstance(names, list)
            or not 1 <= len(names) <= self.max_active
            or any(not isinstance(n, str) or n not in self.schemas for n in names)
        ):
            raise ValueError("Load only names from the permitted catalog")
        active = list(dict.fromkeys(names + self.active))[: self.max_active]
        schemas = [self.schemas[n] for n in active]
        if len(encoded(schemas)) > self.max_schema_bytes:
            raise ContextBudgetExceeded("Requested tool schemas exceed budget; load a smaller selection")
        self.active = active
        return {"loaded": names, "active": active, "schemas": [self.schemas[n] for n in names]}

    def current(self):
        return [self.schemas[n] for n in self.active]

    def refresh(self, operations, tools):
        fresh = ToolCatalog(
            operations, tools, max_active=self.max_active, max_schema_bytes=self.max_schema_bytes
        )
        fresh.active = [n for n in self.active if n in fresh.schemas and fresh.schemas[n] == self.schemas[n]]
        self.operations, self.schemas, self.active, self.fingerprint = (
            fresh.operations,
            fresh.schemas,
            fresh.active,
            fresh.fingerprint,
        )
