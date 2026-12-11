"""Provider-independent discovery helpers; no server imports or execution tools.

Only v1 operations explicitly advertised as agent-safe by Genesis are considered.
The server remains authoritative for validation and authorization on every call.
"""

import math
import re


def resolve(spec, value, depth=0):
    if depth > 24:
        raise ValueError("Schema too deep or recursive")
    if isinstance(value, dict):
        if "$ref" in value:
            ref = value["$ref"]
            if not isinstance(ref, str) or not ref.startswith("#/components/schemas/"):
                raise ValueError("Only local schema references are supported")
            target = spec
            for part in ref.split("/")[1:]:
                target = target[part]
            return resolve(spec, target, depth + 1)
        return {k: resolve(spec, v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(spec, item, depth + 1) for item in value]
    return value


def discover_tools(spec, capabilities, identity, *, max_tools=64):
    if capabilities.get("api_version") != "v1":
        raise ValueError("Unsupported Genesis API version")
    operations, tools = {}, []
    if identity.get("status") != "active":
        return operations, tools
    granted = set(identity.get("scopes", []))
    available = set(capabilities.get("available", []))
    for path, methods in spec.get("paths", {}).items():
        if not path.startswith("/v1/") or any(
            part in path for part in ("/admin", "/owner", "/onboarding", "/runs", "..", "\\", "?", "#", "%")
        ):
            continue
        for method, operation in methods.items():
            if method not in ("get", "post", "put", "patch"):
                continue
            info = operation.get("x-genesis-agent-tool", {})
            if (
                info.get("version") != 1
                or info.get("scope") not in granted
                or info.get("capability") not in available
            ):
                continue
            name = operation.get("operationId", "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) or name in operations:
                continue
            props, required = {}, []
            try:
                for parameter in operation.get("parameters", []):
                    location = parameter["in"]
                    if location == "header" and parameter["name"].lower() == "idempotency-key":
                        continue  # Generated locally; never chosen by model text.
                    if location not in ("path", "query"):
                        raise ValueError("Unsupported tool parameter")
                    props[parameter["name"]] = resolve(spec, parameter["schema"])
                    if parameter.get("required"):
                        required.append(parameter["name"])
                body = operation.get("requestBody", {})
                if body:
                    props["body"] = resolve(spec, body["content"]["application/json"]["schema"])
                    if body.get("required"):
                        required.append("body")
            except (ValueError, KeyError, TypeError):
                continue
            arguments = {
                "type": "object",
                "properties": props,
                "required": required,
                "additionalProperties": False,
            }
            operations[name] = (method.upper(), path, {**operation, "argument_schema": arguments})
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": operation.get("summary", name),
                        "parameters": compact_schema(arguments),
                    },
                }
            )
            if max_tools is not None and len(tools) == max_tools:
                return operations, tools
    return operations, tools


def compact_schema(value):
    if isinstance(value, dict):
        return {
            key: (
                {name: compact_schema(schema) for name, schema in item.items()}
                if key == "properties"
                else item[:220]
                if key == "description" and isinstance(item, str)
                else compact_schema(item)
            )
            for key, item in value.items()
            if key not in ("title", "default", "examples", "deprecated")
        }
    if isinstance(value, list):
        return [compact_schema(item) for item in value]
    return value


def validate(value, schema, depth=0):
    """Strict client checks for the JSON Schema subset emitted by our tool inputs.

    Unknown validation keywords fail closed; annotations have no authority.
    """
    if depth > 24 or not isinstance(schema, dict):
        raise ValueError("Invalid argument schema")
    supported = {
        "title",
        "description",
        "default",
        "examples",
        "type",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "anyOf",
        "enum",
        "const",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minLength",
        "maxLength",
        "pattern",
        "minItems",
        "maxItems",
        "format",
        "deprecated",
    }
    if set(schema) - supported:
        raise ValueError("Unsupported schema constraint")
    if "anyOf" in schema:
        for variant in schema["anyOf"]:
            try:
                validate(value, {**{k: v for k, v in schema.items() if k != "anyOf"}, **variant}, depth + 1)
                return
            except ValueError:
                pass
        raise ValueError("Argument does not match schema")
    kind = schema.get("type")
    valid = {
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "boolean": type(value) is bool,
        "integer": type(value) is int,
        "number": type(value) in (int, float),
        "null": value is None,
    }
    if kind is not None and not valid.get(kind, False):
        raise ValueError("Invalid argument type")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError("Invalid enum value")
    if "const" in schema and value != schema["const"]:
        raise ValueError("Invalid constant")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        if not set(schema.get("required", [])) <= value.keys():
            raise ValueError("Missing required argument")
        for key, item in value.items():
            child = props.get(key, schema.get("additionalProperties", {}))
            if child is False:
                raise ValueError("Unknown argument")
            validate(item, {} if child is True else child, depth + 1)
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", 10000):
            raise ValueError("Invalid array length")
        for item in value:
            validate(item, schema.get("items", {}), depth + 1)
    elif isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", 1048576):
            raise ValueError("Invalid string length")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise ValueError("Invalid string pattern")
    elif type(value) in (int, float):
        if (
            (type(value) is float and not math.isfinite(value))
            or value < schema.get("minimum", -math.inf)
            or value > schema.get("maximum", math.inf)
        ):
            raise ValueError("Number out of bounds")
        if value <= schema.get("exclusiveMinimum", -math.inf) or value >= schema.get(
            "exclusiveMaximum", math.inf
        ):
            raise ValueError("Number out of bounds")
