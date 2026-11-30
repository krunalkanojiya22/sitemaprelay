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
    crawl_enabled: bool = False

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
            if self.crawl_enabled:
                raise ValueError("crawling is not available before Phase 2")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
