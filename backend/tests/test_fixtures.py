import json

import pytest

from tests.contract import CONTRACT_PATH, validate_schema

FIXTURES = sorted((CONTRACT_PATH.parent / "fixtures").glob("*.json"))


def test_fixtures_exist():
    assert FIXTURES


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_fixture_matches_contract(path):
    # File name: <SchemaName>.<case>.json
    validate_schema(path.name.split(".")[0], json.loads(path.read_text()))
