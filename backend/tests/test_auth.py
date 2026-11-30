from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app import cli, identity
from app.main import create_app
from app.models import AuditEvent, User, UserSession
from app.security import hash_token
from tests.helpers import PASSWORD, Api, email, error_code, token_of

SESSION = "/api/auth/session"
SIGN_IN = "/api/auth/sign-in"
SIGN_OUT = "/api/auth/sign-out"
COOKIE = "sr_session"


def test_sign_in_stores_only_hashes_and_sets_a_safe_cookie(tenant, api, db):
    t = tenant()
    client = api()
    response = client.sign_in(t.owner_email.upper())
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "secure" not in cookie
    token = client.client.cookies[COOKIE]
    assert db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    assert not db.scalar(select(UserSession).where(UserSession.token_hash == token))
    user = db.scalar(select(User).where(User.email == t.owner_email))
    assert user.password_hash.startswith("$argon2id$")


def test_production_cookie_is_secure(clean, settings, db):
    secure = settings.model_copy(
        update={"app_env": "production", "public_origin": "https://testserver"}
    )
    address = email()
    cli.main(["provision-workspace", "--name", "x", "--owner-email", address])
    client = Api(create_app(secure))
    client.client.base_url = "https://testserver"
    client.client.headers["origin"] = "https://testserver"
    db.add(User(email=email("p"), display_name="P", password_hash=identity.hash_password(PASSWORD)))
    db.commit()
    person = db.scalar(select(User))
    response = client.sign_in(person.email)
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-sr_session=") and "Secure" in cookie


def test_wrong_password_and_unknown_account_look_identical(tenant, api):
    t = tenant()
    wrong = api().sign_in(t.owner_email, "not the password")
    unknown = api().sign_in(email(), "not the password")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_sign_in_rotates_the_session(tenant, api):
    t = tenant()
    old = t.owner.client.cookies[COOKIE]
    assert t.owner.sign_in(t.owner_email).status_code == 200
    assert t.owner.client.cookies[COOKIE] != old
    replay = api()
    replay.client.cookies.set(COOKIE, old)
    assert replay.call("get", SESSION).status_code == 401


def test_sign_out_revokes_the_session(tenant, api):
    t = tenant()
    token = t.owner.client.cookies[COOKIE]
    assert t.owner.call("post", SIGN_OUT).status_code == 204
    replay = api()
    replay.client.cookies.set(COOKIE, token)
    assert replay.call("get", SESSION).status_code == 401


@pytest.mark.parametrize(
    "column,age", [("expires_at", timedelta(seconds=1)), ("last_seen_at", timedelta(hours=25))]
)
def test_expired_and_idle_sessions_are_refused(tenant, db, column, age):
    t = tenant()
    db.execute(update(UserSession).values({column: identity.now() - age}))
    db.commit()
    assert t.owner.call("get", SESSION).status_code == 401


def test_state_changes_need_csrf_and_an_allowed_origin(tenant):
    t = tenant()
    missing = t.owner.call("post", SIGN_OUT, headers={"x-csrf-token": ""})
    wrong = t.owner.call("post", SIGN_OUT, headers={"x-csrf-token": "0" * 64})
    assert error_code(missing) == error_code(wrong) == "csrf_failed"
    foreign = t.owner.call("post", SIGN_OUT, headers={"origin": "https://evil.example"})
    assert error_code(foreign) == "origin_not_allowed"
    del t.owner.client.headers["origin"]
    assert error_code(t.owner.call("post", SIGN_OUT)) == "origin_not_allowed"
    assert t.owner.call("get", SESSION).status_code == 200


def test_sign_in_is_rate_limited(tenant, api, settings):
    t = tenant()
    client = api()
    for _ in range(settings.auth_limit_per_account):
        assert client.sign_in(t.owner_email, "wrong password").status_code == 401
    blocked = client.sign_in(t.owner_email)
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0


def test_token_endpoints_are_rate_limited(clean, settings):
    client = Api(create_app(settings.model_copy(update={"auth_limit_per_ip": 3})))
    codes = [
        client.call("post", "/api/invitations/preview", json={"token": "guess"}).status_code
        for _ in range(4)
    ]
    assert codes == [404, 404, 404, 429]


def test_validation_errors_do_not_echo_secrets(api):
    response = api().call("post", SIGN_IN, json={"email": "bad", "password": "s3cret-value"})
    assert response.status_code == 422
    assert "s3cret-value" not in response.text


def reset_link(capsys, address: str) -> str:
    capsys.readouterr()
    cli.main(["reset-password", "--email", address, "--verified-by", "video call"])
    return capsys.readouterr().out.strip().splitlines()[-1]


def test_password_reset_revokes_sessions_and_works_once(tenant, api, capsys, db):
    t = tenant()
    other_device = api()
    other_device.sign_in(t.owner_email)
    first = reset_link(capsys, t.owner_email)
    link = reset_link(capsys, t.owner_email)
    new = "a completely new password"

    def use(url):
        return api().call(
            "post", "/api/password-reset", json={"token": token_of(url), "password": new}
        )

    assert error_code(use(first)) == "reset_invalid"  # superseded
    assert t.owner.call("get", SESSION).status_code == 200  # issuing changes nothing yet
    assert use(link).status_code == 204
    assert t.owner.call("get", SESSION).status_code == 401
    assert other_device.call("get", SESSION).status_code == 401
    assert api().sign_in(t.owner_email).status_code == 401
    assert api().sign_in(t.owner_email, new).status_code == 200
    assert error_code(use(link)) == "reset_invalid"
    issued = db.scalars(
        select(AuditEvent).where(AuditEvent.action == "password_reset.issued")
    ).first()
    assert issued.details["verified_by"] == "video call"


def test_expired_reset_link_is_refused(tenant, api, capsys, db):
    t = tenant()
    link = reset_link(capsys, t.owner_email)
    db.execute(
        update(identity.PasswordReset).values(expires_at=identity.now() - timedelta(seconds=1))
    )
    db.commit()
    response = api().call(
        "post",
        "/api/password-reset",
        json={"token": token_of(link), "password": "another new password"},
    )
    assert error_code(response) == "reset_invalid"


def test_bootstrap_operator_only_once(clean, api, monkeypatch, db):
    import io

    def run(address, *extra):
        monkeypatch.setattr("sys.stdin", io.StringIO(PASSWORD + "\n"))
        cli.main(["bootstrap-operator", "--email", address, "--password-stdin", *extra])

    first, second = email(), email()
    run(first)
    assert api().sign_in(first).json()["user"]["is_operator"] is True
    with pytest.raises(SystemExit):
        run(second)
    run(second, "--additional")
    assert len(db.scalars(select(User).where(User.is_operator)).all()) == 2
