"""Strict JSON Schema validation for tool registration and invocation.

The LLM never validates its own arguments. Every proposed payload is checked
here against the tenant-admin-defined schema before the executor is allowed to
touch an external system.
"""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError


class ToolSchemaError(ValueError):
    """Raised when a registered tool's JSON Schema is invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ToolInputError(ValueError):
    """Raised when a proposed tool payload fails schema validation."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def validate_input_schema(schema: dict[str, Any]) -> None:
    """Validate and normalize constraints on a tool's input schema."""
    if not isinstance(schema, dict) or not schema:
        raise ToolSchemaError("input_schema must be a non-empty JSON object.")
    schema_type = schema.get("type")
    if schema_type != "object":
        raise ToolSchemaError("input_schema must declare type 'object'.")
    properties = schema.get("properties")
    if properties is not None and not isinstance(properties, dict):
        raise ToolSchemaError("input_schema.properties must be an object.")
    if schema.get("additionalProperties") is not False:
        raise ToolSchemaError(
            "input_schema must set additionalProperties to false; strict schemas are required."
        )
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise ToolSchemaError(f"input_schema is not a valid JSON Schema: {exc.message}") from exc


def validate_tool_input(schema: dict[str, Any], payload: dict[str, Any]) -> None:
    """Validate a proposed payload strictly against a tool's input schema."""
    if not isinstance(payload, dict):
        raise ToolInputError(["input_payload must be a JSON object."])

    try:
        validator = Draft202012Validator(schema)
    except SchemaError as exc:
        raise ToolSchemaError(f"Stored input_schema is invalid: {exc.message}") from exc

    errors = sorted(validator.iter_errors(payload), key=lambda error: list(error.path))
    messages: list[str] = []
    for error in errors:
        location = ".".join(str(part) for part in error.absolute_path)
        messages.append(f"{location}: {error.message}" if location else error.message)

    properties = schema.get("properties")
    if isinstance(properties, dict) and schema.get("additionalProperties") is not False:
        unknown = sorted(set(payload) - set(properties))
        messages.extend(f"{key}: additional property is not allowed" for key in unknown)

    if messages:
        raise ToolInputError(messages[:10])
