"""Regenerate QR code data URLs for existing certificates using PUBLIC_VERIFY_BASE_URL."""

from __future__ import annotations

import argparse
import asyncio
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.db.session import async_session
from app.models import Certificate, Tenant
from app.services.certificate import generate_qr_data_url


async def regenerate_qr_codes(tenant_slug: str | None = None, dry_run: bool = False) -> int:
    base_url = settings.effective_public_verify_base_url
    async with async_session() as db:
        query = select(Certificate).options(selectinload(Certificate.tenant))
        if tenant_slug:
            query = query.join(Tenant, Certificate.tenant_id == Tenant.id).where(
                Tenant.slug == tenant_slug
            )
        result = await db.execute(query)
        certs = result.scalars().all()

        updated = 0
        for cert in certs:
            slug = cert.tenant.slug if cert.tenant else ""
            verify_url = f"{base_url}/verify?cert={cert.cert_number}"
            if slug:
                verify_url = f"{verify_url}&tenant={slug}"
            print(f"{'[dry-run] ' if dry_run else ''}QR -> {verify_url}")
            if not dry_run:
                cert.qr_url = generate_qr_data_url(verify_url)
            updated += 1

        if not dry_run:
            await db.commit()
        print(f"{'Would regenerate' if dry_run else 'Regenerated'} {updated} QR code(s) for base URL '{base_url}'.")
        return updated


def main() -> None:
    parser = argparse.ArgumentParser(description="Regenerate stored certificate QR codes for a target public domain.")
    parser.add_argument("--tenant", type=str, default=None, help="Optional tenant slug filter")
    parser.add_argument("--dry-run", action="store_true", help="Print target URLs without writing to database")
    args = parser.parse_args()
    asyncio.run(regenerate_qr_codes(tenant_slug=args.tenant, dry_run=args.dry_run))


if __name__ == "__main__":
    main()
