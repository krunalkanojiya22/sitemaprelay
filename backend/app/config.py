from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Compose passes unset variables as empty strings; those mean "use the default".
    model_config = SettingsConfigDict(env_ignore_empty=True)

    app_env: Literal["development", "test", "production"] = "development"
    database_url: str
    public_origin: str = "http://localhost:8000"
    extra_allowed_origins: str = ""
    static_dir: Path | None = None

    invites_enabled: bool = True
    # Bearer token for /metrics. Empty means the endpoint does not exist.
    metrics_token: str = ""
    activation_enabled: bool = True
    dns_nameservers: str = ""
    challenge_ttl_hours: int = 72
    max_sites_per_workspace: int = 20
    max_hosts_per_site: int = 5

    search_window_seconds: int = 60
    search_limit_per_caller: int = 60
    search_limit_per_site: int = 600

    # Where customer proxies reach this service, if not at PUBLIC_ORIGIN.
    proxy_upstream_origin: str = ""
    install_check_timeout_seconds: float = 10.0

    hybrid_enabled: bool = True
    ollama_url: str = "http://ollama:11434"
    # One active model configuration. Changing the dimension needs a migration.
    embedding_model: str = "nomic-embed-text:v1.5"
    embedding_revision: str = "0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f"
    embedding_batch_size: int = 16
    embedding_timeout_seconds: float = 120.0
    query_embedding_timeout_seconds: float = 2.0
    model_retry_seconds: float = 15.0
    semantic_min_similarity: float = 0.60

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
