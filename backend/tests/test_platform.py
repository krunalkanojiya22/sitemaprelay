import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from openapi_spec_validator import validate as validate_openapi
from sqlalchemy import create_engine, text

from app.config import Settings
from app.db import Base
from app.main import create_app
from app.schema_state import check_readiness, expected_revision
from tests.contract import SPEC, contract_operations, validate_response


@pytest.fixture
def static_dir(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>spa</title>")
    (tmp_path / "assets" / "app.js").write_text("1")
    return tmp_path


@pytest.fixture
def client(migrated, settings, static_dir):
    with TestClient(create_app(settings.model_copy(update={"static_dir": static_dir}))) as c:
        yield c


def test_contract_is_valid_openapi():
    validate_openapi(SPEC)


def test_health_and_readiness(client):
    for path in ("/healthz", "/readyz"):
        response = client.get(path)
        assert response.status_code == 200
        validate_response("get", path, response)
        assert response.headers["cache-control"] == "no-store"


def test_not_ready_when_schema_is_behind(client, migrated):
    head = expected_revision()
    with migrated.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = 'old'"))
    try:
        response = client.get("/readyz")
        assert response.status_code == 503
        checks = response.json()["checks"]
        assert (checks["database"], checks["schema"]) == ("ok", "unavailable")
        validate_response("get", "/readyz", response)
    finally:
        with migrated.begin() as conn:
            conn.execute(text("UPDATE alembic_version SET version_num = :v"), {"v": head})


def test_not_ready_when_database_is_down():
    engine = create_engine(
        "postgresql+psycopg://x:x@127.0.0.1:1/x_test", connect_args={"connect_timeout": 1}
    )
    assert check_readiness(engine) == (False, False)


def test_spa_fallback_serves_client_routes(client):
    for path in ("/", "/sign-in", "/w/123/members"):
        response = client.get(path)
        assert response.status_code == 200
        assert "spa" in response.text


@pytest.mark.parametrize(
    "path",
    [
        "/api",
        "/api/",
        "/api/unknown",
        "/API/unknown",
        "/.well-known/search",
        "/.well-known",
        "/healthz/x",
        "/readyz/x",
        "/assets/missing.js",
        "/%2e%77ell-known/search",
    ],
)
def test_spa_fallback_never_answers_server_paths(client, path):
    response = client.get(path)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_traversal_stays_inside_static_dir(client, static_dir):
    (static_dir.parent / "secret.txt").write_text("secret")
    assert "secret" not in client.get("/..%2fsecret.txt").text


def test_large_bodies_are_rejected(client):
    response = client.post("/api/anything", content=b"x" * 70_000)
    assert response.status_code == 413


def test_routes_match_the_contract(settings):
    schema = create_app(settings).openapi()
    served = {(m.upper(), p) for p, item in schema["paths"].items() for m in item}
    assert served == contract_operations()


def test_request_bodies_match_the_contract(settings):
    served = create_app(settings).openapi()
    for path, item in SPEC["paths"].items():
        for method, operation in item.items():
            if "requestBody" not in operation:
                continue
            ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
            declared = SPEC["components"]["schemas"][ref.rsplit("/", 1)[1]]
            body = served["paths"][path][method]["requestBody"]["content"]["application/json"]
            actual = served["components"]["schemas"][body["schema"]["$ref"].rsplit("/", 1)[1]]
            assert set(actual["properties"]) == set(declared["properties"]), path
            assert set(actual.get("required", [])) == set(declared.get("required", [])), path


def test_models_match_migrations(migrated):
    with migrated.connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []


def test_production_requires_https():
    with pytest.raises(ValueError):
        Settings(app_env="production", public_origin="http://example.com")
    secure = Settings(app_env="production", public_origin="https://example.com")
    assert secure.secure_cookies and secure.session_cookie.startswith("__Host-")
