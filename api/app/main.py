from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.db.session import database_url, init_sqlite_db, is_sqlite_fallback
from app.routers import auth, certificates, tenants, verify
from app.services.storage import storage_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_sqlite_db()

    # Auto-seed only in local SQLite dev or when SEED_DEMO_DATA=true is explicitly enabled
    if is_sqlite_fallback or settings.SEED_DEMO_DATA:
        from app.scripts.seed import seed

        try:
            await seed()
        except Exception as e:
            print(f"Auto-seed warning: {e}")
    yield


docs_enabled = settings.ENABLE_DOCS

app = FastAPI(
    title="CertVerify API",
    description="Multi-tenant certificate and identity document verification platform",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if docs_enabled else None,
    redoc_url="/redoc" if docs_enabled else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(certificates.router, prefix="/api/v1")
app.include_router(tenants.router, prefix="/api/v1")
app.include_router(verify.router, prefix="/api/v1")

app.mount("/uploads", StaticFiles(directory=storage_service.local_upload_dir), name="uploads")


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "certverify-api",
        "environment": settings.ENVIRONMENT,
        "database": "sqlite" if "sqlite" in database_url else "postgresql",
        "storage": storage_service.active_backend,
    }
