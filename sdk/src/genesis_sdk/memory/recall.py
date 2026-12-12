"""Bounded indexed recall. Recollections are optional information, never goals."""

import math
import random
from dataclasses import dataclass

from .cognition import derive_knowledge, positional_history
from .model import encoded


@dataclass(frozen=True)
class RecallPolicy:
    probability: float = 0.15
    unfinished_probability: float = 0.1
    cooldown_seconds: int = 300
    minimum_age_seconds: int = 60
    max_memories: int = 3

    def __post_init__(self):
        if any(
            type(p) not in (int, float) or not 0 <= p <= 1
            for p in (self.probability, self.unfinished_probability)
        ):
            raise ValueError("Recall probability must be between zero and one")
        if any(
            type(n) is not int or not 0 <= n <= 8640000
            for n in (self.cooldown_seconds, self.minimum_age_seconds)
        ):
            raise ValueError("Invalid recall interval")
        if type(self.max_memories) is not int or not 0 <= self.max_memories <= 8:
            raise ValueError("Recall count is bounded at eight")


def recollection(memory, reason):
    return {
        "context_type": "historical_recollection",
        "recall_reason": reason,
        "memory_id": memory["id"],
        "occurred_at": memory["occurred_at"],
        "created_at": memory["created_at"],
        "summary": memory["summary"],
        "verification_status": memory["verification_status"],
        "source_refs": memory["source_refs"][:8],
        "supersedes": memory["supersedes"],
        "intention": memory["intention"],
        "is_current_event": False,
        "optional": True,
    }


class RecallEngine:
    def __init__(self, store, policy=None, *, seed=None):
        self.store, self.policy = store, policy or RecallPolicy()
        self.random = random.Random(seed)

    def _eligible(self, memory):
        now = self.store.clock()
        return (
            not memory["archived"]
            and now - memory["created_at"] >= self.policy.minimum_age_seconds
            and (
                memory["last_recalled_at"] is None
                or now - memory["last_recalled_at"] >= self.policy.cooldown_seconds
            )
        )

    def _choose(self, memories, reason, exclude_positions=False):
        candidates = [
            m for m in memories if self._eligible(m) and not (exclude_positions and positional_history(m))
        ]
        if not candidates:
            return None
        # Every eligible candidate has positive weight, even old or frequently recalled ones.
        weights = [
            (
                1
                + 3 * m["importance"]
                + math.log1p(max(0, self.store.clock() - m["created_at"]) / 86400)
                + (1 if m["intention"] in ("open", "postponed", "abandoned") else 0)
            )
            / (1 + math.log1p(m["recall_count"]))
            for m in candidates
        ]
        return recollection(self.random.choices(candidates, weights=weights, k=1)[0], reason)

    def select(
        self,
        *,
        query="",
        world_id=None,
        x=None,
        y=None,
        related_agent=None,
        mark=False,
        exclude_positions=False,
    ):
        if not self.policy.max_memories:
            return []
        selected = []
        # This branch is independent of similarity and can return unrelated old memories.
        if self.random.random() < self.policy.probability:
            value = self._choose(
                self.store.candidates("random", pivot=self.random.randrange(2**63 - 1)),
                "spontaneous",
                exclude_positions,
            )
            if value:
                selected.append(value)
        groups = []
        if query:
            groups.append((self.store.search(query, limit=64)["items"], "associative"))
        if world_id is not None and type(x) is int and type(y) is int:
            groups.append((self.store.candidates("spatial", world_id=world_id, x=x, y=y), "spatial"))
        if related_agent:
            groups.append((self.store.candidates("social", related_agent=related_agent), "social"))
        if self.random.random() < self.policy.unfinished_probability:
            current = (self.store.state("working")["value"] or {}).get("intentions", {})
            current = current if isinstance(current, dict) else {}
            groups.append(
                (
                    [
                        m
                        for m in self.store.candidates("unfinished")
                        if not isinstance(current.get(m["id"]), dict)
                        or current[m["id"]].get("status") not in ("resolved", "superseded")
                    ],
                    "unfinished_intention",
                )
            )
        for memories, reason in groups:
            value = self._choose(
                [m for m in memories if m["id"] not in {v["memory_id"] for v in selected}],
                reason,
                exclude_positions,
            )
            if value:
                selected.append(value)
            if len(selected) >= self.policy.max_memories:
                break
        selected = selected[: self.policy.max_memories]
        if mark:
            self.store.recalled([m["memory_id"] for m in selected])
        return selected

    def reflective(self, *, after="", limit=10):
        rows = self.store.search(limit=limit, after=after)
        return {
            "items": [recollection(row, "reflective") for row in rows["items"]],
            "next_cursor": rows["next_cursor"],
        }

    def consolidate(self, limit=32):
        """Evidence-preserving structural compaction, without generated conclusions."""
        limit = self.store._limit(limit)
        with self.store.transaction() as conn:
            self.store._owner(conn)
            rows = conn.execute(
                "SELECT * FROM memories WHERE kind='short_term' AND consolidation='raw' AND archived=0 ORDER BY id LIMIT ?",
                (limit,),
            ).fetchall()
            result = []
            for row in rows:
                source = self.store._row(row)
                # The exact observed summary is preserved; no verified evidence is rewritten.
                key = self.store._put(
                    conn,
                    "episodic",
                    source["summary"],
                    occurred_at=source["occurred_at"],
                    source_refs=["memory:" + source["id"], *source["source_refs"]][:32],
                    related_agents=source["related_agents"],
                    world_id=source["world_id"],
                    x=source["x"],
                    y=source["y"],
                    tags=source["tags"],
                    importance=source["importance"],
                    confidence=source["confidence"],
                    verification_status=source["verification_status"],
                    trusted=True,
                    intention=source["intention"],
                    details={
                        **source["details"],
                        "consolidation": "structured_copy",
                        "source_occurrences": source["occurrence_count"],
                    },
                )
                conn.execute("UPDATE memories SET consolidation='consolidated' WHERE id=?", (source["id"],))
                result.append(key)
                derive_knowledge(self.store, conn, source)
            self.store._set_state(
                conn,
                "last_consolidation",
                {
                    "at": self.store.clock(),
                    "count": len(result),
                    "evidence_preserved": True,
                    "bytes": len(encoded(result)),
                },
            )
            return result
