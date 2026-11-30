from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app import identity
from app.dns import DnsUnavailable
from app.main import create_app
from app.models import AuditEvent, Site, SiteHost, SyncRun
from tests.fakeweb import SITE, SITES
from tests.helpers import Api, error_code
from tests.test_invitations import race

VERIFY = "/hosts/{host_id}/verify"


def runs(db, site_id):
    db.expire_all()
    return db.scalars(select(SyncRun).where(SyncRun.site_id == site_id)).all()


def test_registration_starts_pending_with_a_dns_challenge(site, db):
    s = site(verify=False)
    detail = s.detail()
    assert detail["site"]["status"] == "pending_verification"
    assert detail["site"]["site_key"].startswith("sk_")
    [host] = detail["hosts"]
    assert host["challenge"]["record_name"] == "_sitemaprelay.docs.example.com"
    assert host["challenge"]["record_value"].startswith("sitemaprelay-verification=")
    assert runs(db, s.id) == []
    assert error_code(s.call("post", "/syncs")) == "invalid_state"


@pytest.mark.parametrize(
    "body,code",
    [
        ({"origin": "http://example.com"}, "invalid_origin"),
        ({"origin": "https://127.0.0.1"}, "invalid_origin"),
        ({"origin": "https://localhost"}, "invalid_origin"),
        (
            {"origin": "https://a.example.com", "sitemap_url": "https://other.example/s.xml"},
            "invalid_sitemap_url",
        ),
    ],
)
def test_refused_registrations(tenant, body, code):
    t = tenant()
    response = t.owner.call("post", SITES, workspace_id=t.id, json=body)
    assert response.status_code == 422 and error_code(response) == code


def test_duplicate_within_a_workspace(site):
    s = site(verify=False)
    again = s.workspace.owner.call(
        "post", SITES, workspace_id=s.workspace.id, json={"origin": s.origin.upper()}
    )
    assert error_code(again) == "site_exists"


def test_verification_activates_and_queues_exactly_one_run(site, db):
    s = site(verify=False)
    host_id = s.publish_challenge()
    path = (SITE + VERIFY).format(workspace_id=s.workspace.id, site_id=s.id, host_id=host_id)
    results = race(
        4,
        lambda _: s.workspace.owner.client.post(
            path, headers={"x-csrf-token": s.workspace.owner.csrf}
        ),
    )
    assert [r.status_code for r in results] == [200] * 4
    detail = s.detail()
    assert detail["site"]["status"] == "active" and detail["next_sync_at"]
    assert detail["hosts"][0]["challenge"] is None
    assert [(r.trigger, r.status) for r in runs(db, s.id)] == [("initial", "queued")]
    audited = db.scalars(select(AuditEvent.action)).all()
    assert audited.count("site.activated") == 1


@pytest.mark.parametrize("proof", ["missing", "wrong-value", "wrong-host", "expired"])
def test_bad_proof_does_not_activate(site, web, db, proof):
    s = site(verify=False)
    [host] = s.detail()["hosts"]
    name, value = host["challenge"]["record_name"], host["challenge"]["record_value"]
    if proof == "wrong-value":
        web.txt[name] = ["sitemaprelay-verification=nope"]
    elif proof == "wrong-host":
        web.txt["_sitemaprelay.example.com"] = [value]
    elif proof == "expired":
        web.txt[name] = [value]
        db.execute(update(SiteHost).values(expires_at=identity.now() - timedelta(seconds=1)))
        db.commit()
    response = s.call("post", VERIFY, host_id=host["id"])
    expected = "challenge_expired" if proof == "expired" else "verification_failed"
    assert error_code(response) == expected
    assert s.detail()["site"]["status"] == "pending_verification"
    assert runs(db, s.id) == []


def test_renewing_replaces_the_challenge(site):
    s = site(verify=False)
    host_id = s.publish_challenge()
    old = s.detail()["hosts"][0]["challenge"]["record_value"]
    renewed = s.call("post", "/hosts/{host_id}/challenge", host_id=host_id).json()
    assert renewed["hosts"][0]["challenge"]["record_value"] != old
    assert error_code(s.call("post", VERIFY, host_id=host_id)) == "verification_failed"
    s.verify()


def test_dns_failure_and_activation_switch(site, app, settings):
    s = site(verify=False)
    host_id = s.publish_challenge()

    def broken(name):
        raise DnsUnavailable()

    working = app.state.txt_lookup
    app.state.txt_lookup = broken
    assert error_code(s.call("post", VERIFY, host_id=host_id)) == "dns_unavailable"
    app.state.txt_lookup = working
    off = create_app(settings.model_copy(update={"activation_enabled": False}))
    client = Api(off)
    client.sign_in(s.workspace.owner_email)
    response = s.call("post", VERIFY, client=client, host_id=host_id)
    assert error_code(response) == "activation_disabled"
    assert s.detail()["site"]["status"] == "pending_verification"


