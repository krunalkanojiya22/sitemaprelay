import uuid
from urllib.parse import urlsplit

from fastapi.testclient import TestClient

from tests.contract import validate_response

ORIGIN = "http://testserver"
PASSWORD = "correct horse battery"


def email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


class Api:
    """A browser-like client: keeps cookies, sends Origin and CSRF, checks the contract."""

    def __init__(self, app):
        self.client = TestClient(app, headers={"origin": ORIGIN})
        self.csrf: str | None = None
        self.session: dict | None = None

    def call(self, method: str, template: str, *, json=None, headers=None, query=None, **path):
        sent = dict(headers or {})
        if self.csrf and method != "get":
            sent.setdefault("x-csrf-token", self.csrf)
        response = self.client.request(
            method.upper(), template.format(**path), json=json, headers=sent, params=query
        )
        validate_response(method, template, response)
        is_json = response.headers.get("content-type", "").startswith("application/json")
        if response.status_code == 200 and is_json and "csrf_token" in response.json():
            self.session = response.json()
            self.csrf = self.session["csrf_token"]
        return response

    @property
    def user_id(self) -> str:
        return self.session["user"]["id"]

    def sign_in(self, address: str, password: str = PASSWORD):
        return self.call("post", "/api/auth/sign-in", json={"email": address, "password": password})

    def redeem(self, url: str, **body):
        return self.call("post", "/api/invitations/redeem", json={"token": token_of(url), **body})


def token_of(url: str) -> str:
    return urlsplit(url).fragment.removeprefix("token=")


def error_code(response) -> str:
    return response.json()["error"]["code"]
