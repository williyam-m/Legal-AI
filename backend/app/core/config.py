"""Application settings, loaded from environment variables (see .env.example)."""
from __future__ import annotations

from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE = {"", "change-me", "changeme", "secret", "password"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    # --- core ---
    app_env: str = "development"
    app_name: str = "Legal AI"
    secret_key: str = "change-me"
    encryption_key: str = "change-me"
    encryption_previous_keys: str = ""  # comma-separated old keys, still readable after a rotation
    public_base_url: str = "http://localhost:5180"
    cors_origins: str = "http://localhost:5180"
    cookie_secure: bool = False
    timezone: str = "Asia/Kolkata"
    log_level: str = "INFO"

    # --- data ---
    database_url: str = "postgresql+asyncpg://legal_ai:legal_ai@localhost:5440/legal_ai"
    redis_url: str = "redis://localhost:6382/0"
    upload_dir: str = "/data/uploads"
    models_dir: str = "/models"
    court_feed_url: str = ""
    court_feed_token: str = ""
    web_search_url: str = ""
    max_upload_mb: int = 20
    jobs_eager: bool = False  # run background jobs inline (tests)
    rate_limits_enabled: bool = True
    ocr_languages: str = "eng+tam"
    max_voice_seconds: int = 120

    # --- auth ---
    access_token_minutes: int = 15
    refresh_token_days: int = 30

    # --- AI ---
    llm_base_url: str = "http://host.docker.internal:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "qwen2.5:3b"
    llm_timeout_seconds: float = 90.0
    llm_max_tokens: int = 600
    llm_enabled: bool = True
    embeddings_enabled: bool = True
    embed_model: str = "bge-m3"
    embed_dim: int = 1024

    # --- assistant ---
    assistant_reply_delay_seconds: float = 1.5
    human_active_minutes: int = 10

    # --- speech ---
    stt_model: str = "base"
    tts_enabled: bool = True

    # --- calls ---
    stun_urls: str = "stun:stun.l.google.com:19302"
    turn_urls: str = ""
    turn_static_auth_secret: str = ""
    turn_username: str = ""
    turn_credential: str = ""
    turn_ttl_seconds: int = 6 * 3600
    metered_domain: str = ""
    metered_api_key: str = ""
    call_ring_seconds: int = 30
    call_summary_delay_seconds: int = 20  # wait for the last transcript lines before summarising a call

    # --- integrations ---
    google_client_id: str = ""
    google_client_secret: str = ""

    # --- product defaults ---
    default_state: str = "Tamil Nadu"
    default_district: str = "Chennai"
    demo_mode: bool = True
    demo_password: str = "Demo@1234"

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() in {"production", "prod"}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def encryption_previous_key_list(self) -> list[str]:
        return [k.strip() for k in self.encryption_previous_keys.split(",") if k.strip()]

    @property
    def stun_url_list(self) -> list[str]:
        return [u.strip() for u in self.stun_urls.split(",") if u.strip()]

    @property
    def turn_url_list(self) -> list[str]:
        return [u.strip() for u in self.turn_urls.split(",") if u.strip()]

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def google_redirect_uri(self) -> str:
        return f"{self.public_base_url.rstrip('/')}/api/calendar/google/callback"

    @model_validator(mode="after")
    def _validate_production(self) -> "Settings":
        if self.is_production:
            if self.secret_key in _INSECURE or len(self.secret_key.strip()) < 32:
                raise ValueError("SECRET_KEY must be a strong random value in production")
            if len(self.encryption_key.strip()) < 32 or self.encryption_key == self.secret_key:
                raise ValueError("Set a distinct ENCRYPTION_KEY of at least 32 characters in production")
            if self.demo_mode:
                raise ValueError("DEMO_MODE must be false in production")
            if not self.rate_limits_enabled:
                raise ValueError("RATE_LIMITS_ENABLED must be true in production")
            for origin in [self.public_base_url, *self.cors_origin_list]:
                url = urlsplit(origin)
                if (url.scheme != "https" or not url.hostname or url.username is not None
                        or "*" in origin or url.path not in ("", "/") or url.query or url.fragment):
                    raise ValueError("PUBLIC_BASE_URL and CORS_ORIGINS must be explicit HTTPS origins")
                # Accessing port also rejects invalid or out-of-range ports.
                _ = url.port
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
