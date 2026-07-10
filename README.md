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
                    │ ML Service  │  (Phase 3)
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

### Local Development

**Backend:**
```bash
cd api
pip install -r requirements.txt
# Start PostgreSQL locally, then:
alembic upgrade head
python -m app.scripts.seed
uvicorn app.main:app --reload
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev
```

## Demo Credentials

| Email | Password | Tenant |
|-------|----------|--------|
| admin@stanford-demo.certverify.io | demo1234 | stanford |
| admin@techskills-demo.certverify.io | demo1234 | techskills |

After seeding, certificate IDs are printed in the API logs. You can also find them in the admin dashboard after login.

## API Endpoints (Phase 1)

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/api/v1/auth/login` | — | JWT login |
| POST | `/api/v1/certificates` | tenant_admin | Issue certificate |
| GET | `/api/v1/certificates` | tenant_admin | List certificates |
| GET | `/api/v1/certificates/{cert_number}/verify` | public | Verify certificate |
| GET | `/api/v1/tenants/{slug}/verifications` | tenant | Activity ledger |
| GET | `/api/v1/tenants/{slug}/usage` | tenant_admin | Usage metering |

## Phases

- [x] **Phase 1:** Core issuance + verification (JWT auth, QR codes, public verify, hash-chained audit log)
- [ ] **Phase 2:** Document upload + OCR (EasyOCR, rule-based checks)
- [ ] **Phase 3:** ML forgery detection microservice (ResNet18, ONNX export)
- [ ] **Phase 4:** Multi-tenant polish (branding, rate limiting, RBAC)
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
├── ml-service/       Forgery detection (stub)
└── docker-compose.yml
```

## License

MIT
