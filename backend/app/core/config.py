"""Application settings, read from environment variables or backend/.env."""
from datetime import date

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg2://hofpreis:hofpreis@localhost:5433/hofpreis"
    cors_origins: str = "http://localhost:5173"
    datasets_dir: str = "../datasets/raw"
    # Reference date for the "current" (90 days) and baseline (24 months) windows of the price flags.
    # None = the newest observation in the data. Set REFERENCE_DATE=<today> once weekly Hof collection runs.
    reference_date: date | None = None

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
