"""Two independent workspaces, role enforcement and last-owner protection."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import select

from app.models import AuditEvent
from tests.contract import SPEC
from tests.helpers import PASSWORD, email, error_code

WORKSPACE = "/api/workspaces/{workspace_id}"
MEMBERS = WORKSPACE + "/members"
MEMBER = MEMBERS + "/{user_id}"
INVITES = WORKSPACE + "/invitations"
INVITE = INVITES + "/{invitation_id}"
SITES = WORKSPACE + "/sites"
SITE = SITES + "/{site_id}"
OPERATOR = "/api/operator/workspaces"
OWNER_INVITES = OPERATOR + "/{workspace_id}/owner-invitations"
OWNER_INVITE = OWNER_INVITES + "/{invitation_id}"

WORKSPACE_CALLS = [
    ("get", WORKSPACE, None),
    ("get", WORKSPACE + "/overview", None),
    ("get", MEMBERS, None),
    ("patch", MEMBER, {"role": "editor"}),
    ("delete", MEMBER, None),
    ("get", INVITES, None),
    ("post", INVITES, {"email": "intruder@example.com", "role": "owner"}),
    ("delete", INVITE, None),
    ("get", SITES, None),
    ("post", SITES, {"origin": "https://intruder.example.com"}),
    ("get", SITE, None),
    ("patch", SITE, {"origin": "https://intruder.example.com"}),
    ("delete", SITE, None),
    ("post", SITE + "/disable", None),
    ("post", SITE + "/enable", None),
    ("post", SITE + "/hosts", {"host": "intruder.example.com"}),
    ("delete", SITE + "/hosts/{host_id}", None),
    ("post", SITE + "/hosts/{host_id}/challenge", None),
    ("post", SITE + "/hosts/{host_id}/verify", None),
    ("get", SITE + "/syncs", None),
    ("post", SITE + "/syncs", None),
    ("post", SITE + "/syncs/{run_id}/cancel", None),
    ("get", SITE + "/sources", None),
    ("get", SITE + "/installation", None),
    ("post", SITE + "/installation/check", None),
]
OPERATOR_CALLS = [
    ("get", OPERATOR, None),
    ("post", OPERATOR, {"name": "x", "owner_email": "intruder@example.com"}),
    ("post", OWNER_INVITES, {"email": "intruder@example.com"}),
    ("delete", OWNER_INVITE, None),
]


def test_every_private_route_is_covered_here():
    covered = {(m, p) for m, p, _ in WORKSPACE_CALLS + OPERATOR_CALLS}
    private = {
        (method, path)
        for path, item in SPEC["paths"].items()
        if path.startswith(("/api/workspaces", "/api/operator"))
        for method in item
    }
    assert covered == private


def pending_invite(tenant):
    response = tenant.owner.call(
        "post", INVITES, workspace_id=tenant.id, json={"email": email(), "role": "owner"}
    )
    return response.json()["invitation"]["id"]


def snapshot(tenant):
    calls = [(MEMBERS, {}), (INVITES, {}), (SITES, {})]
    listed = tenant.owner.call("get", SITES, workspace_id=tenant.id).json()["items"]
    for row in listed:
        calls += [(SITE, {"site_id": row["id"]}), (SITE + "/syncs", {"site_id": row["id"]})]
    return [
        tenant.owner.call("get", path, workspace_id=tenant.id, **ids).json() for path, ids in calls
    ]


@pytest.fixture
def two(tenant, join):
    a, b = tenant("Alpha"), tenant("Beta")
    editor, _ = join(b)
    return a, b, editor, pending_invite(b)


@pytest.fixture
def ids(two, site) -> dict:
    """Identifiers of an active site (with a queued sync) owned by the second tenant."""
    handle = site(workspace=two[1])
    detail = handle.detail()
    return {
        "site_id": handle.id,
        "host_id": detail["hosts"][0]["id"],
        "run_id": detail["latest_sync"]["id"],
    }


@pytest.mark.parametrize("method,template,body", WORKSPACE_CALLS)
def test_cross_workspace_access_is_not_found(two, ids, method, template, body):
    a, b, editor, invitation = two
    before = snapshot(b)
    response = a.owner.call(
        method,
        template,
        json=body,
        workspace_id=b.id,
        user_id=editor.user_id,
        invitation_id=invitation,
        **ids,
    )
    assert response.status_code == 404
    # Indistinguishable from a workspace that does not exist.
    ghost = a.owner.call(
        method,
        template,
        json=body,
        workspace_id=uuid.uuid4(),
        user_id=editor.user_id,
        invitation_id=invitation,
        **ids,
    )
    assert ghost.json() == response.json()
    assert snapshot(b) == before


@pytest.mark.parametrize(
    "method,template,body",
    [
        c
        for c in WORKSPACE_CALLS
        if any(key in c[1] for key in ("{user_id}", "{invitation_id}", "{site_id}"))
    ],
)
def test_foreign_ids_inside_my_workspace_are_not_found(two, ids, method, template, body):
    a, b, editor, invitation = two
    before = snapshot(b)
    response = a.owner.call(
        method,
        template,
        json=body,
        workspace_id=a.id,
        user_id=editor.user_id,
        invitation_id=invitation,
        **ids,
    )
    assert response.status_code == 404
    assert snapshot(b) == before


@pytest.mark.parametrize("method,template,body", WORKSPACE_CALLS + OPERATOR_CALLS)
def test_signed_out_callers_get_nothing(two, ids, api, method, template, body):
    _, b, editor, invitation = two
    response = api().call(
        method,
        template,
        json=body,
        workspace_id=b.id,
        user_id=editor.user_id,
        invitation_id=invitation,
        **ids,
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    "method,template,body",
    [
        c
        for c in WORKSPACE_CALLS
        if c[1] not in (WORKSPACE, WORKSPACE + "/overview") and not c[1].startswith(SITES)
    ],
)
def test_editors_cannot_manage_membership(two, ids, method, template, body):
    _, b, editor, invitation = two
    before = snapshot(b)
    response = editor.call(
        method,
        template,
        json=body,
        workspace_id=b.id,
        user_id=b.owner.user_id,
        invitation_id=invitation,
        **ids,
    )
    assert response.status_code == 403 and error_code(response) == "forbidden"
    assert snapshot(b) == before


def test_editors_read_workspace_and_sites(two):
    _, b, editor, _ = two
    assert editor.call("get", WORKSPACE, workspace_id=b.id).json()["role"] == "editor"
    assert editor.call("get", SITES, workspace_id=b.id).json()["items"] == []
    assert editor.call("get", WORKSPACE + "/overview", workspace_id=b.id).json()["sites"] == []
    created = editor.call(
        "post", SITES, workspace_id=b.id, json={"origin": "https://by-editor.example.com"}
    )
    assert created.status_code == 201


def test_lists_never_mix_workspaces(two):
    a, b, _, _ = two
    for template in (MEMBERS, INVITES):
        mine = a.owner.call("get", template, workspace_id=a.id).json()
        theirs = b.owner.call("get", template, workspace_id=b.id).json()
        assert mine["total"] == 1
        assert {i["email"] for i in mine["items"]}.isdisjoint(i["email"] for i in theirs["items"])
    session = a.owner.call("get", "/api/auth/session").json()
    assert [m["workspace"]["id"] for m in session["memberships"]] == [a.id]


@pytest.mark.parametrize("method,template,body", OPERATOR_CALLS)
def test_owners_are_not_operators(two, method, template, body):
    _, b, _, invitation = two
    response = b.owner.call(
        method, template, json=body, workspace_id=b.id, invitation_id=invitation
    )
    assert response.status_code == 403


def test_operator_provisions_but_is_not_a_member(operator, tenant):
    t = tenant()
    assert operator.call("get", MEMBERS, workspace_id=t.id).status_code == 404
    listed = operator.call("get", OPERATOR).json()["items"]
    assert listed[0]["owner_count"] == 1


def test_operator_manages_owner_invitations_only(operator, tenant):
    t = tenant()
    issued = operator.call("post", OWNER_INVITES, workspace_id=t.id, json={"email": email()})
    assert issued.status_code == 201
    ids = {"workspace_id": t.id, "invitation_id": issued.json()["invitation"]["id"]}
    assert operator.call("delete", OWNER_INVITE, **ids).status_code == 204
    editor_invite = t.owner.call(
        "post", INVITES, workspace_id=t.id, json={"email": email(), "role": "editor"}
    ).json()["invitation"]["id"]
    refused = operator.call("delete", OWNER_INVITE, workspace_id=t.id, invitation_id=editor_invite)
    assert refused.status_code == 404


def test_last_owner_is_protected(tenant, join):
    t = tenant()
    join(t)
    me = {"workspace_id": t.id, "user_id": t.owner.user_id}
    demote = t.owner.call("patch", MEMBER, json={"role": "editor"}, **me)
    assert demote.status_code == 409 and error_code(demote) == "last_owner"
    assert error_code(t.owner.call("delete", MEMBER, **me)) == "last_owner"
    assert t.owner.call("patch", MEMBER, json={"role": "owner"}, **me).status_code == 200


@pytest.mark.parametrize("method", ["patch", "delete"])
def test_owners_cannot_remove_each_other_simultaneously(tenant, join, method):
    t = tenant()
    other, _ = join(t, "owner")
    barrier = Barrier(2)
    body = {"role": "editor"} if method == "patch" else None

    def act(pair):
        actor, target = pair
        barrier.wait(timeout=10)
        return actor.call(method, MEMBER, json=body, workspace_id=t.id, user_id=target.user_id)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(act, [(t.owner, other), (other, t.owner)]))
    codes = sorted(r.status_code for r in results)
    assert codes[0] in (200, 204)
    assert codes[1] in (403, 404, 409)  # the loser has lost authority
    survivor = t.owner if results[0].status_code < 300 else other
    members = survivor.call("get", MEMBERS, workspace_id=t.id).json()["items"]
    assert [m["role"] for m in members].count("owner") == 1


def test_removal_takes_effect_at_once_and_is_audited(tenant, join, db):
    t = tenant()
    editor, address = join(t)
    removed = t.owner.call("delete", MEMBER, workspace_id=t.id, user_id=editor.user_id)
    assert removed.status_code == 204
    assert editor.call("get", SITES, workspace_id=t.id).status_code == 404
    assert editor.call("get", "/api/auth/session").json()["memberships"] == []
    actions = db.scalars(select(AuditEvent.action).where(AuditEvent.workspace_id == t.id)).all()
    assert {
        "workspace.provisioned",
        "invitation.created",
        "invitation.redeemed",
        "member.removed",
    } <= set(actions)


@pytest.mark.parametrize("method", ["patch", "delete"])
def test_losing_ownership_revokes_issued_invitations(tenant, join, api, method):
    t = tenant()
    second, _ = join(t, "owner")
    link = second.call(
        "post", INVITES, workspace_id=t.id, json={"email": email(), "role": "owner"}
    ).json()["invite_url"]
    body = {"role": "editor"} if method == "patch" else None
    t.owner.call(method, MEMBER, json=body, workspace_id=t.id, user_id=second.user_id)
    response = api().redeem(link, display_name="Late", password=PASSWORD)
    assert error_code(response) == "invite_revoked"


def test_pagination(tenant, join):
    t = tenant()
    join(t)
    join(t)
    page = t.owner.call("get", MEMBERS, workspace_id=t.id, query={"limit": 2, "offset": 2}).json()
    assert (page["total"], page["limit"], page["offset"], len(page["items"])) == (3, 2, 2, 1)
    assert t.owner.call("get", MEMBERS, workspace_id=t.id, query={"limit": 101}).status_code == 422
