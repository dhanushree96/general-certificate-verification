# CertVerify

Multi-tenant certificate and identity-document verification platform. Institutions issue certificates with unique IDs and QR codes; anyone can verify authenticity instantly via ID lookup, QR scan, or document upload.

## Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Frontend  │────▶│  FastAPI    │────▶│  PostgreSQL │
│  React/Vite │     │    API      │     │             │
└─────────────┘     └──────┬──────┘     └─────────────┘
                           │
                    ┌──────▼──────┐
                    │ ML Service  │  (Phase 3 · ResNet18 ONNX)
                    │  FastAPI    │
                    └─────────────┘
```

### Design Decisions

| Choice | Rationale |
|--------|-----------|
| **Centralized DB vs blockchain** | Hash-chained append-only verification log provides audit integrity without blockchain complexity. Records are tamper-evident via `prev_hash` chaining. |
| **EasyOCR vs Tesseract** | EasyOCR handles varied document layouts better out-of-box (Phase 2). |
| **Separate ML microservice** | Isolates GPU inference, allows independent scaling and model updates without API redeploys. |
| **JWT + refresh tokens** | Standard auth for tenant admins; public verification requires no login. |

## Quick Start

### Docker Compose (recommended)

```bash
docker compose up --build
```

- **Frontend:** http://localhost:5173
- **API:** http://localhost:8000
- **API Docs:** http://localhost:8000/docs
- **ML Service:** http://localhost:8001/health

### Local Development

**Backend:**
```bash
cd api
pip install -r requirements.txt
# Start PostgreSQL locally (or auto-falls back to SQLite), then:
alembic upgrade head
python -m app.scripts.seed
uvicorn app.main:app --reload
```

**ML Service (Phase 3):**
```bash
cd ml-service
pip install -r requirements.txt
# Optional: train & export model.onnx from scratch (requires requirements-train.txt)
# python train_export_onnx.py
uvicorn main:app --host 127.0.0.1 --port 8001 --reload
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev
```

## Demo Credentials

| Email | Password | Role | Tenant |
|-------|----------|------|--------|
| admin@stanford-demo.certverify.io | demo1234 | `tenant_admin` | stanford |
| admin@techskills-demo.certverify.io | demo1234 | `tenant_admin` | techskills |
| platform@certverify.io | demo1234 | `platform_admin` | — (all tenants) |
| issuer@stanford-demo.certverify.io | demo1234 | `issuer` | stanford |
| auditor@stanford-demo.certverify.io | demo1234 | `auditor` | stanford |
| viewer@stanford-demo.certverify.io | demo1234 | `viewer` | stanford |

After seeding, certificate IDs are printed in the API logs. You can also find them in the admin dashboard after login.

## API Endpoints (Phases 1–4)

| Method | Path | Auth / Role | Description |
|--------|------|-------------|-------------|
| POST | `/api/v1/auth/login` | public (rate-limited) | JWT login (`role`, `tenant_id`, `tenant_slug` claims) |
| GET | `/api/v1/auth/me` | authenticated | Current user profile & tenant scope |
| POST | `/api/v1/certificates` | `platform_admin`, `tenant_admin`, `issuer` | Issue certificate (tenant-scoped) |
| GET | `/api/v1/certificates` | `platform_admin`, `tenant_admin`, `issuer`, `auditor`, `viewer` | List certificates (tenant-scoped) |
| GET | `/api/v1/certificates/{cert_number}/verify` | public (rate-limited) | Verify certificate via ID / QR (`?method=qr`) |
| POST | `/api/v1/verify/upload` | public (rate-limited) | Upload document (PNG/JPG/PDF) for EasyOCR + rules + ML |
| GET | `/api/v1/verify/{verification_id}` | public | Retrieve verification detail, OCR fields, and document metadata |
| GET | `/api/v1/tenants` | `platform_admin` | List all tenants |
| GET | `/api/v1/tenants/{slug}` | public | Public tenant metadata & branding config |
| PUT/PATCH | `/api/v1/tenants/{slug}/branding` | `platform_admin`, `tenant_admin` | Update tenant branding (`display_name`, `logo_url`, colors, support email, footer) |
| GET | `/api/v1/tenants/{slug}/verifications` | `platform_admin`, `tenant_admin`, `auditor`, `viewer` | Tenant-isolated verification activity ledger |
| GET | `/api/v1/tenants/{slug}/usage` | `platform_admin`, `tenant_admin`, `auditor` | Tenant-isolated usage metering |

### Phase 2 & 3 Verification Flow (Document Upload + EasyOCR + ML Forgery Detection)

1. Upload a certificate or ID scan (`PNG`, `JPG`, `JPEG`, or `PDF`, up to 10 MB) at `/` under **Document Upload + OCR** or via `POST /api/v1/verify/upload`.
2. **EasyOCR** extracts text lines, per-line confidence scores, and structured fields (`doc_type`, `id_number`, `name`, `issuer`, `cert_type`, `issue_date`, `dob`). PDF uploads are rasterized page-by-page using `pypdfium2`.
3. **ML Forgery Service** (`ml-service` on port `8001`) runs ResNet18 ONNX Runtime inference via `POST /predict` (with a 2s non-blocking API timeout and graceful fallback if offline) and returns a normalized `risk_score` in `[0.0, 1.0]` (`< 0.35` genuine, `0.35–0.69` suspicious/escalated, `>= 0.70` forged).
4. Rule-based validation checks OCR readability & confidence, document ID formats (Certificate ID, Aadhaar, PAN), required fields, date sanity, anomaly keywords, ML risk thresholds, and cross-checks holder/issuer/issue-date against issued certificate records.
5. Verification activity and uploaded document metadata are recorded on the hash-chained `verifications` and `documents` tables.

### ML Microservice Endpoints & Environment Variables (`ml-service`)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Reports ONNX Runtime availability, model load status, active mode, and metadata |
| POST | `/predict` | Accepts multipart `file` (PNG/JPG/PDF) or raw image bytes; returns `risk_score`, `label`, `confidence`, `probabilities`, `model_version`, `mode`, and `latency_ms` |

**Training / ONNX Export (`ml-service/train_export_onnx.py`):**
- Uses PyTorch + `torchvision` ResNet18; loads real `genuine/` & `forged/` image folders when `--data-dir` is given, or falls back to a reproducible synthetic augmentation dataset (tampered crops, copy-move/splice artifacts, blur/JPEG double-recompression, font/border shifts).
- Exports `ml-service/model.onnx`, validates the ONNX graph, and verifies numerical parity against ONNX Runtime.
- **Limitation:** The bundled `model.onnx` baseline is trained on synthetic certificate tamper augmentations; fine-tune with `--data-dir` on real forged/genuine documents before production enforcement.

**Environment Variables:**
- API service:
  - `ML_SERVICE_URL` (default `http://localhost:8001`, Docker `http://ml-service:8001`), `ML_SERVICE_TIMEOUT` (default `2.0` seconds)
  - `RATE_LIMIT_ENABLED` (default `true`), `RATE_LIMIT_BACKEND` (`memory` or `redis`, default `memory`), `REDIS_URL` (optional Redis URL; falls back to memory if unavailable)
  - `RATE_LIMIT_AUTH_REQUESTS` / `RATE_LIMIT_AUTH_WINDOW_SECONDS` (default `10` / `60`)
  - `RATE_LIMIT_VERIFY_REQUESTS` / `RATE_LIMIT_VERIFY_WINDOW_SECONDS` (default `30` / `60`)
  - `RATE_LIMIT_UPLOAD_REQUESTS` / `RATE_LIMIT_UPLOAD_WINDOW_SECONDS` (default `10` / `60`)
