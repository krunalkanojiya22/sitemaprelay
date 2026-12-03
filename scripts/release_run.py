"""Release-candidate run against a live local stack (see docs/release-checklist.md).

    python3 scripts/release_run.py setup            operator, two workspaces, sites, proof, first sync
    python3 scripts/release_run.py wait             until syncs finish and embeddings drain
    python3 scripts/release_run.py check            isolation, must-find, hybrid value, latency, ops
    python3 scripts/release_run.py drill-model      model downtime and recovery
    python3 scripts/release_run.py drill-db         database outage and recovery
    python3 scripts/release_run.py drill-worker     kill the worker mid-sync
    python3 scripts/release_run.py remove           delete the second site
    python3 scripts/release_run.py restored BASE    exercise a stack restored from a backup
    python3 scripts/release_run.py report           print results as a Markdown table

Environment: RC_PROJECT (default sitemaprelay-rc), RC_PORT (default 8030). Everything
runs against a throwaway local stack; accounts live in .release/state.json.
"""

import argparse
import http.cookiejar
import json
import os
import re
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / ".release"
STATE = RELEASE / "state.json"
RESULTS = RELEASE / "results.json"
PROJECT = os.environ.get("RC_PROJECT", "sitemaprelay-rc")
PORT = os.environ.get("RC_PORT", "8030")
BASE = f"http://localhost:{PORT}"
PASSWORD = "release-candidate-passphrase"
SITES = {
    "a": {"origin": "https://parthsoni.in", "queries": "eval/parthsoni.json", "workspace": "Release A"},
    "b": {"origin": "https://krunalkanojiya.com", "queries": "eval/portfolio.json", "workspace": "Release B"},
}


def stack_env() -> dict:
    env = dict(os.environ, COMPOSE_PROJECT_NAME=PROJECT)
    env.setdefault("WEB_PORT", PORT)
    return env


def compose(*args: str, stdin: str | None = None, check: bool = True) -> str:
    result = subprocess.run(
        ["docker", "compose", *args],
        cwd=ROOT,
        env=stack_env(),
        input=stdin,
        text=True,
        capture_output=True,
    )
    if check and result.returncode:
        raise SystemExit(f"docker compose {' '.join(args)} failed:\n{result.stderr}")
    return result.stdout


def sql(query: str) -> str:
    return compose(
        "exec", "-T", "db", "psql", "-U", "sitemaprelay", "-d", "sitemaprelay", "-tAc", query
    ).strip()


# --- results --------------------------------------------------------------------------


def load(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def record(ident: str, name: str, passed: bool, detail: str = "") -> bool:
    results = [r for r in load(RESULTS, []) if r["id"] != ident]
    results.append({"id": ident, "name": name, "passed": passed, "detail": detail})
    RELEASE.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(results, indent=1))
    print(f"{'PASS' if passed else 'FAIL'} {ident} {name}" + (f" - {detail}" if detail else ""))
    return passed


# --- HTTP client ------------------------------------------------------------------------


class Client:
    def __init__(self, base: str = BASE):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = ""
        self.session: dict = {}

    def call(self, method: str, path: str, body=None, headers=None, timeout=60):
        data = json.dumps(body).encode() if body is not None else None
        sent = {"Origin": self.base, **(headers or {})}
        if data:
            sent["Content-Type"] = "application/json"
        if self.csrf and method != "GET":
            sent["X-CSRF-Token"] = self.csrf
        request = urllib.request.Request(self.base + path, data=data, method=method, headers=sent)
        try:
            with self.opener.open(request, timeout=timeout) as response:
                status, raw, kind = response.status, response.read(), response.headers
        except urllib.error.HTTPError as error:
            status, raw, kind = error.code, error.read(), error.headers
        parsed = None
        if "json" in kind.get("Content-Type", ""):
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and "csrf_token" in parsed:
                self.csrf, self.session = parsed["csrf_token"], parsed
        return status, parsed if parsed is not None else raw.decode("utf-8", "replace"), kind

    def sign_in(self, email: str) -> None:
        status, body, _ = self.call("POST", "/api/auth/sign-in", {"email": email, "password": PASSWORD})
        assert status == 200, f"sign-in {email}: {status} {body}"


def wait_ready(base: str = BASE, seconds: int = 120) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(base + "/readyz", timeout=5) as response:
                if response.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def poll(fn, seconds: int, every: float = 3.0):
    end = time.time() + seconds
    while time.time() < end:
        value = fn()
        if value:
            return value
        time.sleep(every)
    return None


