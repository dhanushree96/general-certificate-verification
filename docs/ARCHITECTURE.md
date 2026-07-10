# CertVerify Architecture

## System Overview

CertVerify is a multi-tenant certificate verification platform with three independently deployable services:

| Service | Stack | Port | Purpose |
|---------|-------|------|---------|
| **frontend** | React, Vite, Tailwind, Framer Motion | 5173 | Public verify UI + institution dashboard |
| **api** | FastAPI, SQLAlchemy, Alembic | 8000 | Auth, issuance, verification, audit log |
| **ml-service** | FastAPI, PyTorch (Phase 3) | 8001 | Document forgery detection |

## Trust Model

### Hash-Chained Verification Log

Every verification creates an **append-only** record in `verifications`. Records are never updated or deleted. Each row includes:

- `record_hash` — SHA-256 of `(id, certificate_id, method, result, prev_hash, timestamp)`
- `prev_hash` — hash of the previous verification record

This creates a tamper-evident chain similar to a blockchain ledger, without distributed consensus overhead.

### Certificate Integrity

Each certificate stores a `file_hash` — SHA-256 of its canonical metadata payload at issuance time. Verification confirms the record exists and displays the hash for third-party audit.

## Key Design Tradeoffs

### Centralized DB vs Blockchain

**Chosen: Centralized PostgreSQL with hash chaining**

| | Centralized + hash chain | Blockchain |
|---|---|---|
| Latency | ~50ms | Seconds to minutes |
| Cost | Standard DB hosting | Gas fees, node infra |
| Auditability | Hash chain proves append-only integrity | Full decentralization |
| Complexity | Low | High (wallets, smart contracts) |

For certificate verification, institutions and verifiers need speed and simplicity. Hash-chained logs provide sufficient tamper evidence for audit purposes.

### EasyOCR vs Tesseract (Phase 2)

**Planned: EasyOCR**

EasyOCR handles varied document layouts (Aadhaar, PAN, certificates) with better out-of-box accuracy on mixed scripts. Tesseract requires more preprocessing and language pack configuration.

### Inline ML vs Microservice (Phase 3)

**Chosen: Separate ML microservice**

- GPU inference isolated from API workers
- Model updates without API redeployment
- Independent scaling (ML nodes vs API nodes)
- ONNX export for faster CPU inference in production

### JWT vs Session Auth

**Chosen: JWT with refresh tokens**

Stateless auth scales horizontally. Public verification requires no auth at all — the trust surface is intentionally open.

## Data Flow — Phase 1 Verification

```
User enters cert_number
        │
        ▼
GET /api/v1/certificates/{cert_number}/verify
        │
        ├── Lookup certificate + tenant
        ├── Validate record exists
        ├── Append verification log (hash-chained)
        └── Return steps + certificate details
        │
        ▼
Frontend animates security checkpoint steps
        │
        ▼
Certificate card + provenance timeline
```

## ML Feedback Loop (Phase 3+)

1. Upload verification produces `ml_risk_score` + OCR fields
2. Flagged documents queue for human review (future)
3. Review outcomes feed back into training set
4. Model version tracked in ML service responses

## Deployment Topology

```
                    ┌──────────────┐
                    │   Render /   │
                    │     AWS      │
                    └──────┬───────┘
           ┌───────────────┼───────────────┐
           ▼               ▼               ▼
    ┌────────────┐  ┌────────────┐  ┌────────────┐
    │  Frontend  │  │    API     │  │ ML Service │
    │  (static)  │  │ (FastAPI)  │  │ (FastAPI)  │
    └────────────┘  └─────┬──────┘  └────────────┘
                          │
                    ┌─────▼──────┐
                    │ PostgreSQL │
                    └────────────┘
                          │
                    ┌─────▼──────┐
                    │ S3/MinIO   │  (Phase 2 uploads)
                    └────────────┘
```

## Requirements

- **Python 3.11+** recommended (Docker uses 3.12)
- **Node.js 20+**
- **PostgreSQL 16**
- **Docker Compose** for local development
