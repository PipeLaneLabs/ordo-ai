"""
Configuration Management

Pydantic Settings-based configuration with environment variable validation.
All secrets and configuration loaded from .env or environment variables.
"""

from typing import Any, Literal, Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Parts of the example secrets that this public repository has shown, now or before
_EXAMPLE_MARKS = ("change-this", "change-in-prod")


def is_example_secret(value: str) -> bool:
    """Tell whether a secret is an example value, which anyone can read."""
    return any(mark in value.lower() for mark in _EXAMPLE_MARKS)


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.

    Environment variables are loaded from .env file or system environment.
    All secrets must be provided via environment variables.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        # An error would otherwise print part of the settings, keys included.
        hide_input_in_errors=True,
    )

    # Application
    environment: Literal["development", "production", "test"] = Field(
        default="development", description="Runtime environment"
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO", description="Logging level"
    )

    workspace_dir: str = Field(
        default="generated_artifacts/workflows",
        description="Directory that holds one workspace per workflow",
    )

    runs_database: str = Field(
        default="generated_artifacts/runs.db",
        description="File in which the API saves its runs, for one server at a time",
    )

    sandbox: Literal["required", "off"] = Field(
        default="required",
        description="Run generated code in a sandbox, or not at all. Needs Linux. "
        "'off' lets it read your files and use the network",
    )

    # Feature Flags
    enable_deviation_handler: bool = Field(
        default=True, description="Enable Deviation Handler Agent"
    )
    enable_strategy_validator: bool = Field(
        default=True, description="Enable Strategy Validator Agent"
    )
    enable_static_analysis: bool = Field(
        default=True, description="Enable Static Analysis Agent"
    )
    enable_observability_agent: bool = Field(
        default=True, description="Enable Observability Agent"
    )
    enable_documentation_agent: bool = Field(
        default=True, description="Enable Documentation Agent"
    )

    # Human Approval Gates
    human_approval_tier_0: bool = Field(
        default=False, description="Approval gate for Tier 0 (Foundation)"
    )
    human_approval_tier_1: bool = Field(
        default=False, description="Approval gate for Tier 1 (Strategy)"
    )
    human_approval_tier_2: bool = Field(
        default=False, description="Approval gate for Tier 2 (Infrastructure)"
    )
    human_approval_tier_3: bool = Field(
        default=False, description="Approval gate for Tier 3 (Development)"
    )
    human_approval_tier_4: bool = Field(
        default=True, description="Approval gate for Tier 4 (Validation)"
    )
    human_approval_final: bool = Field(default=True, description="Final approval gate")

    # API Keys (LLM Providers). The app offers the models of each one that is set.
    openrouter_api_key: str | None = Field(
        default=None,
        description="OpenRouter key",
        min_length=10,
    )
    openrouter_model: str = Field(
        default="deepseek/deepseek-v3.2",
        description="Model for every agent when OpenRouter is the provider",
        min_length=3,
    )
    google_api_key: str | None = Field(
        default=None,
        description="Google AI Studio key",
        min_length=10,
    )
    google_model: str = Field(
        default="gemini-3.1-flash-lite",
        description="Gemini model for every agent when Google is the provider",
        min_length=3,
    )
    google_code_model: str = Field(
        default="gemini-3.8-flash",
        description="Gemini model for the agents that write or judge code",
        min_length=3,
    )
    openai_api_key: str | None = Field(
        default=None, description="OpenAI key", min_length=10
    )
    openai_model: str = Field(
        default="gpt-6-luna",
        description="GPT model for every agent when OpenAI is the provider",
        min_length=3,
    )
    openai_code_model: str = Field(
        default="gpt-6.2-sol",
        description="GPT model for the agents that write or judge code",
        min_length=3,
    )
    playground_mode: bool = Field(
        default=False,
        description="Chat UI users bring their own OpenRouter key; yours is not used",
    )

    # Security
    jwt_secret_key: str = Field(
        ..., description="JWT signing secret (min 32 characters)", min_length=32
    )
    encryption_key: str | None = Field(
        default=None,
        description="Encryption key for sensitive data (optional)",
        min_length=32,
    )
    chainlit_auth_secret: str | None = Field(
        default=None,
        description="Signs the chat UI's logins (min 32 characters)",
        min_length=32,
    )
    chainlit_username: str = Field(default="admin", description="Chat UI user name")
    chainlit_password: str | None = Field(
        default=None,
        description="Chat UI password. The UI does not start without it",
        min_length=12,
    )

    # Database (PostgreSQL)
    postgres_host: str = Field(default="localhost", description="PostgreSQL host")
    postgres_port: int = Field(default=5432, description="PostgreSQL port")
    postgres_db: str = Field(default="agent_ecosystem", description="Database name")
    postgres_user: str = Field(default="agent_user", description="Database user")
    postgres_password: str = Field(..., description="Database password", min_length=8)

    @property
    def postgres_url(self) -> str:
        """Construct PostgreSQL connection URL."""
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    # Redis
    redis_host: str = Field(default="localhost", description="Redis host")
    redis_port: int = Field(default=6379, description="Redis port")
    redis_db: int = Field(default=0, description="Redis database number")

    @property
    def redis_url(self) -> str:
        """Construct Redis connection URL."""
        return f"redis://{self.redis_host}:{self.redis_port}/{self.redis_db}"

    # MinIO (S3-compatible storage)
    minio_endpoint: str = Field(default="localhost:9000", description="MinIO endpoint")
    minio_access_key: str = Field(default="minioadmin", description="MinIO access key")
    minio_secret_key: str = Field(..., description="MinIO secret key", min_length=8)
    minio_bucket: str = Field(
        default="agent-artifacts", description="MinIO bucket name"
    )
    minio_secure: bool = Field(default=False, description="Use HTTPS for MinIO")

    # Budget Limits
    max_tokens_per_workflow: int = Field(
        default=500000, description="Maximum tokens per workflow execution", gt=0
    )
    max_monthly_budget_usd: float = Field(
        default=20.0, description="Maximum monthly LLM budget in USD", gt=0
    )
    budget_alert_threshold_pct: float = Field(
        default=75.0, description="Budget warning threshold percentage", ge=0, le=100
    )
    total_budget_tokens: int = Field(
        default=1_000_000, description="Total token budget for workflow"
    )
    human_approval_timeout: int = Field(
        default=3600, description="Human approval timeout in seconds (default: 1 hour)"
    )

    # LLM Model Selection
    primary_llm_provider: Literal["google", "openai", "openrouter"] = Field(
        default="google",
        description="Its models are the defaults. Not set: the first one with a key",
    )
    fallback_llm_provider: Literal["google", "openai", "openrouter"] | None = Field(
        default=None, description="Used if the primary fails. Not set: no fallback"
    )

    # Observability (Optional)
    langsmith_api_key: str | None = Field(
        default=None, description="LangSmith API key for tracing (optional)"
    )
    langsmith_project: str = Field(
        default="multi-tier-agent-ecosystem", description="LangSmith project name"
    )

    # Pull requests with finished code (optional). GitHub sets GITHUB_TOKEN and
    # GITHUB_REPOSITORY itself in a codespace, and means this app's own repository.
    pull_request_repository: str | None = Field(
        default=None,
        description="Repository for the finished code, as owner/name",
        pattern=r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$",
    )
    pull_request_token: str | None = Field(
        default=None, description="GitHub token that may write to that repository"
    )

    # Sentry (Optional)
    sentry_dsn: str | None = Field(
        default=None, description="Sentry DSN for error tracking (optional)"
    )

    @model_validator(mode="after")
    def require_sandbox_in_production(self) -> Self:
        """Refuse to serve other people while generated code can reach everything."""
        if self.environment == "production" and self.sandbox == "off":
            raise ValueError("SANDBOX=off is not allowed in production")
        return self

    def hide_secrets(self, text: str) -> str:
        """Return a text without the values of the secrets in these settings."""
        for name, value in self:
            is_secret = name.endswith(("_key", "_secret", "_password", "_token"))
            # A short value, or the public default, would also match ordinary words.
            is_default = value == type(self).model_fields[name].default
            if (
                is_secret
                and isinstance(value, str)
                and len(value) > 7
                and not is_default
            ):
                text = text.replace(value, f"[{name.upper()}]")
        return text

    @field_validator(
        "google_api_key",
        "openai_api_key",
        "openrouter_api_key",
        "pull_request_repository",
        "pull_request_token",
        mode="before",
    )
    @classmethod
    def empty_key_means_none(cls, v: str | None) -> str | None:
        """Read an empty value, such as ``GOOGLE_API_KEY=``, as not set."""
        return v or None

    @model_validator(mode="before")
    @classmethod
    def empty_provider_means_not_set(cls, values: Any) -> Any:
        """Read an empty line, such as ``PRIMARY_LLM_PROVIDER=``, as not set."""
        if not isinstance(values, dict):
            return values
        names = ("primary_llm_provider", "fallback_llm_provider")
        return {k: v for k, v in values.items() if v or k.lower() not in names}

    @model_validator(mode="after")
    def require_a_key(self) -> Self:
        """Refuse to start without a key that pays for the workflows."""
        if self.playground_mode or getattr(
            self, f"{self.primary_llm_provider}_api_key"
        ):
            return self
        if "primary_llm_provider" in self.model_fields_set:
            raise ValueError(
                f"{self.primary_llm_provider.upper()}_API_KEY is missing, and "
                f"PRIMARY_LLM_PROVIDER is {self.primary_llm_provider}"
            )
        if self.openai_api_key:
            self.primary_llm_provider = "openai"
        elif self.openrouter_api_key:
            self.primary_llm_provider = "openrouter"
        else:
            raise ValueError(
                "No model key is set. Set GOOGLE_API_KEY, OPENAI_API_KEY or "
                "OPENROUTER_API_KEY"
            )
        return self

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret(cls, v: str) -> str:
        """Refuse a signing secret that is short or public."""
        if len(v) < 32:
            raise ValueError("JWT secret key must be at least 32 characters")
        if is_example_secret(v):
            raise ValueError(
                "JWT_SECRET_KEY is an example value. "
                "Generate your own with: openssl rand -hex 32"
            )
        return v

    @field_validator("postgres_password")
    @classmethod
    def validate_postgres_password(cls, v: str) -> str:
        """Validate PostgreSQL password strength."""
        if len(v) < 8:
            raise ValueError("PostgreSQL password must be at least 8 characters")
        return v

    # Observability Settings
    prometheus_enabled: bool = Field(
        default=True, description="Enable Prometheus metrics"
    )
    prometheus_port: int = Field(default=9090, description="Prometheus metrics port")

    # Retention Settings
    checkpoint_retention_days: int = Field(
        default=2, description="Days to retain workflow checkpoints"
    )
    max_checkpoints_per_workflow: int = Field(
        default=10, description="Maximum checkpoints per workflow"
    )
    log_retention_days: int = Field(default=30, description="Days to retain logs")
    artifact_retention_days: int = Field(
        default=90, description="Days to retain artifacts (MinIO)"
    )

    # Versioning
    version: str = Field(default="0.0.0", description="Application version")

    @field_validator("version", mode="before")
    @classmethod
    def load_version(cls, v: str) -> str:
        # Pydantic will auto-load "VERSION" from env if it exists,
        # otherwise we can fallback to the module version
        from src import __version__

        return v or __version__


# Global settings instance
# Settings are loaded from environment variables (.env file)
settings = Settings()  # type: ignore[call-arg]
