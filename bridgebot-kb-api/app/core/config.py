from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

API_VERSION = "1.0.0"
API_NAME = "bridgebot-kb-api"


class Settings(BaseSettings):
    """All configuration comes from environment variables (prefix KB_)."""

    model_config = SettingsConfigDict(env_prefix="KB_", env_file=None, extra="ignore")

    # HTTP
    api_host: str = "0.0.0.0"
    api_port: int = 8080
    root_path: str = ""
    cors_origins: str = ""

    # Database (required, no default: fail fast)
    database_url: SecretStr
    db_ssl: str = Field("prefer", description="disable | prefer | require | verify-full")
    db_ssl_root_cert: str | None = None
    db_pool_min: int = 1
    db_pool_max: int = 10
    db_connect_timeout_s: float = 5.0
    db_command_timeout_s: float = 10.0
    statement_timeout_ms: int = 5000
    db_pool_max_inactive_s: float = 300.0

    # Authentication
    api_keys_file: str | None = None
    api_keys_json: SecretStr | None = None

    # Embeddings
    embed_model: str = "BAAI/bge-small-en-v1.5"
    embed_cache: str = ".cache/fastembed"
    embed_local_files_only: bool = False
    embed_preload: bool = True
    embed_concurrency: int = 2
    embed_timeout_s: float = 20.0

    # Retrieval defaults (BridgeBot parity)
    min_similarity: float = 0.52
    search_candidates: int = 40
    rrf_k: int = 60
    context_parts: int = 12
    context_chars: int = 30000

    # Limits
    max_body_bytes: int = 16384
    max_query_chars: int = 1000
    max_search_limit: int = 50
    max_candidates: int = 100
    max_list_limit: int = 100
    max_offset: int = 10000
    max_batch_ids: int = 100
    max_batch_searches: int = 10
    max_export_entries: int = 500
    rate_limit_per_minute: int = 120
    rate_limit_burst: int = 30

    # Logging / metrics
    log_level: str = "INFO"
    metrics_enabled: bool = True
    metrics_require_auth: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
