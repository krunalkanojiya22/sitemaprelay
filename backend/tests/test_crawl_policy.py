import asyncio
import gzip

import httpx
import pytest

from app.crawl.fetch import Fetcher, FetchError
from app.crawl.policy import PolicyError, is_public_address, normalize_url, parse_origin
from tests.fakeweb import PUBLIC_IP, FakeWeb

HOSTS = {"example.com", "www.example.com"}
URL = "https://example.com/page"


@pytest.mark.parametrize(
    "value",
    [
        "http://example.com",
        "ftp://example.com",
        "https://user:pw@example.com",
        "https://example.com:8443",
        "https://127.0.0.1",
        "https://[::1]",
        "https://2130706433",
        "https://0x7f.0.0.1",
        "https://127.1",
        "https://localhost",
        "https://db",
        "https://api.localhost",
        "https://printer.local",
        "https://x.internal",
        "https://example.com/path",
        "https://example.com/?q=1",
        "https://exa mple.com",
        "",
    ],
)
def test_refused_origins(value):
    with pytest.raises(PolicyError):
        parse_origin(value)


def test_origin_and_url_normalization():
    assert parse_origin("EXAMPLE.com./") == ("https://example.com", "example.com")
    assert parse_origin("https://bücher.example")[1] == "xn--bcher-kva.example"
    assert normalize_url("HTTPS://Example.COM:443/a/../b%20c d#frag") == (
        "https://example.com/b%20c%20d"
    )
    assert normalize_url("/x?q=1", base=URL) == "https://example.com/x?q=1"
    assert normalize_url("https://example.com") == "https://example.com/"
    with pytest.raises(PolicyError):
        normalize_url("https://example.com\\@evil.example/")


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "255.255.255.255",
        "198.18.0.1",
        "192.0.2.1",
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "fd00:ec2::254",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "64:ff9b::a00:1",
        "2002:7f00:1::",
        "::127.0.0.1",
        "ff02::1",
        "not-an-ip",
    ],
)
def test_non_public_addresses(address):
    assert not is_public_address(address)


@pytest.mark.parametrize("address", [PUBLIC_IP, "8.8.8.8", "2606:4700:4700::1111"])
def test_public_addresses(address):
    assert is_public_address(address)


def refused(web, url=URL, code=None, max_bytes=10_000, **kwargs):
    with pytest.raises(FetchError) as caught:
        web.fetcher(**kwargs).fetch(url, HOSTS, max_bytes)
    assert caught.value.code == code, caught.value


def test_connects_to_the_checked_address_with_the_real_name_and_no_credentials():
    web = FakeWeb()
    web.put(URL, b"ok", set_cookie="session=1")
    fetcher = web.fetcher()
    assert fetcher.fetch(URL, HOSTS, 100).body == b"ok"
    fetcher.fetch(URL, HOSTS, 100)
    for request in web.requests:
        assert request.url.host == PUBLIC_IP
        assert request.headers["host"] == "example.com"
        assert request.extensions["sni_hostname"] == "example.com"
        assert not {"cookie", "authorization", "proxy-authorization"} & set(request.headers)


@pytest.mark.parametrize(
    "answers", [["10.0.0.1"], [PUBLIC_IP, "127.0.0.1"], ["::1"], ["169.254.169.254"]]
)
def test_private_and_mixed_dns_answers_are_refused(answers):
    web = FakeWeb()
    web.dns["example.com"] = answers
    refused(web, code="blocked_address")
    assert web.requests == []


def test_unverified_hosts_are_never_contacted():
    web = FakeWeb()
    refused(web, "https://evil.example/", code="out_of_scope")
    refused(web, "http://example.com/", code="out_of_scope")
    assert web.requests == []


@pytest.mark.parametrize(
    "location",
    [
        "https://evil.example/",
        "http://example.com/",
        "https://127.0.0.1/",
        "https://example.com:22/",
        "file:///etc/passwd",
    ],
)
def test_redirects_are_checked(location):
    web = FakeWeb()
    web.put(URL, status=302, location=location)
    refused(web, code="out_of_scope")
    assert len(web.requests) == 1


def test_redirect_to_a_host_that_resolves_privately_is_refused():
    web = FakeWeb()
    web.put(URL, status=301, location="https://www.example.com/")
    web.dns["www.example.com"] = ["192.168.0.1"]
    refused(web, code="blocked_address")


def test_dns_rebinding_between_hops_is_refused():
    web = FakeWeb()
    web.put(URL, status=302, location="/next")
    answers = iter([[PUBLIC_IP], ["127.0.0.1"]])

    async def rebinding(host):
        return next(answers)

    fetcher = Fetcher(rebinding, lambda: httpx.MockTransport(web.handle))
    with pytest.raises(FetchError, match="blocked_address"):
        fetcher.fetch(URL, HOSTS, 100)


def test_redirects_follow_within_scope_and_are_limited():
    web = FakeWeb()
    web.put(URL, status=302, location="https://www.example.com/final")
    web.put("https://www.example.com/final", b"done")
    response = web.fetcher().fetch(URL, HOSTS, 100)
    assert (response.url, response.body) == ("https://www.example.com/final", b"done")
    web.put(URL, status=302, location=URL)
    refused(web, code="too_many_redirects", max_redirects=3)


def test_size_limits_apply_before_and_after_decompression():
    web = FakeWeb()
    web.put(URL, b"x" * 20_000)
    refused(web, code="too_large")
    web.put(URL, gzip.compress(b"0" * 5_000_000), content_encoding="gzip")
    refused(web, code="too_large")
    web.put(URL, gzip.compress(b"hello"), content_encoding="gzip")
    assert web.fetcher().fetch(URL, HOSTS, 100).body == b"hello"
    web.put(URL, b"junk", content_encoding="br")
    refused(web, code="bad_encoding")


def test_slow_and_failing_servers():
    web = FakeWeb()
    web.replies[URL] = httpx.ConnectError("refused")
    refused(web, code="network_error")

    async def slow(host):
        await asyncio.sleep(5)

    with pytest.raises(FetchError, match="timeout"):
        Fetcher(slow, timeout=0.05).fetch(URL, HOSTS, 100)
    web.dns["example.com"] = []
    refused(web, code="dns_failed")
