import os

os.environ.setdefault(
    "DATABASE_URL",
    os.environ.get(
        "TEST_DATABASE_URL", "postgresql+psycopg://test:test@127.0.0.1:55432/sitemaprelay_test"
    ),
)
os.environ["APP_ENV"] = "test"
os.environ["PUBLIC_ORIGIN"] = "http://testserver"

from dataclasses import dataclass

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_engine
from app.main import create_app
from app.models import User
from app.schema_state import BACKEND_DIR
from app.security import hash_password
from tests.helpers import PASSWORD, Api, email


@pytest.fixture(scope="session")
def migrated():
    engine = get_engine()
    if not engine.url.database.endswith("_test"):
        raise RuntimeError("tests wipe the database; its name must end in _test")
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    yield engine


@pytest.fixture
def settings() -> Settings:
    return get_settings().model_copy(update={"auth_limit_per_ip": 10_000})


@pytest.fixture
def clean(migrated):
    with migrated.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE users, workspaces, memberships, sessions, invitations, "
                "password_resets, audit_events, auth_attempts"
            )
        )
    return migrated


@pytest.fixture
def app(clean, settings):
    return create_app(settings)


@pytest.fixture
def api(app):
    return lambda: Api(app)


@pytest.fixture
def db(clean):
    with Session(clean, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def operator(api, db):
    address = email("operator")
    db.add(
        User(
            email=address,
            display_name="Operator",
            password_hash=hash_password(PASSWORD),
            is_operator=True,
        )
    )
    db.commit()
    client = api()
    assert client.sign_in(address).status_code == 200
    return client


@dataclass
class Tenant:
    id: str
    owner: Api
    owner_email: str
    invite_url: str


@pytest.fixture
def tenant(api, operator):
    def make(name: str = "Workspace") -> Tenant:
        address = email("owner")
        created = operator.call(
            "post",
            "/api/operator/workspaces",
            json={"name": name, "owner_email": address},
        )
        assert created.status_code == 201
        url = created.json()["invite_url"]
        owner = api()
        assert owner.redeem(url, display_name="Owner", password=PASSWORD).status_code == 200
        return Tenant(created.json()["workspace"]["id"], owner, address, url)

    return make


@pytest.fixture
def join(api):
    """Invite a new person into a tenant and return their signed-in client."""

    def make(workspace: Tenant, role: str = "editor"):
        address = email(role)
        issued = workspace.owner.call(
            "post",
            "/api/workspaces/{workspace_id}/invitations",
            workspace_id=workspace.id,
            json={"email": address, "role": role},
        )
        assert issued.status_code == 201
        client = api()
        redeemed = client.redeem(
            issued.json()["invite_url"], display_name=role.title(), password=PASSWORD
        )
        assert redeemed.status_code == 200
        return client, address

    return make
