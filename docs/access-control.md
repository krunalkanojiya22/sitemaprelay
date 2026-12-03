# Access control

## Roles

| Action | Operator | Owner | Editor |
|---|---|---|---|
| Provision workspaces; issue and revoke **owner** invitations | yes | no | no |
| View all workspace names and owner counts | yes | no | no |
| View members and invitations | no | yes | no |
| Invite, change roles, remove members, revoke invitations | no | yes | no |
| Add, verify, disable, delete and sync every site in the workspace | no | yes | yes |

Operator is an account flag, not a membership. An operator needs a membership like anyone
else to open a workspace. Editors cover **every** site in their workspace; there are no
per-site assignments in v1.

## Rules enforced by the server

- Signed out: 401. Not a member: 404, the same as a workspace that does not exist.
  Member without the role: 403.
- A workspace always keeps one owner. Changes to memberships and invitations lock the
  workspace row, and the actor's role is checked again under that lock.
- Demoting or removing someone revokes the pending invitations they issued; removal also
  revokes pending invitations to their email.

Members (owner or editor) can view the install panel and run installation checks. Search
under `/api/public/` needs no account: anyone with a site key can search an active
site's indexed pages.

## Authentication

- Passwords: Argon2id, 12 to 128 characters.
- Sessions and invitation and reset tokens are random; only SHA-256 hashes are stored.
- Sessions: HttpOnly, SameSite=Lax cookie; 7 days, or 24 hours idle. Rotated on sign-in,
  revoked on sign-out. In production: `Secure` and the `__Host-` prefix.
- State changes need an allowed `Origin`; signed-in ones also need `X-CSRF-Token`.
- Invitations: one use, 72 hours, bound to email and role. A newer invitation for the same
  email replaces the older. An existing account must be signed in as that email.
- Links carry tokens in the URL fragment, so they do not reach server logs.
- Rate limits per 15 minutes: sign-in 10 per account and address, 100 per account,
  50 per address; invitation and reset endpoints 50 per address.

## Recovery

There is no self-service reset. The operator:

1. Verifies the person through a channel already known to be theirs (not the request itself).
2. Runs `make reset-password EMAIL=… VERIFIED_BY="how it was verified"`.
3. Sends the link (one use, 60 minutes) through that channel.

Using the link changes the password and revokes every session. If the account itself is
compromised, use the link straight away. The note is kept in the audit log.

## Audit

`audit_events` records provisioning, invitation creation, revocation and redemption, role
changes, removals, operator grants, password resets, and site creation, verification,
activation, disabling, deletion, origin, sitemap and hostname changes, and cancelled syncs.
Read it with SQL.
