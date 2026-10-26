import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    db_path: str = os.getenv("DB_PATH", "/data/schedules.db")
    listen_host: str = "0.0.0.0"
    listen_port: int = 8080
    poll_interval: int = 30
    log_level: str = "INFO"
    tasmota_timeout: float = 5.0
    sse_interval: float = 3.0


settings = Settings()