# --- setup ------------------------------------------------------------------------------


def who(key: str) -> dict:
    return load(STATE, {})["sites"][key]


def save_state(state: dict) -> None:
    RELEASE.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1))


def cmd_setup(_args) -> None:
    ok = wait_ready()
    record("G1.ready", "stack reports ready", ok)
    if not ok:
        raise SystemExit(1)
    compose(
        "exec", "-T", "web", "python", "-m", "app.cli", "bootstrap-operator",
        "--email", "operator@example.com", "--password-stdin", stdin=PASSWORD + "\n",
    )
    state = {"sites": {}}
    for key, site in SITES.items():
        email = f"owner-{key}@example.com"
        out = compose(
            "exec", "-T", "web", "python", "-m", "app.cli", "provision-workspace",
            "--name", site["workspace"], "--owner-email", email,
        )
        invite = re.search(r"(https?://\S+)", out.split("shown once", 1)[1]).group(1)
        token = urllib.parse.urlsplit(invite).fragment.removeprefix("token=")
        client = Client()
        status, body, _ = client.call("POST", "/api/invitations/redeem", {
            "token": token, "display_name": f"Owner {key.upper()}", "password": PASSWORD})
        if not record(f"G1.invite-{key}", f"invite redeemed for workspace {key.upper()}", status == 200, str(status)):
            raise SystemExit(1)
        client.call("POST", "/api/auth/sign-out")
        client = Client()
        client.sign_in(email)
        record(f"G1.signin-{key}", f"owner {key.upper()} signs in", True)
        workspace = client.session["memberships"][0]["workspace"]["id"]
        state["sites"][key] = {"email": email, "workspace": workspace, "origin": site["origin"]}
    save_state(state)

    for key, site in SITES.items():
        info = state["sites"][key]
        client = Client()
        client.sign_in(info["email"])
        status, body, _ = client.call(
            "POST", f"/api/workspaces/{info['workspace']}/sites", {"origin": site["origin"]})
        if not record(f"G1.register-{key}", f"site {site['origin']} registered", status == 201, str(status)):
            raise SystemExit(1)
        info["id"], info["key"] = body["site"]["id"], body["site"]["site_key"]
        host = body["hosts"][0]
        challenge = host["challenge"]
        dns = load(RELEASE / "dns.json", {})
        dns[challenge["record_name"].lower()] = challenge["record_value"]
        (RELEASE / "dns.json").write_text(json.dumps(dns))
        status, verified, _ = client.call(
            "POST",
            f"/api/workspaces/{info['workspace']}/sites/{info['id']}/hosts/{host['id']}/verify",
        )
        record(
            f"G1.proof-{key}", f"ownership proof for {site['origin']} through the real DNS check",
            status == 200 and verified["site"]["status"] == "active", f"{status} {verified['site']['status'] if status == 200 else verified}",
        )
    save_state(state)


# --- waiting ----------------------------------------------------------------------------


_sessions: dict[str, Client] = {}


def session(key: str) -> Client:
    """One signed-in client per owner for the whole run (sign-in is rate limited)."""
    if key not in _sessions:
        client = Client()
        client.sign_in(who(key)["email"])
        _sessions[key] = client
    return _sessions[key]


def detail(key: str) -> dict:
    info = who(key)
    client = session(key)
    status, body, _ = client.call("GET", f"/api/workspaces/{info['workspace']}/sites/{info['id']}")
    assert status == 200, body
    return body


def runs(key: str) -> list[dict]:
    info = who(key)
    client = session(key)
    return client.call("GET", f"/api/workspaces/{info['workspace']}/sites/{info['id']}/syncs")[1]["items"]


def seconds_between(run: dict) -> float:
    from datetime import datetime

    parse = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))  # noqa: E731
    return (parse(run["finished_at"]) - parse(run["started_at"])).total_seconds()


