from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from sqlalchemy import func, select, update

from app import identity
from app.main import create_app
from app.models import AuditEvent, Invitation, Membership
from app.security import hash_token
from tests.helpers import PASSWORD, Api, email, error_code, token_of

INVITES = "/api/workspaces/{workspace_id}/invitations"
INVITE = "/api/workspaces/{workspace_id}/invitations/{invitation_id}"
PREVIEW = "/api/invitations/preview"
NEW = {"display_name": "New Person", "password": PASSWORD}


def invite(tenant, address, role="editor"):
    response = tenant.owner.call(
        "post", INVITES, workspace_id=tenant.id, json={"email": address, "role": role}
    )
    assert response.status_code == 201, response.text
    return response.json()


def preview(client, url):
    return client.call("post", PREVIEW, json={"token": token_of(url)})


def test_invitation_is_hashed_and_bound_to_email_and_role(tenant, api, db):
    t = tenant("Acme")
    address = email()
    issued = invite(t, address.upper(), "editor")
    token = token_of(issued["invite_url"])
    assert db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))
    assert not db.scalar(select(Invitation).where(Invitation.token_hash == token))
    shown = preview(api(), issued["invite_url"]).json()
    assert (shown["email"], shown["role"], shown["workspace_name"]) == (address, "editor", "Acme")
    # The caller cannot choose another email or role.
    forged = api().redeem(issued["invite_url"], role="owner", **NEW)
    assert forged.status_code == 422
    session = api().redeem(issued["invite_url"], **NEW).json()
    assert session["user"]["email"] == address
    assert session["memberships"][0]["role"] == "editor"


def test_invitation_works_once(tenant, api):
    t = tenant()
    again = api().redeem(t.invite_url, **NEW)
    assert again.status_code == 410 and error_code(again) == "invite_used"


def test_expired_invitation(tenant, api, db):
    t = tenant()
    issued = invite(t, email())
    db.execute(
        update(Invitation)
        .where(Invitation.id == issued["invitation"]["id"])
        .values(expires_at=identity.now() - timedelta(seconds=1))
    )
    db.commit()
    assert error_code(preview(api(), issued["invite_url"])) == "invite_expired"
    assert error_code(api().redeem(issued["invite_url"], **NEW)) == "invite_expired"
    listed = t.owner.call("get", INVITES, workspace_id=t.id).json()["items"]
    assert "expired" in [i["status"] for i in listed]


def test_revoked_and_superseded_invitations(tenant, api):
    t = tenant()
    address = email()
    first = invite(t, address)
    second = invite(t, address)
    assert error_code(api().redeem(first["invite_url"], **NEW)) == "invite_revoked"
    path = {"workspace_id": t.id, "invitation_id": second["invitation"]["id"]}
    assert t.owner.call("delete", INVITE, **path).status_code == 204
    assert error_code(api().redeem(second["invite_url"], **NEW)) == "invite_revoked"
    assert error_code(t.owner.call("delete", INVITE, **path)) == "invite_not_pending"


def test_unknown_token(api):
    assert error_code(api().redeem("http://x/invite#token=nope", **NEW)) == "invite_not_found"


def test_new_account_needs_name_and_password(tenant, api):
    t = tenant()
    issued = invite(t, email())
    assert api().redeem(issued["invite_url"]).status_code == 422
    short = api().redeem(issued["invite_url"], display_name="X", password="short")
    assert short.status_code == 422
    assert api().redeem(issued["invite_url"], **NEW).status_code == 200


def test_existing_account_must_authenticate_as_the_invited_identity(tenant, api, join):
    first, second = tenant("One"), tenant("Two")
    person, address = join(first)
    url = invite(second, address)["invite_url"]
    assert preview(api(), url).json()["account_exists"] is True
    # Knowing the link is not enough, even when sending a new password.
    assert error_code(api().redeem(url, **NEW)) == "sign_in_required"
    assert error_code(second.owner.redeem(url)) == "wrong_account"
    no_csrf = person.call(
        "post",
        "/api/invitations/redeem",
        json={"token": token_of(url)},
        headers={"x-csrf-token": ""},
    )
    assert error_code(no_csrf) == "csrf_failed"
    session = person.redeem(url).json()
    assert {m["workspace"]["id"] for m in session["memberships"]} == {first.id, second.id}
    assert api().sign_in(address).status_code == 200  # password unchanged


def test_members_cannot_be_invited_again(tenant, join):
    t = tenant()
    _, address = join(t)
    response = t.owner.call(
        "post", INVITES, workspace_id=t.id, json={"email": address, "role": "owner"}
    )
    assert error_code(response) == "already_member"


def race(count, action):
    barrier = Barrier(count)

    def run(index):
        barrier.wait(timeout=10)
        return action(index)

    with ThreadPoolExecutor(count) as pool:
        return list(pool.map(run, range(count)))


def test_simultaneous_redemption_creates_one_membership(tenant, api, db):
    t = tenant()
    issued = invite(t, email())
    clients = [api() for _ in range(6)]
    results = race(6, lambda i: clients[i].redeem(issued["invite_url"], **NEW))
    assert sorted(r.status_code for r in results) == [200] + [410] * 5
    count = db.scalar(
        select(func.count()).select_from(Membership).where(Membership.workspace_id == t.id)
    )
    assert count == 2
    redeemed = db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(AuditEvent.action == "invitation.redeemed", AuditEvent.workspace_id == t.id)
    )
    assert redeemed == 2


def test_same_new_email_redeeming_two_workspaces_at_once(tenant, api):
    tenants = [tenant("One"), tenant("Two")]
    address = email()
    urls = [invite(t, address)["invite_url"] for t in tenants]
    clients = [api(), api()]
    results = race(2, lambda i: clients[i].redeem(urls[i], **NEW))
    codes = sorted(r.status_code for r in results)
    # One creates the account; the other is told to sign in (or that it now exists).
    assert codes[0] == 200 and codes[1] in (401, 409)


def test_concurrent_invitations_leave_one_pending(tenant, api):
    t = tenant()
    address = email()
    results = race(
        4,
        lambda _: t.owner.client.post(
            INVITES.format(workspace_id=t.id),
            json={"email": address, "role": "editor"},
            headers={"x-csrf-token": t.owner.csrf},
        ),
    )
    assert [r.status_code for r in results] == [201] * 4
    listed = t.owner.call("get", INVITES, workspace_id=t.id).json()["items"]
    mine = [i for i in listed if i["email"] == address]
    assert sorted(i["status"] for i in mine) == ["pending"] + ["revoked"] * 3


def test_invitations_can_be_disabled(tenant, settings):
    t = tenant()
    issued = invite(t, email())
    off = create_app(settings.model_copy(update={"invites_enabled": False}))
    owner = Api(off)
    assert owner.sign_in(t.owner_email).status_code == 200
    created = owner.call(
        "post", INVITES, workspace_id=t.id, json={"email": email(), "role": "editor"}
    )
    assert created.status_code == 503 and error_code(created) == "invites_disabled"
    assert error_code(Api(off).redeem(issued["invite_url"], **NEW)) == "invites_disabled"
    # Revocation keeps working while a fault is being resolved.
    revoked = owner.call(
        "delete", INVITE, workspace_id=t.id, invitation_id=issued["invitation"]["id"]
    )
    assert revoked.status_code == 204
