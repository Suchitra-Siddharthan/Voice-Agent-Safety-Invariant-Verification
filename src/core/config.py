"""Environment-backed application configuration."""

import os

try:  # The pinned dependency is used in the application image.
    from pydantic_settings import BaseSettings, SettingsConfigDict
except ModuleNotFoundError:  # Permit syntax/setup checks before dependencies are installed.
    BaseSettings = object  # type: ignore[assignment,misc]
    SettingsConfigDict = None  # type: ignore[assignment,misc]


if SettingsConfigDict is not None:

    class Settings(BaseSettings):
        app_name: str = "yubi-safety-framework"
        app_env: str = "development"
        log_level: str = "INFO"
        database_url: str = "mysql+pymysql://yubi:yubi@localhost:3306/yubi_safety"
        redis_url: str = "redis://localhost:6379/0"
        voice_webhook_secret: str = ""
        job_max_attempts: int = 4
        job_lease_seconds: int = 300
        outbox_batch_size: int = 100

        model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")
else:

    class Settings:
        """Small dependency-free fallback used only by local setup checks."""

        def __init__(
            self,
            app_name: str | None = None,
            app_env: str | None = None,
            log_level: str | None = None,
            database_url: str | None = None,
            redis_url: str | None = None,
            voice_webhook_secret: str | None = None,
            job_max_attempts: int | None = None,
            job_lease_seconds: int | None = None,
            outbox_batch_size: int | None = None,
        ) -> None:
            self.app_name = app_name or os.getenv("APP_NAME", "yubi-safety-framework")
            self.app_env = app_env or os.getenv("APP_ENV", "development")
            self.log_level = log_level or os.getenv("LOG_LEVEL", "INFO")
            self.database_url = database_url or os.getenv(
                "DATABASE_URL", "mysql+pymysql://yubi:yubi@localhost:3306/yubi_safety"
            )
            self.redis_url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
            self.voice_webhook_secret = voice_webhook_secret or os.getenv("VOICE_WEBHOOK_SECRET", "")
            self.job_max_attempts = job_max_attempts or int(os.getenv("JOB_MAX_ATTEMPTS", "4"))
            self.job_lease_seconds = job_lease_seconds or int(os.getenv("JOB_LEASE_SECONDS", "300"))
            self.outbox_batch_size = outbox_batch_size or int(os.getenv("OUTBOX_BATCH_SIZE", "100"))


settings = Settings()
