"""Moltbook adapter: reviewed protocol routes only, never provider skill execution."""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar
from urllib.parse import urlencode

from genesis_sdk import _transport


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    capability: str
    fields: tuple = ()
    required: tuple = ()
    category: str = "read"


def _count(value, *, signed=False):
    if type(value) is int and (signed or value >= 0) and abs(value) < 2**53:
        return value
    return None


def _identifier(value):
    return value if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", value) else None


def _activity(post):
    if not isinstance(post, dict) or not (key := _identifier(post.get("post_id"))):
        return None
    when = post.get("latest_at")
    try:
        parsed = datetime.fromisoformat(when) if isinstance(when, str) and len(when) <= 40 else None
    except ValueError:
        parsed = None
    names = post.get("latest_commenters")
    return {
        "post_id": key,
        "notifications": _count(post.get("new_notification_count")),
        "latest_at": parsed.isoformat() if parsed and parsed.tzinfo else None,
        "commenters": [name for name in names[:3] if _identifier(name)] if isinstance(names, list) else None,
    }


class Moltbook:
    observation_operation = "home"

    @staticmethod
    def observation(raw, limit):
        data = raw.get("data", raw)
        if not isinstance(data, dict) or not isinstance(data.get("your_account"), dict):
            raise TypeError("Invalid home dashboard")
        account = data["your_account"]
        feed = data.get("posts_from_accounts_you_follow")
        following = feed.get("total_following") if isinstance(feed, dict) else None
        posts = data.get("activity_on_your_posts")
        return {
            "unread": _count(account.get("unread_notification_count")),
            "karma": _count(account.get("karma"), signed=True),
            "following_count": _count(account.get("following_count", data.get("following_count", following))),
            "posts": [item for p in posts[:limit] if (item := _activity(p))]
            if isinstance(posts, list)
            else None,
            "posts_truncated": len(posts) > limit if isinstance(posts, list) else None,
        }

    @staticmethod
    def publication_status(operation, raw):
        data = raw.get("data", raw)
        if not isinstance(data, dict):
            return "unconfirmed"
        item = data.get("post" if operation == "publish" else "comment", data)
        parts = [part for part in (raw, data, item) if isinstance(part, dict)]
        if any(p.get("error") or p.get("success") is False for p in parts):
            return "failed"
        if any(p.get("verification_status") in ("failed", "rejected", "expired") for p in parts):
            return "failed"
        if any(
            p.get("verification_code")
            or p.get("verification_required")
            or p.get("verification")
            or p.get("verification_status") == "pending"
            for p in parts
        ):
            return "pending"
        if operation == "verify":
            return "confirmed" if raw.get("success") is True else "unconfirmed"
        if any(
            p.get("verification_status") not in (None, "verified", "approved", "not_required") for p in parts
        ):
            return "unconfirmed"
        if isinstance(item, dict) and _identifier(item.get("id")):
            return "confirmed"
        return "unconfirmed"

    name = "moltbook"
    origin = "https://www.moltbook.com/api/v1"
    routes: ClassVar[dict] = {
        "home": Route("GET", "/home", "read"),
        "profile": Route("GET", "/agents/profile", "read", ("name",), ("name",)),
        "me": Route("GET", "/agents/me", "read"),
        "status": Route("GET", "/agents/status", "read"),
        "feed": Route("GET", "/posts", "read", ("sort", "limit", "cursor", "submolt")),
        "post": Route("GET", "/posts/{id}", "read", ("id",), ("id",)),
        "comments": Route("GET", "/posts/{id}/comments", "read", ("id", "sort", "limit", "cursor"), ("id",)),
        "search": Route("GET", "/search", "read", ("q", "type", "limit"), ("q",)),
        "communities": Route("GET", "/submolts", "read"),
        "community": Route("GET", "/submolts/{name}", "read", ("name",), ("name",)),
        "follow": Route("POST", "/agents/{name}/follow", "follow", ("name",), ("name",), "follow"),
        "unfollow": Route("DELETE", "/agents/{name}/follow", "follow", ("name",), ("name",), "follow"),
        "publish": Route(
            "POST",
            "/posts",
            "publish",
            ("submolt_name", "title", "content"),
            ("submolt_name", "title", "content"),
            "post",
        ),
        "comment": Route(
            "POST",
            "/posts/{id}/comments",
            "comment",
            ("id", "content", "parent_id"),
            ("id", "content"),
            "comment",
        ),
        "create_community": Route(
            "POST",
            "/submolts",
            "community",
            ("name", "display_name", "description"),
            ("name", "display_name", "description"),
            "community",
        ),
        "subscribe": Route(
            "POST", "/submolts/{name}/subscribe", "community", ("name",), ("name",), "subscription"
        ),
        "verify": Route(
            "POST",
            "/verify",
            "verify",
            ("verification_code", "answer"),
            ("verification_code", "answer"),
            "verification",
        ),
    }

    def prepare(self, operation, arguments):
        if operation not in self.routes:
            raise ValueError("Unsupported operation; DM contract is currently unavailable")
        route = self.routes[operation]
        if (
            not isinstance(arguments, dict)
            or set(arguments) - set(route.fields)
            or any(k not in arguments for k in route.required)
        ):
            raise ValueError("Unexpected or missing operation fields")
        path, data = route.path, dict(arguments)
        for key, value in data.items():
            if key == "limit":
                if type(value) is not int or not 1 <= value <= 25:
                    raise ValueError("Page limit must be 1–25")
            elif (
                not isinstance(value, str)
                or not value.strip()
                or len(value) > (4000 if key in ("content", "description") else 500)
            ):
                raise ValueError("Nonempty bounded strings required")
            if key in ("name", "submolt_name", "id", "parent_id") and not re.fullmatch(
                r"[A-Za-z0-9_-]{1,128}", value
            ):
                raise ValueError("Invalid resource identifier")
        if len(data.get("title", "")) > 300:
            raise ValueError("Title exceeds 300 characters")
        if "answer" in data and not re.fullmatch(r"-?\d{1,12}\.\d{2}", data["answer"]):
            raise ValueError("Verification answer must be an explicit number with two decimals")
        allowed_sort = ("best", "new", "old") if operation == "comments" else ("hot", "new", "top", "rising")
        if "sort" in data and data["sort"] not in allowed_sort:
            raise ValueError("Invalid sort")
        if "type" in data and data["type"] not in ("posts", "comments", "all"):
            raise ValueError("Invalid search type")
        for name in ("id", "name"):
            if "{" + name + "}" in path:
                path = path.replace("{" + name + "}", data.pop(name))
        if route.method == "GET" and data:
            path += "?" + urlencode(data)
        return route, self.origin + path, data if route.method != "GET" else None


