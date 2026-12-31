"""Company registry and moderation domain operations."""

import logging

from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.job_sources.models import Company, CompanySourceType, CompanyVerificationStatus

logger = logging.getLogger(__name__)

VERIFYABLE_FROM = (
    CompanyVerificationStatus.PENDING,
    CompanyVerificationStatus.REJECTED,
)
REJECTABLE_FROM = (
    CompanyVerificationStatus.PENDING,
    CompanyVerificationStatus.VERIFIED,
)


def _user_email(user):
    return getattr(user, "email", None)


def generate_company_slug(name):
    """Immutable-after-creation slug; collisions get -2, -3, ... suffixes."""
    try:
        base = slugify(name)[:200] or "company"
    except Exception:
        # slugify is pure, but name can be an unexpected type from a caller;
        # log before propagating so the bug is diagnosable.
        logger.exception("Failed to slugify company name: %r", name)
        raise

    slug = base
    suffix = 2
    try:
        while Company.objects.filter(slug=slug).exists():
            slug = f"{base}-{suffix}"
            suffix += 1
    except Exception:
        # A DB error during collision probing must not silently produce a
        # slug we can't guarantee is unique — propagate after logging.
        logger.exception(
            "Failed to resolve unique company slug: base=%r attempted=%r",
            base,
            slug,
        )
        raise

    if slug != base:
        logger.info(
            "Company slug collision resolved: base=%r resolved=%r suffixes=%d",
            base,
            slug,
            suffix - 2,
        )
    return slug


@transaction.atomic
def submit_company(
    *, name, submitted_by, website_url=None, description=None, logo_url=None, country=None
):
    """Candidate submission enters moderation as pending."""
    user_email = _user_email(submitted_by)
    logger.info(
        "Company submission started: name=%r submitted_by=%s",
        name,
        user_email,
    )

    company = Company(
        name=name,
        website_url=website_url,
        description=description,
        logo_url=logo_url,
        country=country,
        created_by=submitted_by,
        source_type=CompanySourceType.USER_SUBMITTED,
        verification_status=CompanyVerificationStatus.PENDING,
    )

    try:
        company.slug = generate_company_slug(company.name)
    except Exception:
        # generate_company_slug already logged its specific failure; we just
        # confirm the submission path saw it.
        logger.exception(
            "Company submission failed at slug generation: name=%r submitted_by=%s",
            name,
            user_email,
        )
        raise

    try:
        company.save()
    except Exception:
        # Enclosing @transaction.atomic rolls back on re-raise; log with
        # traceback so the cause is diagnosable.
        logger.exception(
            "Company submission failed at save: name=%r slug=%r submitted_by=%s",
            name,
            company.slug,
            user_email,
        )
        raise

    logger.info(
        "Company submitted for moderation: company_pk=%s name=%r slug=%r submitted_by=%s",
        company.pk,
        company.name,
        company.slug,
        user_email,
    )
    return company


@transaction.atomic
def create_curated_company(
    *, name, created_by, website_url=None, description=None, logo_url=None, country=None
):
    """Staff-curated company is verified at creation."""
    user_email = _user_email(created_by)
    logger.info(
        "Curated company creation started: name=%r created_by=%s",
        name,
        user_email,
    )

    company = Company(
        name=name,
        website_url=website_url,
        description=description,
        logo_url=logo_url,
        country=country,
        created_by=created_by,
        source_type=CompanySourceType.CURATED,
        verification_status=CompanyVerificationStatus.VERIFIED,
        verified_by=created_by,
        verified_at=timezone.now(),
    )

    try:
        company.slug = generate_company_slug(company.name)
    except Exception:
        logger.exception(
            "Curated company creation failed at slug generation: name=%r created_by=%s",
            name,
            user_email,
        )
        raise

    try:
        company.save()
    except Exception:
        logger.exception(
            "Curated company creation failed at save: name=%r slug=%r created_by=%s",
            name,
            company.slug,
            user_email,
        )
        raise

    logger.info(
        "Curated company created: company_pk=%s name=%r slug=%r created_by=%s",
        company.pk,
        company.name,
        company.slug,
        user_email,
    )
    return company


@transaction.atomic
def verify_company(company, *, staff_user):
    company_pk = getattr(company, "pk", None)
    user_email = _user_email(staff_user)
    previous_status = getattr(company, "verification_status", None)

    logger.info(
        "Company verification requested: company_pk=%s status=%s staff_user=%s",
        company_pk,
        previous_status,
        user_email,
    )

    if company.verification_status not in VERIFYABLE_FROM:
        # Expected rejection: only PENDING/REJECTED can transition to VERIFIED.
        # Log the actual status so an operator can tell VERIFIED from other
        # unexpected states.
        logger.warning(
            "Company verification rejected: company_pk=%s already status=%s staff_user=%s",
            company_pk,
            company.verification_status,
            user_email,
        )
        raise ValueError("Company is already verified.")

    company.verification_status = CompanyVerificationStatus.VERIFIED
    company.verified_by = staff_user
    company.verified_at = timezone.now()

    try:
        company.save(
            update_fields=[
                "verification_status",
                "verified_by",
                "verified_at",
                "updated_at",
            ]
        )
    except Exception:
        logger.exception(
            "Failed to persist company verification: company_pk=%s staff_user=%s",
            company_pk,
            user_email,
        )
        raise

    logger.info(
        "Company verified: company_pk=%s status=%s->%s staff_user=%s",
        company_pk,
        previous_status,
        company.verification_status,
        user_email,
    )
    return company


@transaction.atomic
def reject_company(company, *, staff_user):
    company_pk = getattr(company, "pk", None)
    user_email = _user_email(staff_user)
    previous_status = getattr(company, "verification_status", None)

    logger.info(
        "Company rejection requested: company_pk=%s status=%s staff_user=%s",
        company_pk,
        previous_status,
        user_email,
    )

    if company.verification_status not in REJECTABLE_FROM:
        # Expected rejection: only PENDING/VERIFIED can transition to REJECTED.
        logger.warning(
            "Company rejection rejected: company_pk=%s already status=%s staff_user=%s",
            company_pk,
            company.verification_status,
            user_email,
        )
        raise ValueError("Company is already rejected.")

    company.verification_status = CompanyVerificationStatus.REJECTED
    company.verified_by = staff_user
    company.verified_at = timezone.now()

    try:
        company.save(
            update_fields=[
                "verification_status",
                "verified_by",
                "verified_at",
                "updated_at",
            ]
        )
    except Exception:
        logger.exception(
            "Failed to persist company rejection: company_pk=%s staff_user=%s",
            company_pk,
            user_email,
        )
        raise

    logger.info(
        "Company rejected: company_pk=%s status=%s->%s staff_user=%s",
        company_pk,
        previous_status,
        company.verification_status,
        user_email,
    )
    return company
