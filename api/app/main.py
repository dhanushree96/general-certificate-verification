from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.routers import auth, certificates, tenants, verify


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize local SQLite schema tables if PostgreSQL is offline
    from app.db.session import init_sqlite_db, is_sqlite_fallback
    await init_sqlite_db()
    
    # Auto-seed SQLite fallback database for instant demo usage
    if is_sqlite_fallback:
        from app.scripts.seed import seed
        try:
            await seed()
        except Exception as e:
            print(f"Auto-seed warning: {e}")
    yield



app = FastAPI(
    title="CertVerify API",
    description="Multi-tenant certificate and identity document verification platform",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL, "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(certificates.router, prefix="/api/v1")
app.include_router(tenants.router, prefix="/api/v1")
app.include_router(verify.router, prefix="/api/v1")

# Mount static uploads folder for local fallback
uploads_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploads")
os.makedirs(uploads_dir, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=uploads_dir), name="uploads")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "certverify-api"}

