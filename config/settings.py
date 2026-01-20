import os
from pathlib import Path
from typing import Literal
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

class Settings(BaseSettings):
    """
    Production-grade configuration settings for gh_crawler.
    
    All configuration must be centralized here. No os.getenv calls outside this file.
    Validates all inputs at startup to ensure fail-fast behavior.
    """
    # ----------------------------------------------------------------
    # CORE CONFIGURATION
    # ----------------------------------------------------------------
    APP_NAME: str = "GHCrawler"
    ENV: Literal["development", "production"] = "development"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    
    # ----------------------------------------------------------------
    # GITHUB API SETTINGS
    # ----------------------------------------------------------------
    GITHUB_TOKEN: SecretStr = Field(
        default_factory=lambda: SecretStr(""), 
        description="Personal Access Token from GitHub. Must have 'repo' scope."
    )
    
    def get_github_token(self) -> str:
        """Get GitHub token with validation."""
        token = self.GITHUB_TOKEN.get_secret_value()
        if not token:
            raise ValueError(
                "GITHUB_TOKEN is required. Please set it in your .env file or environment variables."
            )
        return token
    
    API_BASE_URL: str = "https://api.github.com"
    MAX_CONCURRENT_REQUESTS: int = Field(default=5, ge=1, le=20)
    HTTP_TIMEOUT: float = Field(default=30.0, gt=0, le=300)
    MAX_RETRIES: int = Field(default=3, ge=0, le=10)
    DB_URL: str = f"sqlite:///{str(DATA_DIR / 'crawler.db').replace(os.sep, '/')}"
    VECTOR_INDEX_PATH: Path = DATA_DIR / "vectors.index"
    
    # ----------------------------------------------------------------
    # ML / EMBEDDING SETTINGS (Local)
    # ----------------------------------------------------------------
    EMBEDDING_MODEL_NAME: str = "all-MiniLM-L6-v2"
    EMBEDDING_BATCH_SIZE: int = Field(default=32, ge=1, le=512)
    model_config = SettingsConfigDict(
        env_file=".env", 
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True
    )
    
    @field_validator("API_BASE_URL")
    @classmethod
    def validate_api_url(cls, v: str) -> str:
        """Ensure API URL is valid HTTPS endpoint."""
        if not v.startswith("https://"):
            raise ValueError("API_BASE_URL must use HTTPS")
        if not v.strip():
            raise ValueError("API_BASE_URL cannot be empty")
        return v.rstrip("/")
    
    @model_validator(mode="after")
    def validate_production_requirements(self) -> "Settings":
        """Enforce production-specific constraints."""
        if self.ENV == "production":
            # In production, token is mandatory
            token = self.GITHUB_TOKEN.get_secret_value()
            if not token:
                raise ValueError(
                    "GITHUB_TOKEN is required in production. Set it in .env or environment."
                )
            # Production should use INFO or higher log levels
            if self.LOG_LEVEL == "DEBUG":
                raise ValueError(
                    "DEBUG log level is not recommended for production. Use INFO, WARNING, or ERROR."
                )
        return self
    
    def model_post_init(self, __context) -> None:
        """Post-initialization: create required directories."""
        # Ensure data directory exists
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        
        # Ensure vector index directory exists
        self.VECTOR_INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)

# Singleton instance with error handling
try:
    settings = Settings()
except Exception as e:
    # Use print here as logging is not yet configured
    import sys
    print(f"FATAL: Failed to load settings: {e}", file=sys.stderr)
    print("Please check your .env file and environment variables.", file=sys.stderr)
    sys.exit(1)

# Validation: Ensure settings loaded successfully
if __name__ == "__main__":
    print("="*60)
    print(f"Loaded Settings for: {settings.APP_NAME}")
    print(f"Environment: {settings.ENV}")
    print(f"Log Level: {settings.LOG_LEVEL}")
    print(f"Database: {settings.DB_URL}")
    print(f"Vector Index: {settings.VECTOR_INDEX_PATH}")
    print(f"Concurrency: {settings.MAX_CONCURRENT_REQUESTS}")
    print(f"HTTP Timeout: {settings.HTTP_TIMEOUT}s")
    print(f"Max Retries: {settings.MAX_RETRIES}")
    print(f"Embedding Model: {settings.EMBEDDING_MODEL_NAME}")
    print(f"Embedding Batch Size: {settings.EMBEDDING_BATCH_SIZE}")
    print(f"Data Directory: {DATA_DIR}")
    print(f"API Base URL: {settings.API_BASE_URL}")
    print(f"Token Configured: {'Yes' if settings.GITHUB_TOKEN.get_secret_value() else 'No'}")
    print("="*60)