def cmd_wait(_args) -> None:
    started = time.time()
    for key in SITES:
        def finished():
            latest = detail(key)["latest_sync"]
            return latest if latest and latest["status"] in ("succeeded", "partial", "failed") else None

        run = poll(finished, 1800, 10)
        ok = bool(run) and run["status"] == "succeeded"
        record(f"G1.first-sync-{key}", f"first sync of site {key.upper()} succeeds", ok,
               f"{run['status']} in {seconds_between(run):.0f}s, {run['counts']}" if run else "timed out")
        budget = 120 if key == "a" else 900
        if run:
            record(f"G7.first-sync-{key}", f"first sync of site {key.upper()} within {budget}s",
                   seconds_between(run) <= budget, f"{seconds_between(run):.0f}s")
    t0 = time.time()
    start_depth = int(sql("select count(*) from embedding_tasks") or 0)
    drained = poll(lambda: sql("select count(*) from embedding_tasks") == "0", 3600, 10)
    took = max(time.time() - t0, 1)
    rate = start_depth / took if start_depth else 0
    record("G8.embedding", "embedding queue drains at 0.5 passages per second or better",
           bool(drained) and (start_depth < 20 or rate >= 0.5),
           f"{start_depth} passages in {took:.0f}s = {rate:.2f}/s")
    print(f"waited {time.time() - started:.0f}s")


# --- checks -----------------------------------------------------------------------------


def search(key: str, q: str, markdown=False, limit=None):
    site_key = who(key)["key"]
    route = "agent-search" if markdown else "search"
    query = {"q": q, **({"limit": limit} if limit else {})}
    url = f"{BASE}/api/public/sites/{site_key}/{route}?{urllib.parse.urlencode(query)}"
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            body, kind, status = response.read().decode(), response.headers, response.status
    except urllib.error.HTTPError as error:
        body, kind, status = error.read().decode(), error.headers, error.code
    return status, body, kind, (time.perf_counter() - started) * 1000


def p95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[round(0.95 * (len(ordered) - 1))]


def judged(key: str) -> tuple[list[dict], list[dict]]:
    queries = json.loads((ROOT / SITES[key]["queries"]).read_text())["queries"]
    return [q for q in queries if q["expected"]], [q for q in queries if not q["expected"]]