- ML service: `ML_MODEL_PATH` (default `./model.onnx`), `ML_METADATA_PATH` (default `./model_metadata.json`), `ML_MODEL_VERSION` (default `resnet18-onnx-v1.0`), `ML_ALLOW_HEURISTIC_FALLBACK` (default `false`; returns HTTP `503` if model missing unless enabled)

### Phase 4 Multi-Tenant Features (Branding, Rate Limiting, RBAC)

- **Tenant Branding:** Tenants can configure `display_name`, `logo_url`, `primary_color`, `accent_color`, `support_email`, and `footer_text` via `PATCH /api/v1/tenants/{slug}/branding` or the **Tenant Branding** tab in the dashboard. Public `/verify?tenant=<slug>` and QR landing views dynamically render the tenant's branding.
- **RBAC & Strict Tenant Isolation:** Roles (`platform_admin`, `tenant_admin`, `issuer`, `auditor`, `viewer`) are embedded in JWT claims and enforced via FastAPI dependencies; cross-tenant access returns `403`. The dashboard gates tabs and actions by role.
- **Rate Limiting:** Configurable sliding-window rate limits protect `/api/v1/auth/login`, `/api/v1/certificates/{cert_number}/verify`, and `/api/v1/verify/upload`, returning `HTTP 429` with `Retry-After` headers.

## Phases

- [x] **Phase 1:** Core issuance + verification (JWT auth, QR codes, public verify, hash-chained audit log)
- [x] **Phase 2:** Document upload + OCR (EasyOCR, rule-based checks)
- [x] **Phase 3:** ML forgery detection microservice (ResNet18, ONNX export)
- [x] **Phase 4:** Multi-tenant polish (branding, rate limiting, RBAC)
- [ ] **Phase 5:** Production deployment (Render/AWS)

## Project Structure

```
├── api/              FastAPI backend
│   ├── alembic/      Database migrations
│   └── app/
│       ├── models/   SQLAlchemy models
│       ├── routers/  API endpoints
│       ├── schemas/  Pydantic schemas
│       └── services/ Business logic
├── frontend/         React + Vite + Tailwind
├── ml-service/       ML forgery detection (FastAPI + ResNet18 ONNX)
└── docker-compose.yml
```

## License

MIT
