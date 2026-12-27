"""Every setting, read from environment variables or a local .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    brands_file: Path = ROOT / "config" / "brands.yaml"
    model_dir: Path = ROOT / "models" / "marqo-fashionSigLIP"
    data_dir: Path = ROOT / "data"
    frontend_dir: Path = ROOT / "frontend" / "dist"
    model_threads: int = 4

    # Leave empty to keep the index in a local folder. Set both to use Qdrant Cloud.
    qdrant_url: str = ""
    qdrant_api_key: SecretStr | None = None

    # Any provider that speaks the OpenAI chat format works. Without a key the site still
    # searches, using the matching model alone.
    vlm_base_url: str = "https://api.groq.com/openai/v1"
    vlm_model: str = "qwen/qwen3.8-27b"
    vlm_api_key: SecretStr | None = None
    vlm_timeout_seconds: float = 12
    # "none" stops the model from thinking first, which is slower and uses more tokens. Set it to
    # nothing for a provider that doesn't know this option.
    vlm_reasoning_effort: str = "none"
    vlm_daily_limit: int = 100

    requests_per_minute: int = 30
    trusted_proxy_hops: int = 0

    crawler_user_agent: str = "DhoondoBot/0.1 (student portfolio project)"


@lru_cache
def get_settings() -> Settings:
    return Settings()