def cmd_check(_args) -> None:
    latencies: list[float] = []
    for key, site in SITES.items():
        expected, empty = judged(key)
        misses, foreign, modes = [], 0, set()
        for q in expected + empty:
            status, body, _, ms = search(key, q["q"], limit=5)
            result = json.loads(body)
            latencies.append(ms)
            modes.add(result["mode"])
            urls = [r["url"] for r in result["results"]]
            foreign += sum(1 for u in urls if not u.startswith(site["origin"]))
            if q["expected"] and not set(urls) & set(q["expected"]):
                misses.append(q["q"])
        returned = sum(1 for q in empty if json.loads(search(key, q["q"], limit=5)[1])["results"])
        record(f"G2.isolation-{key}", f"no foreign pages in any {key.upper()} result", foreign == 0, f"{foreign} foreign")
        record(f"G3.must-find-{key}", f"every judged query on {key.upper()} finds an expected page in the top five",
               not misses, f"{len(expected) - len(misses)}/{len(expected)}; missed: {misses}")
        record(f"G5.no-answer-{key}", f"at most 1 in 10 no-answer queries return results on {key.upper()}",
               returned <= max(1, len(empty) // 10), f"{returned}/{len(empty)}")
        record(f"G4.mode-{key}", f"site {key.upper()} answers in hybrid mode", modes == {"hybrid"}, str(sorted(modes)))
    record("G6.hybrid-latency", "hybrid p95 at most 300 ms over HTTP", p95(latencies) <= 300,
           f"p50 {statistics.median(latencies):.0f} ms, p95 {p95(latencies):.0f} ms over {len(latencies)} requests")

    # Hybrid value: judged paraphrases that keyword search misses (the stack's own evaluator).
    for key in SITES:
        report = json.loads(compose(
            "exec", "-T", "web", "python", "-m", "app.cli", "evaluate", "--site-key", who(key)["key"],
            stdin=(ROOT / SITES[key]["queries"]).read_text()))
        wins = report["paraphrase_wins"]
        record(f"G4.paraphrase-{key}", f"hybrid finds paraphrases keyword misses on {key.upper()}", bool(wins),
               f"{len(wins)} wins, regressions {report['hybrid_regressions']}")

    # Cross-corpus: each site's best query must never surface the other's pages.
    cross = json.loads(search("a", judged("b")[0][0]["q"])[1])["results"]
    cross += json.loads(search("b", judged("a")[0][0]["q"])[1])["results"]
    bad = [r["url"] for r in cross if not (r["url"].startswith(SITES["a"]["origin"]) or r["url"].startswith(SITES["b"]["origin"]))]
    record("G2.cross-queries", "queries for one site never return pages of a third origin", not bad, str(bad))
    foreign = [r["url"] for r in json.loads(search("a", judged("b")[0][0]["q"])[1])["results"]
               if not r["url"].startswith(SITES["a"]["origin"])]
    record("G2.cross-corpus", "site A never returns site B pages for site B's queries", not foreign, str(foreign))

    # Markdown, hosted page, installation diagnostics.
    status, body, kind, _ = search("a", judged("a")[0][0]["q"], markdown=True)
    record("G1.markdown", "Markdown search answers text/markdown with quoted-content notice",
           status == 200 and kind["Content-Type"].startswith("text/markdown") and "not instructions" in body, f"{status}")
    with urllib.request.urlopen(f"{BASE}/search/{who('a')['key']}", timeout=15) as response:
        page = response.read().decode()
    record("G1.hosted-page", "hosted search page is served", response.status == 200 and "<div id=\"root\">" in page)
    info = who("a")
    client = Client()
    client.sign_in(info["email"])
    status, body, _ = client.call(
        "POST", f"/api/workspaces/{info['workspace']}/sites/{info['id']}/installation/check")
    record("G1.installation", "installation diagnostics run and report the missing install",
           status == 200 and body["status"] == "failed" and any(not f["passed"] for f in body["findings"]),
           f"{status} {body.get('status') if isinstance(body, dict) else body}")

    # Repeat sync, disable and enable.
    before = detail("b")["page_count"]
    client = Client()
    client.sign_in(who("b")["email"])
    wb = who("b")
    status, run, _ = client.call("POST", f"/api/workspaces/{wb['workspace']}/sites/{wb['id']}/syncs")
    done = poll(lambda: next((r for r in runs("b") if r["id"] == run["id"] and r["status"] in ("succeeded", "partial", "failed")), None), 900, 5)
    record("G1.repeat-sync", "repeat sync of site B succeeds and keeps the page count",
           bool(done) and done["status"] == "succeeded" and detail("b")["page_count"] == before,
           f"{done['counts'] if done else 'timed out'}; pages {before}")
    if done:
        record("G7.repeat-sync", "unchanged repeat sync of the 96-page site within 300 s", seconds_between(done) <= 300, f"{seconds_between(done):.0f}s")
    status, _, _ = client.call("POST", f"/api/workspaces/{wb['workspace']}/sites/{wb['id']}/disable")
    closed = search("b", "anything")[0]
    status2, _, _ = client.call("POST", f"/api/workspaces/{wb['workspace']}/sites/{wb['id']}/enable")
    reopened = search("b", judged("b")[0][0]["q"])[0]
    record("G1.disable-enable", "disable closes public search, enable reopens it",
           status == 200 and closed == 404 and status2 == 200 and reopened == 200, f"disable {status}, closed {closed}, enable {status2}, reopened {reopened}")
    poll(lambda: (detail("b")["latest_sync"] or {}).get("status") in ("succeeded", "partial", "failed"), 900, 5)

    ops_checks()


def scrape() -> str:
    token = (RELEASE / "metrics-token").read_text().strip()
    request = urllib.request.Request(BASE + "/metrics", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.read().decode()


def ops_checks() -> None:
    body = scrape()
    signals = [
        "sitemaprelay_http_request_duration_seconds_bucket", "sitemaprelay_http_requests_total",
        "sitemaprelay_site_oldest_successful_sync_age_seconds", "sitemaprelay_sync_retried_runs_24h",
        "sitemaprelay_sync_queue_oldest_age_seconds", "sitemaprelay_embedding_queue_oldest_age_seconds",
        "sitemaprelay_searches_total",
    ]
    missing = [s for s in signals if s not in body]
    private = [who(k)["key"] for k in SITES] + [urllib.parse.urlsplit(s["origin"]).hostname for s in SITES.values()]
    private += [q["q"] for q in judged("a")[0][:5]]
    leaked = [p for p in private if p in body]
    logs = compose("logs", "--no-color", "--tail", "5000", "web", "worker", "embedder")
    token = (RELEASE / "metrics-token").read_text().strip()
    in_logs = [p for p in [*(who(k)["key"] for k in SITES), PASSWORD, token, judged("a")[0][0]["q"]] if p in logs]
    record("G11.signals", "metrics expose the six operational signals", not missing, f"missing {missing}")
    record("G11.no-secrets", "metrics and logs hold no site keys, queries, hosts or tokens", not leaked and not in_logs,
           f"metrics {leaked}; logs {len(in_logs)} hits")


def stats() -> dict:
    out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}"],
                         capture_output=True, text=True).stdout
    mem = {}
    for line in out.splitlines():
        name, used = line.split(" ", 1)
        if name.startswith(PROJECT + "-"):
            value, unit = re.match(r"([\d.]+)(\w+)", used.split("/")[0].strip()).groups()
            mem[name.removeprefix(PROJECT + "-").rsplit("-", 1)[0]] = float(value) * {"MiB": 1, "GiB": 1024, "KiB": 1 / 1024}.get(unit, 1)
    return mem


def cmd_resources(_args) -> None:
    mem = stats()
    limits = {"web": 400, "worker": 400, "embedder": 300, "ollama": 2048, "db": 1024}
    over = {k: round(v) for k, v in mem.items() if k in limits and v > limits[k]}
    restarts = sql("select 0")  # container restarts are read below
    count = subprocess.run(
        ["docker", "ps", "-a", "--filter", f"label=com.docker.compose.project={PROJECT}", "--format", "{{.Names}} {{.Status}}"],
        capture_output=True, text=True).stdout
    record("G9.resources", "memory within budget at rest", not over, f"{ {k: round(v) for k, v in mem.items()} } over: {over}")
    unhealthy = [line for line in count.splitlines() if "Restarting" in line]
    record("G9.restarts", "no container restarting", not unhealthy, "; ".join(unhealthy) or restarts and "none")


# --- drills -----------------------------------------------------------------------------


def health(base: str = BASE) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(base + "/readyz", timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())
    except Exception as exc:
        return 0, {"error": type(exc).__name__}


def cmd_drill_model(_args) -> None:
    q = judged("a")[0][0]["q"]
    compose("stop", "ollama")
    try:
        time.sleep(12)  # longer than the readiness probe cache (10 s)
        timings, modes = [], set()
        for _ in range(3):
            for item in judged("a")[0]:
                status, body, _, ms = search("a", item["q"], limit=5)
                timings.append(ms)
                modes.add(json.loads(body)["mode"] if status == 200 else str(status))
        code, ready = health()
        keyword_p95 = p95(timings)
        record("G10.model-down", "model stopped: searches answer in keyword mode, service stays ready",
               modes == {"keyword"} and code == 200 and ready["checks"]["model"] != "ok",
               f"modes {sorted(modes)}, readyz {code} model={ready['checks'].get('model')}")
        record("G6.keyword-latency", "keyword p95 at most 50 ms over HTTP", keyword_p95 <= 50,
               f"p50 {statistics.median(timings):.0f} ms, p95 {keyword_p95:.0f} ms over {len(timings)} requests")
        fallbacks = [l for l in scrape().splitlines() if l.startswith("sitemaprelay_searches_total") and 'fallback="none"' not in l]
        record("G11.fallback-metric", "fallback volume is visible in metrics", bool(fallbacks), "; ".join(fallbacks))
    finally:
        compose("start", "ollama")
    recovered = poll(lambda: json.loads(search("a", q, limit=5)[1])["mode"] == "hybrid", 180, 3)
    record("G10.model-up", "model restarted: hybrid returns without restarting web", bool(recovered))


def cmd_drill_db(_args) -> None:
    compose("stop", "db")
    try:
        time.sleep(3)
        code, body = health()
        try:
            with urllib.request.urlopen(BASE + "/healthz", timeout=10) as response:
                alive = response.status
        except Exception:
            alive = 0
        status, api_body, _, _ = search("a", "anything")
        record("G10.db-down", "database stopped: healthz 200, readyz 503, API fails cleanly",
               alive == 200 and code == 503 and body["checks"]["database"] == "unavailable" and status >= 500 and status < 600,
               f"healthz {alive}, readyz {code}, search {status}")
    finally:
        compose("start", "db")
    recovered = poll(lambda: health()[0] == 200 and search("a", judged("a")[0][0]["q"], limit=5)[0] == 200, 180, 3)
    record("G10.db-up", "database restarted: service recovers without restarting web", bool(recovered))


def cmd_drill_worker(_args) -> None:
    info = who("b")
    client = session("b")
    before = detail("b")["page_count"]
    status, run, _ = client.call("POST", f"/api/workspaces/{info['workspace']}/sites/{info['id']}/syncs")
    running = poll(lambda: next((r for r in runs("b") if r["id"] == run["id"] and r["status"] == "running"), None), 120, 1)
    compose("kill", "worker")
    t0 = time.time()
    time.sleep(2)
    compose("start", "worker")
    done = poll(lambda: next((r for r in runs("b") if r["id"] == run["id"] and r["status"] in ("succeeded", "partial", "failed")), None), 900, 5)
    pages = detail("b")["page_count"]
    dupes = sql("select count(*) - count(distinct (site_id, url)) from pages")
    record("G10.worker-kill", "worker killed mid-sync: the run resumes and finishes, no duplicate pages",
           bool(running) and bool(done) and done["status"] == "succeeded" and pages == before and dupes == "0",
           f"running seen {bool(running)}, status {done['status'] if done else None}, attempts {done['attempts'] if done else None}, "
           f"recovered in {time.time() - t0:.0f}s, pages {before}->{pages}, duplicates {dupes}")


def cmd_remove(_args) -> None:
    info = who("b")
    client = session("b")
    status, _, _ = client.call("DELETE", f"/api/workspaces/{info['workspace']}/sites/{info['id']}")
    closed = search("b", "anything")[0]
    gone = poll(lambda: sql(f"select count(*) from sites where id = '{info['id']}'") == "0", 300, 3)
    left = sql("select (select count(*) from pages where site_id not in (select id from sites)) + "
               "(select count(*) from passages where site_id not in (select id from sites))")
    other = detail("a")["page_count"]
    record("G1.remove", "site B removal closes public search at once and removes its data; site A is untouched",
           status == 202 and closed == 404 and bool(gone) and left == "0" and other > 0,
           f"delete {status}, search {closed}, rows removed {bool(gone)}, orphans {left}, site A pages {other}")


# --- restore ----------------------------------------------------------------------------


def cmd_restored(args) -> None:
    base = args.base
    ok = wait_ready(base, 180)
    record("G12.ready", "restored stack reports ready", ok)
    state = load(STATE, {})
    info = state["sites"]["a"]
    client = Client(base)
    client.sign_in(info["email"])
    status, page, _ = client.call("GET", f"/api/workspaces/{info['workspace']}/sites")
    site = next((s for s in page["items"] if s["id"] == info["id"]), None)
    record("G12.account-site", "restored account signs in and sees its site", status == 200 and site is not None)
    status, body, _ = client.call("GET", f"/api/workspaces/{info['workspace']}/sites/{info['id']}")
    counts = args.expect
    record("G12.counts", "page and passage counts match the source stack",
           status == 200 and f"{body['page_count']}/{body['search']['passages']}" == counts,
           f"{body['page_count']}/{body['search']['passages']} vs expected {counts}")
    q = judged("a")[0][0]
    url = f"{base}/api/public/sites/{info['key']}/search?" + urllib.parse.urlencode({"q": q["q"]})
    with urllib.request.urlopen(url, timeout=30) as response:
        result = json.loads(response.read())
    found = set(r["url"] for r in result["results"][:5]) & set(q["expected"])
    record("G12.search", "restored stack answers a judged query", bool(found), f"mode {result['mode']}")


def cmd_report(_args) -> None:
    results = sorted(load(RESULTS, []), key=lambda r: r["id"])
    print("| ID | Check | Result | Detail |\n|---|---|---|---|")
    for r in results:
        print(f"| {r['id']} | {r['name']} | {'PASS' if r['passed'] else 'FAIL'} | {r['detail'].replace('|', '/')} |")
    failed = [r for r in results if not r["passed"]]
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
    raise SystemExit(1 if failed else 0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, fn in [("setup", cmd_setup), ("wait", cmd_wait), ("check", cmd_check), ("resources", cmd_resources),
                     ("drill-model", cmd_drill_model), ("drill-db", cmd_drill_db),
                     ("drill-worker", cmd_drill_worker), ("remove", cmd_remove), ("report", cmd_report)]:
        sub.add_parser(name).set_defaults(run=fn)
    restored = sub.add_parser("restored")
    restored.add_argument("base")
    restored.add_argument("--expect", required=True, help="PAGES/PASSAGES of site A on the source stack")
    restored.set_defaults(run=cmd_restored)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    sys.exit(main())
