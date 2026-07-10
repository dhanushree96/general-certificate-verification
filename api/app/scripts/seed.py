"""Seed demo tenants and certificates."""

import asyncio
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.security import get_password_hash
from app.db.session import async_session
from app.models import Certificate, Tenant, User, UserRole
from app.services.certificate import create_certificate


DEMO_TENANTS = [
    {
        "name": "Stanford Continuing Studies",
        "slug": "stanford",
        "brand_color": "#8C1515",
        "admin_email": "admin@stanford-demo.certverify.io",
        "certificates": [
            {
                "holder_name": "Alex Chen",
                "cert_type": "Machine Learning Certificate",
                "issue_date": datetime(2025, 6, 15, tzinfo=timezone.utc),
                "metadata": {"course": "CS229", "grade": "A"},
            },
            {
                "holder_name": "Maria Santos",
                "cert_type": "Data Science Professional",
                "issue_date": datetime(2025, 3, 20, tzinfo=timezone.utc),
                "metadata": {"course": "DS101", "grade": "A+"},
            },
        ],
    },
    {
        "name": "TechSkills Academy",
        "slug": "techskills",
        "brand_color": "#D4A017",
        "admin_email": "admin@techskills-demo.certverify.io",
        "certificates": [
            {
                "holder_name": "James Wilson",
                "cert_type": "Cloud Architecture",
                "issue_date": datetime(2025, 8, 1, tzinfo=timezone.utc),
                "metadata": {"provider": "AWS", "level": "Professional"},
            },
            {
                "holder_name": "Priya Sharma",
                "cert_type": "Cybersecurity Fundamentals",
                "issue_date": datetime(2025, 5, 10, tzinfo=timezone.utc),
                "metadata": {"hours": 120, "grade": "Distinction"},
            },
        ],
    },
]


async def seed():
    async with async_session() as db:
        existing = await db.execute(select(Tenant).limit(1))
        if existing.scalar_one_or_none():
            print("Database already seeded, skipping.")
            return

        for tenant_data in DEMO_TENANTS:
            tenant = Tenant(
                name=tenant_data["name"],
                slug=tenant_data["slug"],
                brand_color=tenant_data["brand_color"],
                plan="starter",
            )
            db.add(tenant)
            await db.flush()

            admin = User(
                tenant_id=tenant.id,
                email=tenant_data["admin_email"],
                password_hash=get_password_hash("demo1234"),
                role=UserRole.tenant_admin,
            )
            db.add(admin)

            for cert_data in tenant_data["certificates"]:
                await create_certificate(
                    db,
                    tenant=tenant,
                    holder_name=cert_data["holder_name"],
                    cert_type=cert_data["cert_type"],
                    issue_date=cert_data["issue_date"],
                    metadata=cert_data.get("metadata"),
                )

        await db.commit()
        print("Seed complete. Demo credentials:")
        for t in DEMO_TENANTS:
            print(f"  {t['admin_email']} / demo1234  (tenant: {t['slug']})")

        certs = await db.execute(select(Certificate))
        print("\nSample certificate IDs for verification:")
        for cert in certs.scalars().all():
            print(f"  {cert.cert_number} — {cert.holder_name}")


if __name__ == "__main__":
    asyncio.run(seed())
