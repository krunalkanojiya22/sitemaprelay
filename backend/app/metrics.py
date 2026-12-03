"""Operational metrics in the Prometheus text format.

Request counters live in this process. Queue and sync gauges are read from the database
when scraped, so they stay correct across restarts. Labels never contain raw paths,
queries or tokens: requests are labelled with the route template.
"""

import threading
from collections import defaultdict

from sqlalchemy import Engine, text

BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


class RequestStats:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests: dict[tuple[str, str, str], int] = defaultdict(int)
        self.buckets: dict[str, list[int]] = defaultdict(lambda: [0] * len(BUCKETS))
        self.sums: dict[str, float] = defaultdict(float)
        self.counts: dict[str, int] = defaultdict(int)

    def record(self, route: str, method: str, status: int, seconds: float) -> None:
        with self._lock:
            self.requests[(route, method, f"{status // 100}xx")] += 1
            for i, bound in enumerate(BUCKETS):
                if seconds <= bound:
                    self.buckets[route][i] += 1
            self.sums[route] += seconds
            self.counts[route] += 1

    def render(self) -> list[str]:
        out = ["# TYPE sitemaprelay_http_requests_total counter"]
        with self._lock:
            for (route, method, status), n in sorted(self.requests.items()):
                out.append(
                    f'sitemaprelay_http_requests_total{{route="{route}",'
                    f'method="{method}",status="{status}"}} {n}'
                )
            out.append("# TYPE sitemaprelay_http_request_duration_seconds histogram")
            for route in sorted(self.counts):
                for bound, n in zip(BUCKETS, self.buckets[route], strict=True):
                    out.append(
                        "sitemaprelay_http_request_duration_seconds_bucket"
                        f'{{route="{route}",le="{bound}"}} {n}'
                    )
                out.append(
                    "sitemaprelay_http_request_duration_seconds_bucket"
                    f'{{route="{route}",le="+Inf"}} {self.counts[route]}'
                )
                out.append(
                    f'sitemaprelay_http_request_duration_seconds_sum{{route="{route}"}} '
                    f"{self.sums[route]:.6f}"
                )
                out.append(
                    f'sitemaprelay_http_request_duration_seconds_count{{route="{route}"}} '
                    f"{self.counts[route]}"
                )
        return out


def _scalar(conn, sql: str) -> float:
    value = conn.execute(text(sql)).scalar()
    return float(value or 0)


def database_gauges(engine: Engine) -> list[str]:
    """Queue age, sync age, retries and fallback volume. Raises if the database is down."""
    out: list[str] = []
    with engine.connect() as conn:
        out.append("# TYPE sitemaprelay_sync_queue_oldest_age_seconds gauge")
        queue_age = _scalar(
            conn,
            "SELECT extract(epoch FROM now() - min(run_after)) FROM sync_runs "
            "WHERE status = 'queued' AND run_after <= now()",
        )
        out.append(f"sitemaprelay_sync_queue_oldest_age_seconds {max(queue_age, 0):.0f}")

        out.append("# TYPE sitemaprelay_sync_runs gauge")
        for status in ("queued", "running"):
            n = _scalar(conn, f"SELECT count(*) FROM sync_runs WHERE status = '{status}'")
            out.append(f'sitemaprelay_sync_runs{{status="{status}"}} {n:.0f}')

        out.append("# TYPE sitemaprelay_sync_runs_finished_24h gauge")
        rows = conn.execute(
            text(
                "SELECT status, count(*) FROM sync_runs WHERE finished_at > now() - interval "
                "'24 hours' GROUP BY status"
            )
        ).all()
        for status, n in sorted(rows):
            out.append(f'sitemaprelay_sync_runs_finished_24h{{status="{status}"}} {n}')

        out.append("# TYPE sitemaprelay_sync_retried_runs_24h gauge")
        retried = _scalar(
            conn,
            "SELECT count(*) FROM sync_runs WHERE attempts > 1 "
            "AND created_at > now() - interval '24 hours'",
        )
        out.append(f"sitemaprelay_sync_retried_runs_24h {retried:.0f}")

        out.append("# TYPE sitemaprelay_site_oldest_successful_sync_age_seconds gauge")
        age = _scalar(
            conn,
            "SELECT extract(epoch FROM now() - min(last_successful_sync_at)) FROM sites "
            "WHERE status = 'active' AND last_successful_sync_at IS NOT NULL",
        )
        out.append(f"sitemaprelay_site_oldest_successful_sync_age_seconds {age:.0f}")
        out.append("# TYPE sitemaprelay_sites_never_synced gauge")
        never = _scalar(
            conn,
            "SELECT count(*) FROM sites WHERE status = 'active' "
            "AND last_successful_sync_at IS NULL",
        )
        out.append(f"sitemaprelay_sites_never_synced {never:.0f}")

        out.append("# TYPE sitemaprelay_embedding_queue_depth gauge")
        depth = _scalar(conn, "SELECT count(*) FROM embedding_tasks")
        out.append(f"sitemaprelay_embedding_queue_depth {depth:.0f}")
        out.append("# TYPE sitemaprelay_embedding_queue_oldest_age_seconds gauge")
        oldest = _scalar(
            conn, "SELECT extract(epoch FROM now() - min(created_at)) FROM embedding_tasks"
        )
        out.append(f"sitemaprelay_embedding_queue_oldest_age_seconds {oldest:.0f}")

        out.append("# TYPE sitemaprelay_searches_total counter")
        for mode, fallback, n in conn.execute(
            text("SELECT mode, fallback, sum(count) FROM search_stats GROUP BY 1, 2 ORDER BY 1, 2")
        ):
            out.append(f'sitemaprelay_searches_total{{mode="{mode}",fallback="{fallback}"}} {n}')
    return out


def render(stats: RequestStats, engine: Engine, model_state: str) -> str:
    lines = stats.render()
    lines.append("# TYPE sitemaprelay_model_up gauge")
    lines.append(f"sitemaprelay_model_up {1 if model_state == 'ok' else 0}")
    lines.append("# TYPE sitemaprelay_database_up gauge")
    try:
        gauges = database_gauges(engine)
        lines.append("sitemaprelay_database_up 1")
        lines.extend(gauges)
    except Exception:
        lines.append("sitemaprelay_database_up 0")
    return "\n".join(lines) + "\n"
