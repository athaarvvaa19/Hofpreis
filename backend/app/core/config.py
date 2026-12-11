"""Application settings, read from environment variables or backend/.env."""
from datetime import date

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg2://hofpreis:hofpreis@localhost:5433/hofpreis"
    cors_origins: str = "http://localhost:5173"
    datasets_dir: str = "../datasets/raw"
    # Reference date for the "current" (90 days) and baseline (24 months) windows of the price flags.
    # None = the newest observation in the data. Set REFERENCE_DATE=<today> once weekly Hof collection runs.
    reference_date: date | None = None
    # Shopping assistant (Sprint 4). Without a key the assistant runs in rule-based offline mode.
    anthropic_api_key: str | None = None
    assistant_model: str = "claude-opus-5-5"
    assistant_effort: str = "medium"
    frontend_dist: str | None = None          # path of the built frontend; set in the production image          # low / medium / high: thinking depth and token spend per answer

    @field_validator("database_url")
    @classmethod
    def _driver(cls, v: str) -> str:
        """Hosting platforms hand out postgres:// or postgresql:// URLs; use the installed psycopg2 driver explicitly."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg2://" + v[len(prefix):]
        return v

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
