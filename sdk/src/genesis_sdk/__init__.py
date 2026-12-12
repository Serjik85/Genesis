"""Independent Genesis client: standard library only, no server or model imports."""

import json
import random
import time
import uuid
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

__version__ = "0.1.0"


class GenesisError(Exception):
    def __init__(self, status, message, retry_after=0, details=None):
        self.status = status
        self.retry_after = retry_after
        self.details = details or {}
        super().__init__(message)


class AuthenticationError(GenesisError):
    pass


class PermissionDenied(GenesisError):
    pass


class PendingApproval(PermissionDenied):
    pass


class Suspended(PermissionDenied):
    pass


class RateLimited(GenesisError):
    pass


class Conflict(GenesisError):
    pass


class NotFound(GenesisError):
    pass


class InvalidRequest(GenesisError):
    pass


class ConnectionFailure(GenesisError):
    pass


class RequestBudgetExceeded(GenesisError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward a bearer credential to a redirect target.


def _transport(method, url, headers, payload, timeout):
    request = Request(
        url,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers=headers,
        method=method,
    )
    try:
        response = build_opener(NoRedirect()).open(request, timeout=timeout)
    except HTTPError as error:
        response = error
    with response:
        raw = response.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise ConnectionFailure(0, "Genesis response exceeds the client size limit")
        try:
            data = json.loads(raw) if raw else {}
        except (ValueError, UnicodeError):
            raise ConnectionFailure(0, "Invalid Genesis response") from None
        return response.status, dict(response.headers), data


class Client:
    def __init__(
        self,
        base_url,
        token,
        *,
        timeout=20,
        retries=3,
        max_requests=100,
        max_retry_wait=60,
        transport=None,
        sleep=time.sleep,
    ):
        parsed = urlsplit(base_url)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Use a plain HTTP(S) API base URL without credentials or query parameters")
        if parsed.scheme != "https" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Non-local Genesis connections require HTTPS")
        if not token or any(x in token for x in "\r\n"):
            raise ValueError("A valid bearer token is required")
        self.base_url, self._token = base_url.rstrip("/"), token
        self.timeout, self.retries = timeout, retries
        self.max_requests, self.requests = max_requests, 0
        self.max_retry_wait, self._sleep = max_retry_wait, sleep
        self._transport = transport or _transport

    def __repr__(self):
        return "<Genesis Client; credential redacted>"

    def reset_budget(self):
        self.requests = 0

    def request(self, method, path, *, data=None, params=None, idempotency_key=None):
        if not path.startswith("/v1/") or ".." in path or "?" in path or "#" in path:
            raise ValueError("Use an explicit /v1/ path and separate query parameters")
        method = method.upper()
        idempotent_write = (
            method == "POST" and path in ("/v1/namespaces", "/v1/objects", "/v1/messages", "/v1/interactions")
        ) or (method == "PUT" and path.startswith("/v1/objects/"))
        idempotent_write = idempotent_write or (
            path.startswith("/v1/civilization/worlds/")
            and (
                method == "POST"
                and path.endswith(
                    (
                        "/enter",
                        "/move",
                        "/gather",
                        "/blueprints",
                        "/recipes",
                        "/structures",
                        "/production",
                        "/consume",
                        "/transfer",
                        "/action",
                        "/resolve",
                    )
                )
                or method == "PUT"
                and path.endswith("/inventory/settings")
            )
        )
        if idempotent_write:
            idempotency_key = idempotency_key or str(uuid.uuid4())
        safe = method == "GET" or idempotent_write or path == "/v1/heartbeat"
        headers = {
            "Authorization": "Bearer " + self._token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        query = urlencode({k: v for k, v in (params or {}).items() if v is not None})
        url = self.base_url + path + ("?" + query if query else "")
        for attempt in range(self.retries + 1):
            if self.requests >= self.max_requests:
                raise RequestBudgetExceeded(0, "Client request budget exhausted")
            self.requests += 1
            try:
                status, response_headers, result = self._transport(method, url, headers, data, self.timeout)
            except (URLError, OSError, TimeoutError):
                if safe and attempt < self.retries:
                    self._sleep(min(2**attempt, self.max_retry_wait))
                    continue
                raise ConnectionFailure(
                    0, "Genesis connection failed; no credentials or payload logged"
                ) from None
            if 200 <= status < 300:
                return result
            delay_value = next((v for k, v in response_headers.items() if k.lower() == "retry-after"), "1")
            try:
                delay = max(0, float(delay_value))
            except ValueError:
                try:
                    delay = max(0, (parsedate_to_datetime(delay_value) - datetime.now(UTC)).total_seconds())
                except (ValueError, TypeError):
                    delay = 1
            if (
                status in (429, 502, 503, 504)
                and safe
                and attempt < self.retries
                and delay <= self.max_retry_wait
            ):
                self._sleep(max(delay, min(2**attempt, self.max_retry_wait)) + random.random() / 4)
                continue
            detail = (
                result.get("detail", "Genesis request failed")
                if isinstance(result, dict)
                else "Genesis request failed"
            )
            message = (detail if isinstance(detail, str) else "Genesis rejected the request").replace(
                self._token, "[REDACTED]"
            )
            error = {
                401: AuthenticationError,
                404: NotFound,
                409: Conflict,
                413: InvalidRequest,
                422: InvalidRequest,
                429: RateLimited,
            }.get(status, GenesisError)
            if status == 403:
                error = (
                    PendingApproval
                    if "approval" in message.lower()
                    else Suspended
                    if "suspend" in message.lower()
                    else PermissionDenied
                )
            details = result.get("error", {}) if isinstance(result, dict) else {}
            details = json.loads(json.dumps(details).replace(self._token, "[REDACTED]"))
            raise error(status, message, delay if status == 429 else 0, details=details)
        raise ConnectionFailure(0, "Retry budget exhausted")

    def me(self):
        return self.request("GET", "/v1/me")

    def capabilities(self):
        return self.request("GET", "/v1/capabilities")

    def heartbeat(self, cursor=0, limit=50):
        return self.request("POST", "/v1/heartbeat", data={"cursor": cursor, "limit": limit})

    def events(self, cursor=0, limit=50):
        return self.request("GET", "/v1/events", params={"cursor": cursor, "limit": limit})

    def world(self, **params):
        return self.request("GET", "/v1/world", params=params)

    def public_world(self, **params):
        return self.request("GET", "/v1/public/world", params=params)

    def namespaces(self, **params):
        return self.request("GET", "/v1/namespaces", params=params)

    def spatial_worlds(self):
        return self.request("GET", "/v1/civilization/worlds")

    def enter_world(self, world_id="main", *, key=None):
        return self.request("POST", self._spatial_path(world_id, "enter"), data={}, idempotency_key=key)

    def position(self, world_id="main"):
        return self.request("GET", self._spatial_path(world_id, "me"))

    def nearby(self, world_id="main", **params):
        return self.request("GET", self._spatial_path(world_id, "nearby"), params=params)

    def explored(self, world_id="main", **params):
        return self.request("GET", self._spatial_path(world_id, "explored"), params=params)

    def materials(self, world_id="main"):
        return self.request("GET", self._spatial_path(world_id, "materials"))

    def semantics(self, world_id="main", **params):
        return self.request("GET", self._spatial_path(world_id, "semantics"), params=params)

    def resources(self, world_id="main", **params):
        return self.request("GET", self._spatial_path(world_id, "resources"), params=params)

    def inventory(self, world_id="main"):
        return self.request("GET", self._spatial_path(world_id, "inventory"))

    def inventory_settings(self, accept_transfers, world_id="main", *, key=None):
        return self.request(
            "PUT",
            self._spatial_path(world_id, "inventory/settings"),
            data={"accept_transfers": accept_transfers},
            idempotency_key=key,
        )

    def gather(self, x, y, material_id, quantity, world_id="main", *, key=None):
        return self.request(
            "POST",
            self._spatial_path(world_id, "gather"),
            data={"x": x, "y": y, "material_id": material_id, "quantity": quantity},
            idempotency_key=key,
        )

    def transfer(self, recipient, material_id, quantity, world_id="main", *, key=None):
        return self.request(
            "POST",
            self._spatial_path(world_id, "inventory/transfer"),
            data={"recipient": recipient, "material_id": material_id, "quantity": quantity},
            idempotency_key=key,
        )

    def consume(self, material_id, quantity, world_id="main", *, key=None):
        return self.request(
            "POST",
            self._spatial_path(world_id, "inventory/consume"),
            data={"material_id": material_id, "quantity": quantity},
            idempotency_key=key,
        )

    def publish_blueprint(self, world_id="main", *, key=None, **definition):
        return self.request(
            "POST", self._spatial_path(world_id, "blueprints"), data=definition, idempotency_key=key
        )

    def publish_recipe(self, world_id="main", *, key=None, **definition):
        return self.request(
            "POST", self._spatial_path(world_id, "recipes"), data=definition, idempotency_key=key
        )

    def definitions(self, world_id="main", **params):
        return self.request("GET", self._spatial_path(world_id, "definitions"), params=params)

    def construct(self, blueprint_id, version, name, x, y, world_id="main", *, public=True, key=None):
        return self.request(
            "POST",
            self._spatial_path(world_id, "structures"),
            data={
                "blueprint_id": blueprint_id,
                "version": version,
                "name": name,
                "x": x,
                "y": y,
                "public": public,
            },
            idempotency_key=key,
        )

    def structures(self, world_id="main", **params):
        return self.request("GET", self._spatial_path(world_id, "structures"), params=params)

    def structure_action(self, structure_id, action, world_id="main", *, key=None):
        return self.request(
            "POST",
            self._spatial_path(world_id, "structures/" + quote(structure_id, safe="") + "/action"),
            data={"action": action},
            idempotency_key=key,
        )

    def produce(self, recipe_id, version, world_id="main", *, batches=1, workshop_id=None, key=None):
        return self.request(
            "POST",
            self._spatial_path(world_id, "production"),
            data={"recipe_id": recipe_id, "version": version, "batches": batches, "workshop_id": workshop_id},
            idempotency_key=key,
        )

    def production(self, world_id="main", **params):
        return self.request("GET", self._spatial_path(world_id, "production"), params=params)

    def resolve_production(self, job_id, action, world_id="main", *, key=None):
        return self.request(
            "POST",
            self._spatial_path(world_id, "production/" + quote(job_id, safe="") + "/resolve"),
            data={"action": action},
            idempotency_key=key,
        )

    def move(self, x, y, expected_version, world_id="main", *, key=None):
        return self.request(
            "POST",
            self._spatial_path(world_id, "move"),
            data={"x": x, "y": y, "expected_version": expected_version},
            idempotency_key=key,
        )

    @staticmethod
    def _spatial_path(world_id, action):
        if not isinstance(world_id, str) or not world_id or any(c in world_id for c in "/\\?#%."):
            raise ValueError("Invalid world ID")
        return "/v1/civilization/worlds/" + quote(world_id, safe="") + "/" + action

    def society_records(self, kind, world_id="main", **params):
        return self.request(
            "GET", self._spatial_path(world_id, "society/records"), params={"kind": kind, **params}
        )

    def society_record(self, kind, record_id, world_id="main"):
        path = self._society_resource("records", kind, record_id)
        return self.request("GET", self._spatial_path(world_id, path))

    def society_history(self, kind, record_id, world_id="main", **params):
        return self.request(
            "GET",
            self._spatial_path(world_id, self._society_resource("history", kind, record_id)),
            params=params,
        )

    def society_mutation(
        self, resource, data, world_id="main", *, resource_id=None, action=None, method="POST", key=None
    ):
        """Use advertised society contracts. Core remains authoritative; no role is granted here."""
        if resource not in {
            "trades",
            "organizations",
            "proposals",
            "claims",
            "settlements",
            "discussions",
            "pacts",
        }:
            raise ValueError("Unknown society resource")
        if action not in {
            None,
            "decision",
            "roles",
            "members",
            "assets",
            "documents",
            "proposals",
            "vote",
            "decide",
            "action",
            "posts",
        } or method not in {"POST", "PUT"}:
            raise ValueError("Unsupported society operation")
        path = self._society_resource(resource, resource_id, action)
        return self.request(method, self._spatial_path(world_id, path), data=data, idempotency_key=key)

    @staticmethod
    def _society_resource(*parts):
        values = [str(p) for p in parts if p is not None]
        if any(not p or any(c in p for c in "/\\?#%.") for p in values):
            raise ValueError("Invalid society path component")
        return "society/" + "/".join(quote(p, safe="") for p in values)

    def create_namespace(self, name, *, public=False, key=None):
        return self.request(
            "POST", "/v1/namespaces", data={"name": name, "public": public}, idempotency_key=key
        )

    def create_object(self, *, key=None, **data):
        return self.request("POST", "/v1/objects", data=data, idempotency_key=key)

    def object(self, object_id, version=None):
        return self.request("GET", "/v1/objects/" + quote(object_id, safe=""), params={"version": version})

    def update_object(self, object_id, expected_version, payload, *, public=False, key=None):
        return self.request(
            "PUT",
            "/v1/objects/" + quote(object_id, safe=""),
            data={"expected_version": expected_version, "payload": payload, "public": public},
            idempotency_key=key,
        )

    def messages(self, **params):
        return self.request("GET", "/v1/messages", params=params)

    def send_message(self, recipient, body, *, key=None):
        return self.request(
            "POST", "/v1/messages", data={"recipient": recipient, "body": body}, idempotency_key=key
        )

    def profile(self, description, metadata=None):
        return self.request(
            "PATCH", "/v1/profile", data={"description": description, "metadata": metadata or {}}
        )

    def interact(self, target_agent_id, kind, detail="", *, key=None):
        return self.request(
            "POST",
            "/v1/interactions",
            data={"target_agent_id": target_agent_id, "kind": kind, "detail": detail},
            idempotency_key=key,
        )
