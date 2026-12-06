"""Application configuration and settings."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # API Keys
    anthropic_api_key: str = ""
    weather_api_key: str = ""  # Optional - Open-Meteo doesn't require one

    # Database
    database_url: str = "sqlite+aiosqlite:///./data/morning_drive.db"

    # Storage paths
    data_dir: Path = Path("./data")
    assets_dir: Path = Path("./assets")

    # Chatterbox TTS settings (self-hosted)
    # Docker URL uses host.docker.internal to access host machine from container
    chatterbox_url: str = "http://host.docker.internal:8004"
    # Dev URL for local development (when not running backend in Docker)
    chatterbox_dev_url: str = "http://altair.local:8004"

    # MinIO settings for music storage
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "morning-drive-music"
    minio_secure: bool = False  # Use HTTP for local development

    # Generation settings
    default_briefing_duration_minutes: int = 10
    max_briefing_duration_minutes: int = 30

    # Server settings
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False

    # Admin interface
    admin_password: str = "changeme"  # Change this in production via ADMIN_PASSWORD env var

    # JWT Authentication
    # Required: set JWT_SECRET_KEY (generate with: openssl rand -hex 32). With an empty key,
    # anyone could sign their own tokens, so the app refuses to start without one.
    jwt_secret_key: str
    jwt_access_token_expire_hours: int = 24
    jwt_refresh_token_expire_days: int = 30

    # Apple Sign-In
    apple_bundle_ids: list[str] = [
        "com.g0rdon.morning.dev",  # iOS dev app
        "com.g0rdon.morning",      # iOS production app
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Ensure directories exist
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.assets_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
