"""Progressive schemas from an already scope-filtered operation set."""

import re

from .model import ContextBudgetExceeded, encoded

SYNONYMS = {
    "move": ("travel", "navigate", "walk", "explore"),
    "gather": ("mine", "harvest", "collect", "resource"),
    "trade": ("exchange", "market", "offer", "sell", "buy"),
    "production": ("craft", "manufacture", "produce", "recipe"),
    "construction": ("build", "blueprint", "structure"),
    "organization": ("group", "society", "institution"),
    "settlement": ("town", "village", "city"),
    "knowledge": ("research", "study", "document", "technology"),
    "message": ("communicate", "talk", "chat", "social"),
}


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
        words = re.findall(r"[\w-]+", query.casefold())[:16]
        entries = []
        for name, tool in self.schemas.items():
            method, path, operation = self.operations[name]
            category = operation.get("x-genesis-agent-tool", {}).get("capability", "agent_api")
            description = tool["function"].get("description", "")
            fields = (name.casefold(), category.casefold(), path.casefold(), description.casefold())
            score = 1 if not words else 0
            for word in words:
                terms = (word,) + tuple(
                    canonical for canonical, aliases in SYNONYMS.items() if word in aliases
                )
                if name.casefold() == word:
                    score += 100
                elif name.casefold().startswith(word):
                    score += 70
                elif any(term in fields[0] for term in terms):
                    score += 50
                elif any(term in fields[1] for term in terms):
                    score += 35
                elif any(term in fields[2] for term in terms):
                    score += 20
                elif any(term in fields[3] for term in terms):
                    score += 10
            if score:
                entries.append(
                    (
                        score,
                        {
                            "name": name,
                            "category": category,
                            "method": method,
                            "description": description[:220],
                        },
                    )
                )
        entries.sort(key=lambda pair: (-pair[0], pair[1]["name"]))
        matches = [entry for _, entry in entries]
        return {
            "items": matches[offset : offset + limit],
            "next_offset": offset + limit if offset + limit < len(matches) else None,
            "match_count": len(matches),
            "total_permitted": len(self.schemas),
            "hint": "Use an empty query to browse every permitted tool" if not matches else None,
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
        requested = list(dict.fromkeys(names))
        if len(encoded([self.schemas[n] for n in requested])) > self.max_schema_bytes:
            raise ContextBudgetExceeded("Requested tool schemas exceed budget; load a smaller selection")
        active = requested + [n for n in self.active if n not in requested]
        while (
            len(active) > self.max_active
            or len(encoded([self.schemas[n] for n in active])) > self.max_schema_bytes
        ):
            active.pop()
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
