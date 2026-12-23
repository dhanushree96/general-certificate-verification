from __future__ import annotations

from typing import List, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ENVIRONMENT: str = "development"  # "development" or "production"
    ENABLE_DOCS: bool = True
    SEED_DEMO_DATA: bool = False

    DATABASE_URL: str = "postgresql+asyncpg://certverify:certverify@localhost:5432/certverify"
    SECRET_KEY: str = "dev-secret-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    FRONTEND_URL: str = "http://localhost:5173"
    PUBLIC_VERIFY_BASE_URL: Optional[str] = None
    CORS_ORIGINS: str = ""

    ML_SERVICE_URL: str = "http://localhost:8001"
    ML_SERVICE_TIMEOUT: float = 2.0

    # Storage: persistent local dir (e.g., Render Disk / Docker volume) or S3-compatible object store
    UPLOAD_DIR: Optional[str] = None
    S3_ENDPOINT: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin"
    S3_BUCKET: str = "certverify"
    S3_REGION: str = "us-east-1"
    S3_PUBLIC_URL: Optional[str] = None

    # Phase 4: Configurable Rate Limiting
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_BACKEND: str = "memory"  # "memory" or "redis"
    REDIS_URL: Optional[str] = None
    RATE_LIMIT_AUTH_REQUESTS: int = 10
    RATE_LIMIT_AUTH_WINDOW_SECONDS: int = 60
    RATE_LIMIT_VERIFY_REQUESTS: int = 30
    RATE_LIMIT_VERIFY_WINDOW_SECONDS: int = 60
    RATE_LIMIT_UPLOAD_REQUESTS: int = 10
    RATE_LIMIT_UPLOAD_WINDOW_SECONDS: int = 60

    @property
    def effective_ml_service_url(self) -> str:
        raw = (self.ML_SERVICE_URL or "").strip().rstrip("/")
        if raw and not raw.startswith(("http://", "https://")):
            return f"http://{raw}"
        return raw

    @property
    def effective_public_verify_base_url(self) -> str:
        base = self.PUBLIC_VERIFY_BASE_URL or self.FRONTEND_URL
        return base.rstrip("/")

    @property
    def cors_origins_list(self) -> List[str]:
        origins: List[str] = []
        if self.CORS_ORIGINS.strip():
            origins.extend(
                [o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip()]
            )
        if self.FRONTEND_URL.strip():
            fe = self.FRONTEND_URL.strip().rstrip("/")
            if fe not in origins:
                origins.append(fe)
        if self.PUBLIC_VERIFY_BASE_URL and self.PUBLIC_VERIFY_BASE_URL.strip():
            pub = self.PUBLIC_VERIFY_BASE_URL.strip().rstrip("/")
            if pub not in origins:
                origins.append(pub)
        if self.ENVIRONMENT.lower() != "production":
            for local_origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
                if local_origin not in origins:
                    origins.append(local_origin)
        return origins


settings = Settings()
