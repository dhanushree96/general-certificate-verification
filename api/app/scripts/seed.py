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


async def _ensure_phase4_demo_users(db) -> None:
    """Idempotently ensure Phase 4 RBAC demo users and branding defaults exist."""
    tenants_res = await db.execute(select(Tenant))
    tenants_by_slug = {}
    dirty = False
    for tenant in tenants_res.scalars().all():
        tenants_by_slug[tenant.slug] = tenant
        if not tenant.display_name:
            tenant.display_name = tenant.name
            dirty = True
        if not tenant.primary_color:
            tenant.primary_color = tenant.brand_color
            dirty = True
        if not tenant.accent_color:
            tenant.accent_color = tenant.brand_color
            dirty = True

    stanford = tenants_by_slug.get("stanford")
    rbac_demo_accounts = [
        ("platform@certverify.io", UserRole.platform_admin, None),
        ("issuer@stanford-demo.certverify.io", UserRole.issuer, stanford.id if stanford else None),
        ("auditor@stanford-demo.certverify.io", UserRole.auditor, stanford.id if stanford else None),
        ("viewer@stanford-demo.certverify.io", UserRole.viewer, stanford.id if stanford else None),
    ]
    for email, role, tid in rbac_demo_accounts:
        if role != UserRole.platform_admin and tid is None:
            continue
        existing_user = await db.execute(select(User).where(User.email == email))
        if not existing_user.scalar_one_or_none():
            db.add(
                User(
                    tenant_id=tid,
                    email=email,
                    password_hash=get_password_hash("demo1234"),
                    role=role,
                )
            )
            dirty = True

    if dirty:
        await db.commit()


async def seed():
    async with async_session() as db:
        existing = await db.execute(select(Tenant).limit(1))
        if existing.scalar_one_or_none():
            await _ensure_phase4_demo_users(db)
            print("Database already seeded, skipping.")
            return

        for tenant_data in DEMO_TENANTS:
            tenant = Tenant(
                name=tenant_data["name"],
                slug=tenant_data["slug"],
                display_name=tenant_data["name"],
                brand_color=tenant_data["brand_color"],
                primary_color=tenant_data["brand_color"],
                accent_color=tenant_data["brand_color"],
                support_email=f"verify@{tenant_data['slug']}-demo.certverify.io",
                footer_text=f"Official credential ledger for {tenant_data['name']}",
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
        await _ensure_phase4_demo_users(db)
        print("Seed complete. Demo credentials:")
        for t in DEMO_TENANTS:
            print(f"  {t['admin_email']} / demo1234  (tenant: {t['slug']})")

        certs = await db.execute(select(Certificate))
        print("\nSample certificate IDs for verification:")
        for cert in certs.scalars().all():
            print(f"  {cert.cert_number} — {cert.holder_name}")


if __name__ == "__main__":
    import sys
    from app.core.config import settings

    force = "--force" in sys.argv
    if settings.ENVIRONMENT.lower() == "production" and not (settings.SEED_DEMO_DATA or force):
        print(
            "Refusing to seed demo credentials in production. "
            "Set SEED_DEMO_DATA=true or pass --force if intentional."
        )
        sys.exit(0)
    asyncio.run(seed())