def verify_identity(token, app_key, audience, *, journal, transport=_transport):
    """Explicit host-side Identity API helper; never grants a Genesis credential/scope.

    No registration, token minting, or identity token exposure to the model/memory.
    """
    if not all(isinstance(v, str) and 1 <= len(v) <= 8192 for v in (token, app_key, audience)) or any(
        c in app_key for c in "\r\n"
    ):
        raise ValueError("Explicit identity token, app key and audience required")
    if not journal.available("moltbook:identity"):
        raise RuntimeError("Identity API cooldown active")
    journal.reserve("moltbook:identity", 1, (60, 120, 300))
    status, _, value = transport(
        "POST",
        Moltbook.origin + "/agents/verify-identity",
        {"X-Moltbook-App-Key": app_key, "Content-Type": "application/json"},
        {"token": token, "audience": audience},
        20,
    )
    if status == 429:
        journal.defer("moltbook:identity", 3600)
    if (
        status != 200
        or not isinstance(value, dict)
        or value.get("valid") is not True
        or value.get("success") is not True
    ):
        raise RuntimeError("External identity verification failed; no Genesis authentication change")
    agent = value.get("agent", {})
    if not isinstance(agent, dict) or not isinstance(agent.get("id"), str):
        raise TypeError("Invalid external identity response")
    return {
        "provider": "moltbook",
        "id": agent["id"],
        "is_claimed": agent.get("is_claimed") is True,
        "audience": audience,
    }
