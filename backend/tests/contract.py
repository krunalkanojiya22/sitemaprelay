"""Validate responses and fixtures against contracts/openapi.yaml."""

from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

CONTRACT_PATH = Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml"
SPEC = yaml.safe_load(CONTRACT_PATH.read_text())
REGISTRY = Registry().with_resource(
    "urn:contract", Resource(contents=SPEC, specification=DRAFT202012)
)
METHODS = ("get", "post", "put", "patch", "delete")


def _validator(schema: dict) -> Draft202012Validator:
    return Draft202012Validator(schema, registry=REGISTRY, format_checker=FormatChecker())


def validate_schema(name: str, body) -> None:
    _validator({"$ref": f"urn:contract#/components/schemas/{name}"}).validate(body)


def validate_response(method: str, template: str, response) -> None:
    operation = SPEC["paths"][template][method.lower()]
    declared = operation["responses"].get(str(response.status_code))
    assert declared, f"{method} {template}: status {response.status_code} is not in the contract"
    if "$ref" in declared:
        declared = SPEC["components"]["responses"][declared["$ref"].rsplit("/", 1)[1]]
    if "content" not in declared:
        assert response.content == b""
        return
    if "text/markdown" in declared["content"]:
        assert response.headers["content-type"] == "text/markdown; charset=utf-8"
        return
    ref = declared["content"]["application/json"]["schema"]["$ref"]
    validate_schema(ref.rsplit("/", 1)[1], response.json())


def contract_operations() -> set[tuple[str, str]]:
    return {(m.upper(), p) for p, item in SPEC["paths"].items() for m in item if m in METHODS}
