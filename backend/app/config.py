"""Configuration and secret-masking logging utilities for Andaaz Se backend."""

from __future__ import annotations

import logging
import re
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

UUID4_REGEX = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Gemini API
    gemini_api_keys: str = ""
    gemini_key_project_ids: str = ""
    gemini_transcribe_model: str = "gemini-transcribe-1"
    gemini_vision_model: str = "gemini-3.8-flash"
    gemini_recipe_model: str = "gemini-3.8-flash"
    strands_gemini_model: str = "gemini-3.8-flash"
    transcribe_provider: str = "aws_first"  # aws_first | gemini
    aws_transcribe_languages: str = "hi-IN,en-IN"
    transcript_script_policy: str = "romanised_hinglish"
    gemini_max_retries: int = 3
    gemini_rpm_limit: int = 10

    # AWS public config & Lambda broker (NO AWS access keys on Render)
    aws_region: str = "ap-south-1"
    s3_bucket_name: str = "andaaz-se-recordings-dev"
    lambda_presign_function_url: str = ""
    lambda_presign_shared_secret: str = ""
    internal_job_secret: str = ""
    backend_process_url: str = ""

    # App security & CORS
    jwt_secret: str = ""
    jwt_ttl_seconds: int = 604800  # 7 days
    demo_access_code: str = "andaaz-demo"
    cors_allowed_origins: str = "http://localhost:5173"

    # Presign & guardrails
    presign_post_expiry_seconds: int = 300
    presign_get_expiry_seconds: int = 600
    presign_put_expiry_seconds: int = 300
    max_recording_seconds: int = 180
    max_upload_mb: int = 100
    max_frames_per_job: int = 32
    frame_sample_seconds: int = 15
    heartbeat_stale_seconds: int = 120
    log_level: str = "INFO"

    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]


class SecretMaskingFilter(logging.Filter):
    """Mask configured secrets if they ever appear in log messages."""

    def __init__(self, secrets: list[str]) -> None:
        super().__init__()
        self._secrets = [s for s in secrets if s and len(s) >= 6]

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for secret in self._secrets:
            if secret in msg:
                msg = msg.replace(secret, "***REDACTED***")
        record.msg = msg
        record.args = ()
        return True


def configure_logging(settings: Settings) -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    secrets = [
        settings.lambda_presign_shared_secret,
        settings.internal_job_secret,
        settings.demo_access_code,
        *[k.strip() for k in settings.gemini_api_keys.split(",") if k.strip()],
    ]
    mask_filter = SecretMaskingFilter(secrets)
    for handler in root.handlers:
        handler.addFilter(mask_filter)


def validate_uuid4(value: str) -> str:
    if not UUID4_REGEX.match(value):
        raise ValueError(f"Invalid UUID4 identifier: {value!r}")
    return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