def test_only_one_workspace_can_hold_an_active_origin(site, tenant, db):
    first = site(workspace=tenant("One"))
    second = site(workspace=tenant("Two"), verify=False)
    host_id = second.publish_challenge()
    response = second.call("post", VERIFY, host_id=host_id)
    assert response.status_code == 409 and error_code(response) == "origin_taken"
    assert second.detail()["site"]["status"] == "pending_verification"
    assert runs(db, second.id) == []
    first.call("post", "/disable")
    second.verify()
    assert error_code(first.call("post", "/enable")) == "origin_taken"
    keys = db.scalars(select(Site.site_key)).all()
    assert len(set(keys)) == 2


def test_disable_enable_delete(site, worker, db):
    s = site()
    disabled = s.call("post", "/disable").json()
    assert disabled["site"]["status"] == "disabled" and disabled["next_sync_at"] is None
    assert disabled["latest_sync"]["status"] == "cancelled"
    assert worker.claim() is None
    assert error_code(s.call("post", "/syncs")) == "invalid_state"
    assert error_code(s.call("post", "/disable")) == "invalid_state"
    enabled = s.call("post", "/enable").json()
    assert enabled["site"]["status"] == "active"
    assert enabled["latest_sync"]["trigger"] == "enabled"
    deleted = s.call("delete")
    assert deleted.status_code == 202 and deleted.json()["site"]["status"] == "deleting"
    assert error_code(s.call("post", "/enable")) == "invalid_state"
    assert error_code(s.call("delete")) == "invalid_state"
    assert worker.claim() is None
    actions = set(db.scalars(select(AuditEvent.action)))
    assert {"site.activated", "site.disabled", "site.enabled", "site.deleted"} <= actions


def test_changing_the_origin_requires_new_proof(site):
    s = site()
    old_host = s.detail()["hosts"][0]["id"]
    changed = s.call("patch", json={"origin": "https://new.example.com"}).json()
    assert changed["site"]["status"] == "pending_verification"
    assert changed["site"]["verified_at"] is None
    assert [h["host"] for h in changed["hosts"]] == ["new.example.com"]
    assert changed["hosts"][0]["id"] != old_host
    assert changed["latest_sync"]["status"] == "cancelled"


def test_additional_hosts_need_their_own_proof(site, web):
    s = site()
    added = s.call("post", "/hosts", json={"host": "Blog.Example.com"})
    assert added.status_code == 201
    primary, extra = added.json()["hosts"]
    assert extra["host"] == "blog.example.com" and extra["verified_at"] is None
    # The primary host's record proves nothing about another host.
    web.txt["_sitemaprelay.blog.example.com"] = web.txt[f"_sitemaprelay.{primary['host']}"]
    response = s.call("post", VERIFY, host_id=extra["id"])
    assert error_code(response) == "verification_failed"
    s.verify(extra["id"])
    sitemap = {"sitemap_url": "https://blog.example.com/s.xml"}
    assert s.call("patch", json=sitemap).json()["site"]["sitemap_url"]
    again = s.call("post", "/hosts", json={"host": "blog.example.com"})
    assert error_code(again) == "host_exists"
    gone = s.call("delete", "/hosts/{host_id}", host_id=extra["id"]).json()
    assert len(gone["hosts"]) == 1 and gone["site"]["sitemap_url"] is None
    refused = s.call("delete", "/hosts/{host_id}", host_id=primary["id"])
    assert error_code(refused) == "invalid_state"


def test_host_limit_and_unverified_primary(site, settings):
    s = site(verify=False)
    for i in range(settings.max_hosts_per_site - 1):
        assert s.call("post", "/hosts", json={"host": f"h{i}.example.com"}).status_code == 201
    assert error_code(s.call("post", "/hosts", json={"host": "z.example.com"})) == "host_limit"
    extra = s.detail()["hosts"][1]["id"]
    s.publish_challenge(extra)
    assert error_code(s.call("post", VERIFY, host_id=extra)) == "invalid_state"


def test_manual_sync_is_repeatable_and_cancellable(site):
    s = site()
    again = s.call("post", "/syncs")
    assert again.status_code == 200 and again.json()["trigger"] == "initial"
    run_id = again.json()["id"]
    cancelled = s.call("post", "/syncs/{run_id}/cancel", run_id=run_id)
    assert cancelled.json()["status"] == "cancelled"
    repeat = s.call("post", "/syncs/{run_id}/cancel", run_id=run_id)
    assert error_code(repeat) == "invalid_state"
    fresh = s.call("post", "/syncs")
    assert fresh.status_code == 202 and fresh.json()["trigger"] == "manual"
    history = s.call("get", "/syncs").json()
    assert history["total"] == 2 and history["items"][0]["id"] == fresh.json()["id"]
