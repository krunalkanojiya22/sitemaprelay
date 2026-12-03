"""Operator commands. Anyone able to run these already controls the deployment."""

import argparse
import getpass
import json
import sys

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import identity, installation, schemas
from app.config import get_settings
from app.crawl.fetch import Fetcher
from app.db import get_engine
from app.embeddings import Embedder
from app.errors import ApiError
from app.evaluate import evaluate
from app.localproof import local_fetcher
from app.models import Site, User
from app.security import hash_password, normalize_email


def _checked(kind, value: str, label: str) -> str:
    try:
        return TypeAdapter(kind).validate_python(value)
    except ValidationError as exc:
        raise SystemExit(f"invalid {label}: {exc.errors()[0]['msg']}") from None


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        password = getpass.getpass("Password (12+ characters): ")
        if password != getpass.getpass("Repeat password: "):
            raise SystemExit("passwords do not match")
    return _checked(schemas.NewPassword, password, "password")


def bootstrap_operator(db: Session, args) -> None:
    email = normalize_email(_checked(schemas.Email, args.email, "email"))
    existing = db.scalar(select(User).where(User.is_operator).limit(1))
    if existing and not args.additional:
        raise SystemExit("an operator already exists; pass --additional to add another")
    user = identity.find_user(db, email, lock=True)
    if user:
        if not args.additional:
            raise SystemExit("that account already exists; pass --additional to promote it")
        user.is_operator = True
    else:
        name = _checked(schemas.Name, args.display_name, "display name")
        password = _read_password(args.password_stdin)
        user = User(
            email=email,
            display_name=name,
            password_hash=hash_password(password),
            is_operator=True,
        )
        db.add(user)
        db.flush()
    identity.audit(db, None, "operator.granted", user_id=str(user.id))
    db.commit()
    print(f"operator ready: {email}")


def provision_workspace(db: Session, args) -> None:
    name = _checked(schemas.Name, args.name, "name")
    email = _checked(schemas.Email, args.owner_email, "email")
    workspace, invitation, url = identity.provision_workspace(db, get_settings(), None, name, email)
    db.commit()
    print(f"workspace {workspace.id} created")
    print(f"one-time owner invite for {invitation.email} (shown once):\n{url}")


def reset_password(db: Session, args) -> None:
    verified_by = args.verified_by.strip()
    if not verified_by:
        raise SystemExit("--verified-by must describe how you verified the person")
    user = identity.find_user(db, args.email, lock=True)
    if not user:
        raise SystemExit("no account with that email")
    url = identity.issue_password_reset(db, get_settings(), user, verified_by)
    db.commit()
    print(f"one-time reset link for {user.email} (shown once):\n{url}")


def evaluate_search(db: Session, args) -> None:
    settings = get_settings()
    if args.min_similarity is not None:
        settings = settings.model_copy(update={"semantic_min_similarity": args.min_similarity})
    queries = json.load(sys.stdin)["queries"]
    report = evaluate(db, settings, Embedder(settings), args.site_key, queries)
    print(json.dumps(report, indent=2))


def check_installation(db: Session, args) -> None:
    settings = get_settings()
    site = db.scalar(select(Site).where(Site.site_key == args.site_key, Site.status == "active"))
    if site is None:
        raise SystemExit("no active site with that key")
    timeout = settings.install_check_timeout_seconds
    fetcher = local_fetcher(args.via, timeout) if args.via else Fetcher(timeout=timeout)
    site = installation.run(db, settings, fetcher, site.id)
    db.commit()
    report = installation.view(settings, site)
    if args.via:
        print(f"LOCAL PROOF: {report.endpoint_template} was served by {args.via}")
    for finding in report.findings:
        print(f"{'ok  ' if finding.passed else 'FAIL'} {finding.check}: {finding.message}")
    print(f"installation {report.status}")
    if report.status != "passed":
        raise SystemExit(1)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__)
    commands = parser.add_subparsers(required=True)

    op = commands.add_parser("bootstrap-operator", help="create the first platform operator")
    op.add_argument("--email", required=True)
    op.add_argument("--display-name", default="Operator")
    op.add_argument("--password-stdin", action="store_true")
    op.add_argument("--additional", action="store_true")
    op.set_defaults(run=bootstrap_operator)

    ws = commands.add_parser("provision-workspace", help="create a workspace and owner invite")
    ws.add_argument("--name", required=True)
    ws.add_argument("--owner-email", required=True)
    ws.set_defaults(run=provision_workspace)

    rp = commands.add_parser("reset-password", help="issue a reset link after verifying identity")
    rp.add_argument("--email", required=True)
    rp.add_argument("--verified-by", required=True)
    rp.set_defaults(run=reset_password)

    ev = commands.add_parser("evaluate", help="judge search on a query set read from stdin")
    ev.add_argument("--site-key", required=True)
    ev.add_argument("--min-similarity", type=float)
    ev.set_defaults(run=evaluate_search)

    ci = commands.add_parser("check-installation", help="check a website's agent search setup")
    ci.add_argument("--site-key", required=True)
    ci.add_argument("--via", help="local copy of the website to use instead (pilot proof)")
    ci.set_defaults(run=check_installation)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    with Session(get_engine(), expire_on_commit=False) as db:
        try:
            args.run(db, args)
        except ApiError as exc:
            raise SystemExit(exc.message) from None


if __name__ == "__main__":
    main()
