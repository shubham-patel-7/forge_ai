"""Runtime settings. Secrets come from the environment, never from code."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Usable only in `local` and `test`. Any deployed environment must set FORGE_JWT_SECRET.
DEV_JWT_SECRET = "forge-local-development-only-secret-0000000000"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FORGE_", env_file=".env", extra="ignore")

    environment: Literal["local", "test", "staging", "production"] = "local"
    version: str = "0.2.0"
    database_url: str = "postgresql+psycopg://forge:forge@localhost:5432/forge"
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: list[str] = ["http://localhost:8081"]
    # The coach (ADR 0016). The rules coach is plain code and free, so it is on. The Claude
    # chat stays off until there is a key, a monthly cap above 0 and the user's consent.
    coach_enabled: bool = True
    coach_llm_enabled: bool = False
    anthropic_api_key: str | None = None
    coach_model: str = "claude-opus-5-5"
    coach_effort: Literal["low", "medium", "high"] = "low"
    coach_llm_monthly_cap_usd: float = 0.0
    coach_user_daily_llm_messages: int = 40
    coach_user_daily_cost_usd: float = 1.0
    coach_chat_per_hour: int = 60
    coach_max_tool_rounds: int = 4
    coach_action_ttl_h: int = 48
    # USD per million tokens: input, output, cache read, cache write. Checked 2026-12-07.
    coach_prices: dict[str, tuple[float, float, float, float]] = {
        "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
        "claude-sonnet-5-5": (2.0, 10.0, 0.10, 2.5),
        "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    }
    # Barcode lookups (ADR 0015). Off in tests: they never call the network.
    open_food_facts_enabled: bool = True
    open_food_facts_url: str = "https://world.openfoodfacts.org"

    # Tokens (ADR 0009)
    jwt_secret: str = DEV_JWT_SECRET
    access_token_ttl_s: int = 900
    refresh_token_ttl_days: int = 30

    # Rate limits on the public auth routes: attempts per window
    rate_limit_register_max: int = 5
    rate_limit_register_window_s: int = 3600
    rate_limit_login_max: int = 10
    rate_limit_login_window_s: int = 900
    rate_limit_refresh_max: int = 60
    rate_limit_refresh_window_s: int = 3600
    rate_limit_barcode_per_hour: int = 120

    # Export and deletion (ADR 0009)
    s3_endpoint_url: str | None = "http://localhost:9000"
    s3_region: str = "us-east-1"
    s3_bucket: str = "forge-local"
    s3_access_key: str = "forge-local"
    s3_secret_key: str = "forge-local-secret"
    export_url_ttl_s: int = 900
    account_deletion_grace_days: int = 30
    # Run background jobs inline instead of queueing them. For tests and worker-less dev only.
    celery_eager: bool = False

    # The version of each legal document a consent must name. "draft-1" means the real
    # document does not exist yet: a launch blocker, recorded honestly.
    legal_document_versions: dict[str, str] = {
        "terms": "draft-1",
        "health_data": "draft-1",
        "ai_coach": "draft-1",
        "analytics": "draft-1",
        "marketing": "draft-1",
    }

    @model_validator(mode="after")
    def _no_development_secret_when_deployed(self) -> Self:
        deployed = self.environment in ("staging", "production")
        if deployed and self.jwt_secret == DEV_JWT_SECRET:
            raise ValueError("FORGE_JWT_SECRET must be set in staging and production")
        if deployed and self.s3_secret_key == "forge-local-secret":
            raise ValueError("FORGE_S3_SECRET_KEY must be set in staging and production")
        if len(self.jwt_secret) < 32:
            raise ValueError("FORGE_JWT_SECRET must be at least 32 characters")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
