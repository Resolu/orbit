"""Native structured-data tools — ``json.*``, ``csv.*``, ``xml.*``
(prompt 06-02, arch. 14 §6, DEC-V27).

Pure, ``safe`` text transforms with **no filesystem and no network access**:

- ``json.parse`` / ``json.serialize`` / ``json.query`` — JSON in and out,
  plus a deliberately minimal dot-path query (object keys and array
  indices only, no expression language);
- ``csv.parse`` / ``csv.serialize`` — RFC 4180 rows via the stdlib
  ``csv`` module; every cell stays a string (no type inference: the tool
  never guesses a date or a number for the caller);
- ``xml.parse`` / ``xml.serialize`` — element trees under a **hard
  security restriction**: any document containing a DTD or entity
  declaration is refused before parsing. XML entities are a known attack
  surface — external entities (XXE) and internal entity expansion
  (billion laughs) both live in the DTD, and refusing the DTD closes both
  without a third-party parser (arch. 17 §4, honest restriction documented
  in the tool description). Nesting depth is additionally bounded (a deep
  tree is a recursion bomb for any tree walker, ours included).

Serialized outputs are bounded (``_MAX_TEXT_BYTES``) so one call cannot
produce an unbounded answer even with a schema-valid input.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Mapping
from typing import Any
from xml.etree import ElementTree as ET

from orbit.core.tools.native.spec import NativeTool
from orbit.sdk.errors import ToolError, ValidationFailed
from orbit.sdk.tools import ToolDefinition

__all__ = ["build_data_tools"]

#: Bounded serialized answers (1 MiB, aligned with the tool payload quota
#: of arch. 12 §8 — a native tool never returns an unbounded blob).
_MAX_TEXT_BYTES = 1_048_576

#: Bounded input texts (schema-declared; the payload quota bounds the
#: serialized invocation before the handler anyway).
_MAX_INPUT_TEXT = 1_048_576

#: Maximum CSV rows/cells and JSON query depth-free guards.
_MAX_ROWS = 100_000
_MAX_CELLS = 65_536

#: Maximum XML nesting depth (recursion bomb guard, arch. 17 §4).
_MAX_XML_DEPTH = 64

#: DTD/entity markers — their presence refuses the document before parsing
#: (XXE and billion-laughs both live in the DTD).
_DTD_MARKERS = re.compile(r"<!DOCTYPE|<!ENTITY", re.IGNORECASE)

_ARRAY_INDEX_RE = re.compile(r"^-?[0-9]+$")


# ------------------------------------------------------------------- JSON ---


def _json_parse(args: Mapping[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(str(args["text"]))
    except json.JSONDecodeError as error:
        raise ValidationFailed(f"The text argument is not valid JSON: {error.msg}") from error
    return {"value": value}


def _json_serialize(args: Mapping[str, Any]) -> dict[str, Any]:
    indent = args.get("indent")
    try:
        text = json.dumps(
            args["value"],
            indent=indent if indent is not None else None,
            ensure_ascii=False,
        )
    except (TypeError, ValueError) as error:
        raise ValidationFailed(f"The value argument is not JSON-ready: {error}") from error
    if len(text.encode("utf-8")) > _MAX_TEXT_BYTES:
        raise ValidationFailed(
            f"The serialized JSON exceeds the {_MAX_TEXT_BYTES}-byte limit of json.serialize"
        )
    return {"text": text}


def _json_query(args: Mapping[str, Any]) -> dict[str, Any]:
    path = str(args["path"])
    if not path:
        raise ValidationFailed("The path argument must be a non-empty dot-separated path")
    current: Any = args["value"]
    for segment in path.split("."):
        if segment == "":
            raise ValidationFailed(f"The path argument {path!r} contains an empty segment")
        if isinstance(current, Mapping):
            if segment not in current:
                return {"found": False, "value": None}
            current = current[segment]
        elif isinstance(current, list):
            if not _ARRAY_INDEX_RE.fullmatch(segment):
                return {"found": False, "value": None}
            index = int(segment)
            if index < 0:
                index += len(current)
            if not 0 <= index < len(current):
                return {"found": False, "value": None}
            current = current[index]
        else:
            return {"found": False, "value": None}
    return {"found": True, "value": current}


# -------------------------------------------------------------------- CSV ---


def _csv_delimiter(args: Mapping[str, Any]) -> str:
    delimiter = str(args.get("delimiter", ","))
    if len(delimiter) != 1:
        raise ValidationFailed("The delimiter argument must be exactly one character")
    return delimiter


def _csv_parse(args: Mapping[str, Any]) -> dict[str, Any]:
    reader = csv.reader(io.StringIO(str(args["text"])), delimiter=_csv_delimiter(args))
    rows: list[list[str]] = []
    for row in reader:
        if len(rows) >= _MAX_ROWS:
            raise ValidationFailed(f"The CSV text exceeds the {_MAX_ROWS}-row limit")
        if len(row) > _MAX_CELLS:
            raise ValidationFailed(f"A CSV row exceeds the {_MAX_CELLS}-cell limit")
        rows.append([str(cell) for cell in row])
    has_header = bool(args.get("has_header", True))
    fields = rows.pop(0) if has_header and rows else []
    if fields and len(fields) > _MAX_CELLS:
        raise ValidationFailed(f"The CSV header exceeds the {_MAX_CELLS}-cell limit")
    return {"fields": fields, "rows": rows}


def _csv_serialize(args: Mapping[str, Any]) -> dict[str, Any]:
    rows = args["rows"]
    if not isinstance(rows, list):
        raise ValidationFailed("The rows argument must be an array of arrays of strings")
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=_csv_delimiter(args), lineterminator="\n")
    fields = args.get("fields")
    if fields:
        if not isinstance(fields, list):
            raise ValidationFailed("The fields argument must be an array of strings")
        writer.writerow([str(field) for field in fields])
    for row in rows:
        if not isinstance(row, list):
            raise ValidationFailed("The rows argument must be an array of arrays of strings")
        writer.writerow([str(cell) for cell in row])
    text = buffer.getvalue()
    if len(text.encode("utf-8")) > _MAX_TEXT_BYTES:
        raise ValidationFailed(
            f"The serialized CSV exceeds the {_MAX_TEXT_BYTES}-byte limit of csv.serialize"
        )
    return {"text": text}


# -------------------------------------------------------------------- XML ---


def _xml_to_node(element: ET.Element, depth: int = 0) -> dict[str, Any]:
    if depth > _MAX_XML_DEPTH:
        raise ValidationFailed(f"The XML document exceeds the {_MAX_XML_DEPTH}-level nesting limit")
    return {
        "tag": element.tag,
        "attributes": {str(key): str(value) for key, value in element.attrib.items()},
        "text": element.text,
        "children": [_xml_to_node(child, depth + 1) for child in element],
    }


def _xml_parse(args: Mapping[str, Any]) -> dict[str, Any]:
    text = str(args["text"])
    if _DTD_MARKERS.search(text):
        # Honest, documented restriction: DTDs and entities are refused
        # outright (XXE and billion-laughs protection, arch. 17 §4).
        raise ValidationFailed(
            "xml.parse refuses documents containing a DTD or entity declaration "
            "(known XML attack surface; the restriction is deliberate)"
        )
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValidationFailed(f"The text argument is not well-formed XML: {error}") from error
    return {"node": _xml_to_node(root)}


def _node_to_element(node: Mapping[str, Any], depth: int = 0) -> ET.Element:
    if not isinstance(node, Mapping):
        raise ValidationFailed("The node argument must be an object describing one element")
    if depth > _MAX_XML_DEPTH:
        raise ValidationFailed(f"The node exceeds the {_MAX_XML_DEPTH}-level nesting limit")
    tag = node.get("tag")
    if not isinstance(tag, str) or not tag:
        raise ValidationFailed("Every node must declare a non-blank string tag")
    attributes = node.get("attributes") or {}
    if not isinstance(attributes, Mapping):
        raise ValidationFailed("The node attributes must be an object of strings")
    try:
        element = ET.Element(tag, {str(key): str(value) for key, value in attributes.items()})
    except ValueError as error:
        raise ValidationFailed(f"The node tag {tag!r} is not a valid XML name: {error}") from error
    text = node.get("text")
    if text is not None:
        element.text = str(text)
    children = node.get("children") or []
    if not isinstance(children, list):
        raise ValidationFailed("The node children must be an array of node objects")
    for child in children:
        element.append(_node_to_element(child, depth + 1))
    return element


def _xml_serialize(args: Mapping[str, Any]) -> dict[str, Any]:
    element = _node_to_element(args["node"])
    if args.get("pretty"):
        ET.indent(element)
    try:
        text = ET.tostring(element, encoding="unicode")
    except (ValueError, ET.ParseError) as error:  # pragma: no cover - defensive
        raise ToolError(f"The XML serialization failed: {error}") from error
    if len(text.encode("utf-8")) > _MAX_TEXT_BYTES:
        raise ValidationFailed(
            f"The serialized XML exceeds the {_MAX_TEXT_BYTES}-byte limit of xml.serialize"
        )
    return {"text": text}


# ---------------------------------------------------------------- catalog ---


def build_data_tools() -> list[NativeTool]:
    """The native structured-data tools of the virtual provider ``core``."""
    return [
        NativeTool(
            ToolDefinition(
                name="json.parse",
                version="1.0.0",
                description=(
                    "Parses a JSON document and returns its value. Safe: pure "
                    "text transform, no filesystem or network access."
                ),
                input_schema={
                    "type": "object",
                    "required": ["text"],
                    "properties": {
                        "text": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": _MAX_INPUT_TEXT,
                        }
                    },
                    "additionalProperties": False,
                },
                output_schema={
                    "type": "object",
                    "required": ["value"],
                    "properties": {"value": {}},
                },
                idempotent=True,
                risk="safe",
                audited=False,
                timeout_default=10.0,
            ),
            _json_parse,
        ),
        NativeTool(
            ToolDefinition(
                name="json.serialize",
                version="1.0.0",
                description=(
                    "Serialises a JSON-ready value to text (optional indent). "
                    "Safe: pure text transform, no filesystem or network access."
                ),
                input_schema={
                    "type": "object",
                    "required": ["value"],
                    "properties": {
                        "value": {},
                        "indent": {"type": "integer", "minimum": 0, "maximum": 8},
                    },
                    "additionalProperties": False,
                },
                output_schema={
                    "type": "object",
                    "required": ["text"],
                    "properties": {"text": {"type": "string"}},
                },
                idempotent=True,
                risk="safe",
                audited=False,
                timeout_default=10.0,
            ),
            _json_serialize,
        ),
        NativeTool(
            ToolDefinition(
                name="json.query",
                version="1.0.0",
                description=(
                    "Reads one dot-separated path from a JSON value (object keys "
                    "and array indices only — no expression language). Answers "
                    "found=false when the path does not resolve. Safe."
                ),
                input_schema={
                    "type": "object",
                    "required": ["value", "path"],
                    "properties": {
                        "value": {},
                        "path": {"type": "string", "minLength": 1, "maxLength": 256},
                    },
                    "additionalProperties": False,
                },
                output_schema={
                    "type": "object",
                    "required": ["found"],
                    "properties": {
                        "found": {"type": "boolean"},
                        "value": {},
                    },
                },
                idempotent=True,
                risk="safe",
                audited=False,
                timeout_default=10.0,
            ),
            _json_query,
        ),
        NativeTool(
            ToolDefinition(
                name="csv.parse",
                version="1.0.0",
                description=(
                    "Parses CSV text (RFC 4180) into fields and rows; every cell "
                    "stays a string, no type inference. Safe: pure text transform."
                ),
                input_schema={
                    "type": "object",
                    "required": ["text"],
                    "properties": {
                        "text": {
                            "type": "string",
                            "maxLength": _MAX_INPUT_TEXT,
                        },
                        "delimiter": {"type": "string", "minLength": 1, "maxLength": 1},
                        "has_header": {"type": "boolean"},
                    },
                    "additionalProperties": False,
                },
                output_schema={
                    "type": "object",
                    "required": ["fields", "rows"],
                    "properties": {
                        "fields": {"type": "array", "items": {"type": "string"}},
                        "rows": {
                            "type": "array",
                            "items": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                },
                idempotent=True,
                risk="safe",
                audited=False,
                timeout_default=10.0,
            ),
            _csv_parse,
        ),
        NativeTool(
            ToolDefinition(
                name="csv.serialize",
                version="1.0.0",
                description=(
                    "Serialises string rows (and an optional header) to CSV text. "
                    "Safe: pure text transform."
                ),
                input_schema={
                    "type": "object",
                    "required": ["rows"],
                    "properties": {
                        "rows": {
                            "type": "array",
                            "maxItems": _MAX_ROWS,
                            "items": {
                                "type": "array",
                                "maxItems": _MAX_CELLS,
                                "items": {"type": "string", "maxLength": _MAX_CELLS},
                            },
                        },
                        "fields": {
                            "type": "array",
                            "maxItems": _MAX_CELLS,
                            "items": {"type": "string", "maxLength": _MAX_CELLS},
                        },
                        "delimiter": {"type": "string", "minLength": 1, "maxLength": 1},
                    },
                    "additionalProperties": False,
                },
                output_schema={
                    "type": "object",
                    "required": ["text"],
                    "properties": {"text": {"type": "string"}},
                },
                idempotent=True,
                risk="safe",
                audited=False,
                timeout_default=10.0,
            ),
            _csv_serialize,
        ),
        NativeTool(
            ToolDefinition(
                name="xml.parse",
                version="1.0.0",
                description=(
                    "Parses XML text into a tag/attributes/text/children tree. "
                    "Deliberate security restriction: documents containing a DTD "
                    "or entity declaration are refused (XXE and entity-expansion "
                    "protection). Safe: pure text transform."
                ),
                input_schema={
                    "type": "object",
                    "required": ["text"],
                    "properties": {
                        "text": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": _MAX_INPUT_TEXT,
                        }
                    },
                    "additionalProperties": False,
                },
                output_schema={"type": "object", "required": ["node"]},
                idempotent=True,
                risk="safe",
                audited=False,
                timeout_default=10.0,
            ),
            _xml_parse,
        ),
        NativeTool(
            ToolDefinition(
                name="xml.serialize",
                version="1.0.0",
                description=(
                    "Serialises a tag/attributes/text/children tree to XML text "
                    "(optional pretty-print). Safe: pure text transform."
                ),
                input_schema={
                    "type": "object",
                    "required": ["node"],
                    "properties": {
                        "node": {},
                        "pretty": {"type": "boolean"},
                    },
                    "additionalProperties": False,
                },
                output_schema={
                    "type": "object",
                    "required": ["text"],
                    "properties": {"text": {"type": "string"}},
                },
                idempotent=True,
                risk="safe",
                audited=False,
                timeout_default=10.0,
            ),
            _xml_serialize,
        ),
    ]
