"""Measure public search latency over HTTP: python3 scripts/latency.py URL SITE_KEY SET.json"""

import json
import statistics
import sys
import time
import urllib.parse
import urllib.request

base, key, path = sys.argv[1:4]
rounds = int(sys.argv[4]) if len(sys.argv) > 4 else 3
queries = [q["q"] for q in json.load(open(path))["queries"]]
timings, modes = [], {}
for _ in range(rounds):
    for query in queries:
        url = f"{base}/api/public/sites/{key}/search?" + urllib.parse.urlencode({"q": query})
        started = time.perf_counter()
        with urllib.request.urlopen(url, timeout=30) as response:
            mode = json.load(response)["mode"]
        timings.append((time.perf_counter() - started) * 1000)
        modes[mode] = modes.get(mode, 0) + 1
timings.sort()
print(json.dumps({
    "requests": len(timings),
    "modes": modes,
    "p50_ms": round(statistics.median(timings), 1),
    "p95_ms": round(timings[round(0.95 * (len(timings) - 1))], 1),
}))
