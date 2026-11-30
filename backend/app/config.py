from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_env: Literal["development", "test", "production"] = "development"
    database_url: str
    public_origin: str = "http://localhost:8000"
    extra_allowed_origins: str = ""
    static_dir: Path | None = None

    invites_enabled: bool = True
    activation_enabled: bool = True
    dns_nameservers: str = ""
    challenge_ttl_hours: int = 72
    max_sites_per_workspace: int = 20
    max_hosts_per_site: int = 5

    crawl_enabled: bool = False
    scheduling_enabled: bool = True
    sync_interval_hours: int = 24
    sync_lease_seconds: int = 120
    sync_max_attempts: int = 3
    sync_retry_seconds: int = 60
    crawl_delay_seconds: float = 0.5
    crawl_timeout_seconds: float = 20.0
    crawl_max_redirects: int = 5
    crawl_max_urls: int = 5000
    crawl_max_sitemaps: int = 200
    crawl_max_sitemap_depth: int = 3
    crawl_max_sitemap_bytes: int = 10 * 1024 * 1024
    crawl_max_page_bytes: int = 2 * 1024 * 1024

    session_ttl_hours: int = 168
    session_idle_hours: int = 24
    invite_ttl_hours: int = 72
    reset_ttl_minutes: int = 60

    auth_window_seconds: int = 900
    auth_limit_per_account: int = 10
    auth_limit_per_ip: int = 50

    @property
    def secure_cookies(self) -> bool:
        return self.app_env == "production"

    @property
    def session_cookie(self) -> str:
        return "__Host-sr_session" if self.secure_cookies else "sr_session"

    @property
    def allowed_origins(self) -> set[str]:
        extra = [o.strip() for o in self.extra_allowed_origins.split(",") if o.strip()]
        return {o.rstrip("/") for o in [self.public_origin, *extra]}

    @model_validator(mode="after")
    def check_production(self):
        if self.app_env == "production":
            if any(urlsplit(o).scheme != "https" for o in self.allowed_origins):
                raise ValueError("production requires https origins")
        # A lease must outlive one fetch plus the longest pause between renewals.
        if self.sync_lease_seconds <= self.crawl_timeout_seconds + 40:
            raise ValueError("SYNC_LEASE_SECONDS must exceed the fetch timeout by over 40s")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
